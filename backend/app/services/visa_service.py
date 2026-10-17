import os
import re
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.exceptions import (
    AlreadyExistsError,
    DocumentStorageError,
    InvalidInputError,
    InvalidStateError,
    NotFoundError,
)
from app.core.settings import settings
from app.models.booking_model import Booking, BookingTraveler
from app.models.country_model import Country
from app.models.tour_model import TourLeg
from app.models.visa_model import (
    VisaCase,
    VisaCaseHistory,
    VisaDocument,
)
from app.repositories.visa_repository import VisaRepository
from app.schemas.visa_schema import (
    VisaCaseCreate,
    VisaCaseStatusUpdate,
    VisaCaseUpdate,
    VisaDocumentType,
)


MAX_DOCUMENT_SIZE = 10 * 1024 * 1024
_DOCUMENT_FORMATS = {
    ".pdf": ("application/pdf", b"%PDF-"),
    ".jpg": ("image/jpeg", b"\xff\xd8\xff"),
    ".jpeg": ("image/jpeg", b"\xff\xd8\xff"),
    ".png": ("image/png", b"\x89PNG\r\n\x1a\n"),
}
_DOCUMENT_KEY_PATTERN = re.compile(r"^[0-9a-f]{32}\.(pdf|jpg|png)$")
VISA_STATUS_TRANSITIONS: dict[str, frozenset[str]] = {
    "not_started": frozenset({"documents_required", "cancelled"}),
    "documents_required": frozenset({"documents_review", "cancelled"}),
    "documents_review": frozenset(
        {"documents_required", "ready_to_submit", "cancelled"}
    ),
    "ready_to_submit": frozenset(
        {"appointment_scheduled", "submitted", "cancelled"}
    ),
    "appointment_scheduled": frozenset({"submitted", "cancelled"}),
    "submitted": frozenset({"under_review", "cancelled"}),
    "under_review": frozenset({"approved", "rejected", "cancelled"}),
    "approved": frozenset(),
    "rejected": frozenset(),
    "cancelled": frozenset(),
}


class LocalVisaDocumentStorage:
    def __init__(self, root: Path) -> None:
        self.root = root.expanduser().resolve()
        project_root = Path(__file__).resolve().parents[3]
        if self.root == project_root or project_root in self.root.parents:
            raise DocumentStorageError(
                "Visa document storage must be outside the project directory"
            )

    def _path_for(self, storage_key: str) -> Path:
        if not _DOCUMENT_KEY_PATTERN.fullmatch(storage_key):
            raise DocumentStorageError("Stored document reference is invalid")
        path = (self.root / storage_key).resolve()
        if path.parent != self.root:
            raise DocumentStorageError("Stored document reference is invalid")
        return path

    def write(self, storage_key: str, content: bytes) -> None:
        path = self._path_for(storage_key)
        try:
            self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
            if os.name != "nt":
                self.root.chmod(0o700)
            with path.open("xb") as document_file:
                document_file.write(content)
            if os.name != "nt":
                path.chmod(0o600)
        except OSError as exc:
            raise DocumentStorageError(
                "The private document could not be stored"
            ) from exc

    def path_for_read(self, storage_key: str) -> Path:
        path = self._path_for(storage_key)
        try:
            if not path.is_file():
                raise NotFoundError("The stored document file was not found")
        except OSError as exc:
            raise DocumentStorageError(
                "The private document could not be accessed"
            ) from exc
        return path

    def stage_delete(self, storage_key: str) -> Path | None:
        path = self._path_for(storage_key)
        try:
            path.lstat()
        except FileNotFoundError:
            return None
        except OSError as exc:
            raise DocumentStorageError(
                "The private document could not be accessed"
            ) from exc
        quarantine = self.root / f".delete-{uuid.uuid4().hex}"
        try:
            path.replace(quarantine)
            return quarantine
        except OSError as exc:
            raise DocumentStorageError(
                "The private document could not be removed"
            ) from exc

    @staticmethod
    def restore(quarantine: Path | None, destination: Path) -> None:
        if quarantine is None:
            return
        try:
            quarantine.replace(destination)
        except OSError as exc:
            raise DocumentStorageError(
                "The private document could not be restored after a failed update"
            ) from exc

    @staticmethod
    def purge(quarantine: Path | None) -> None:
        if quarantine is None:
            return
        try:
            quarantine.unlink(missing_ok=True)
        except OSError as exc:
            raise DocumentStorageError(
                "The document record was removed, but private file cleanup failed"
            ) from exc


class VisaService:
    def __init__(
        self, session: Session, storage: LocalVisaDocumentStorage | None = None
    ) -> None:
        self.session = session
        self.repository = VisaRepository(session)
        self.storage = storage or LocalVisaDocumentStorage(
            settings.visa_documents_dir
        )

    async def create(
        self, data: VisaCaseCreate, user_id: int
    ) -> VisaCase:
        return await run_in_threadpool(self._create_sync, data, user_id)

    def _create_sync(self, data: VisaCaseCreate, user_id: int) -> VisaCase:
        try:
            traveler = self.session.get(BookingTraveler, data.booking_traveler_id)
            if traveler is None:
                raise NotFoundError(
                    f"Booking traveler with id {data.booking_traveler_id} was not found"
                )
            country = self.session.get(Country, data.country_id)
            if country is None:
                raise NotFoundError(f"Country with id {data.country_id} was not found")
            if self.repository.find_case(traveler.id, country.id) is not None:
                raise AlreadyExistsError(
                    "A visa case already exists for this traveler and country"
                )
            booking = self.session.get(Booking, traveler.booking_id)
            if booking is None:
                raise NotFoundError("The traveler's booking was not found")
            self._validate_destination_country(booking, country.id)

            case = VisaCase(
                booking_traveler_id=traveler.id,
                country_id=country.id,
                status="not_started",
                visa_required=None,
                manager_comment=self._clean_comment(data.manager_comment),
                created_by_user_id=user_id,
            )
            self.session.add(case)
            self.session.flush()
            self._record(
                case,
                old_status=None,
                new_status="not_started",
                action="created",
                user_id=user_id,
                comment="Visa requirement has not been determined",
            )
            self.session.commit()
            return self._require_case(case.id)
        except IntegrityError as exc:
            self.session.rollback()
            database_message = str(exc.orig).lower()
            if (
                "uq_visa_cases_traveler_country" in database_message
                or "visa_cases.booking_traveler_id, visa_cases.country_id"
                in database_message
            ):
                raise AlreadyExistsError(
                    "A visa case already exists for this traveler and country"
                ) from exc
            raise
        except Exception:
            self.session.rollback()
            raise

    async def get(self, case_id: int) -> VisaCase:
        return await run_in_threadpool(self._require_case, case_id)

    async def list(
        self,
        *,
        booking_id: int | None = None,
        booking_traveler_id: int | None = None,
        country_id: int | None = None,
        status: str | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> list[VisaCase]:
        return await run_in_threadpool(
            self._list_sync,
            booking_id=booking_id,
            booking_traveler_id=booking_traveler_id,
            country_id=country_id,
            status=status,
            offset=offset,
            limit=limit,
        )

    def _list_sync(
        self,
        *,
        booking_id: int | None,
        booking_traveler_id: int | None,
        country_id: int | None,
        status: str | None,
        offset: int,
        limit: int,
    ) -> list[VisaCase]:
        if booking_id is not None and self.session.get(Booking, booking_id) is None:
            raise NotFoundError(f"Booking with id {booking_id} was not found")
        if booking_traveler_id is not None:
            traveler = self.session.get(BookingTraveler, booking_traveler_id)
            if traveler is None:
                raise NotFoundError(
                    f"Booking traveler with id {booking_traveler_id} was not found"
                )
            if booking_id is not None and traveler.booking_id != booking_id:
                raise InvalidInputError(
                    "The booking traveler does not belong to the selected booking"
                )
        if country_id is not None and self.session.get(Country, country_id) is None:
            raise NotFoundError(f"Country with id {country_id} was not found")
        return self.repository.list_cases(
            booking_id=booking_id,
            booking_traveler_id=booking_traveler_id,
            country_id=country_id,
            status=status,
            offset=offset,
            limit=limit,
        )

    async def update(
        self, case_id: int, data: VisaCaseUpdate, user_id: int
    ) -> VisaCase:
        return await run_in_threadpool(
            self._update_sync, case_id, data, user_id
        )

    def _update_sync(
        self, case_id: int, data: VisaCaseUpdate, user_id: int
    ) -> VisaCase:
        try:
            case = self._require_case(case_id, lock=True)
            changes = data.model_dump(exclude_unset=True)
            changed: list[str] = []
            if "visa_required" in changes:
                value = changes["visa_required"]
                if case.visa_required != value:
                    case.visa_required = value
                    changed.append(f"visa_required={str(value).lower()}")
            if "manager_comment" in changes:
                value = self._clean_comment(changes["manager_comment"])
                if case.manager_comment != value:
                    case.manager_comment = value
                    changed.append("manager_comment updated")
            if changed:
                self._record(
                    case,
                    old_status=case.status,
                    new_status=case.status,
                    action="updated",
                    user_id=user_id,
                    comment="; ".join(changed),
                )
            self.session.commit()
            return self._require_case(case_id)
        except Exception:
            self.session.rollback()
            raise

    async def change_status(
        self, case_id: int, data: VisaCaseStatusUpdate, user_id: int
    ) -> VisaCase:
        return await run_in_threadpool(
            self._change_status_sync, case_id, data, user_id
        )

    def _change_status_sync(
        self, case_id: int, data: VisaCaseStatusUpdate, user_id: int
    ) -> VisaCase:
        try:
            case = self._require_case(case_id, lock=True)
            target = data.status.value
            if target not in VISA_STATUS_TRANSITIONS[case.status]:
                raise InvalidStateError(
                    f"Cannot change visa case from '{case.status}' to '{target}'"
                )
            if target != "cancelled" and case.visa_required is not True:
                raise InvalidStateError(
                    "A staff member must first confirm that a visa is required"
                )
            old_status = case.status
            case.status = target
            self._record(
                case,
                old_status=old_status,
                new_status=target,
                action="status_changed",
                user_id=user_id,
                comment=self._clean_comment(data.comment),
            )
            self.session.commit()
            return self._require_case(case_id)
        except Exception:
            self.session.rollback()
            raise

    async def history(self, case_id: int) -> list[VisaCaseHistory]:
        return await run_in_threadpool(self._history_sync, case_id)

    def _history_sync(self, case_id: int) -> list[VisaCaseHistory]:
        self._require_case(case_id)
        return self.repository.history(case_id)

    async def documents(self, case_id: int) -> list[VisaDocument]:
        return await run_in_threadpool(self._documents_sync, case_id)

    def _documents_sync(self, case_id: int) -> list[VisaDocument]:
        self._require_case(case_id)
        return self.repository.documents(case_id)

    async def document_path(self, case_id: int, document_id: int) -> tuple[Path, VisaDocument]:
        return await run_in_threadpool(
            self._document_path_sync, case_id, document_id
        )

    def _document_path_sync(
        self, case_id: int, document_id: int
    ) -> tuple[Path, VisaDocument]:
        self._require_case(case_id)
        document = self.repository.get_document(case_id, document_id)
        if document is None:
            raise NotFoundError(
                f"Document with id {document_id} was not found for visa case {case_id}"
            )
        return self.storage.path_for_read(document.storage_key), document

    async def add_document(
        self,
        case_id: int,
        document_type: VisaDocumentType,
        filename: str,
        mime_type: str | None,
        content: bytes,
        user_id: int,
    ) -> VisaDocument:
        return await run_in_threadpool(
            self._add_document_sync,
            case_id,
            document_type,
            filename,
            mime_type,
            content,
            user_id,
        )

    def _add_document_sync(
        self,
        case_id: int,
        document_type: VisaDocumentType,
        filename: str,
        mime_type: str | None,
        content: bytes,
        user_id: int,
    ) -> VisaDocument:
        storage_key: str | None = None
        stored = False
        try:
            self._require_case(case_id, lock=True)
            safe_name, normalized_mime, suffix = self._validate_document(
                filename, mime_type, content
            )
            storage_key = f"{uuid.uuid4().hex}{suffix}"
            self.storage.write(storage_key, content)
            stored = True
            document = VisaDocument(
                visa_case_id=case_id,
                document_type=document_type.value,
                original_filename=safe_name,
                storage_key=storage_key,
                mime_type=normalized_mime,
                size_bytes=len(content),
                uploaded_by_user_id=user_id,
            )
            self.session.add(document)
            self.session.flush()
            self._record(
                self._require_case(case_id),
                old_status=None,
                new_status=None,
                action="document_uploaded",
                user_id=user_id,
                comment=f"document_id={document.id}, type={document_type.value}",
            )
            self.session.commit()
        except Exception:
            self.session.rollback()
            if stored and storage_key is not None:
                path = self.storage._path_for(storage_key)
                try:
                    path.unlink(missing_ok=True)
                except OSError as cleanup_error:
                    raise DocumentStorageError(
                        "Document metadata save failed and stored-file cleanup failed"
                    ) from cleanup_error
            raise
        result = self.repository.get_document(case_id, document.id)
        if result is None:
            raise DocumentStorageError(
                "Document metadata could not be retrieved after saving"
            )
        return result

    async def delete_document(
        self, case_id: int, document_id: int, user_id: int
    ) -> None:
        await run_in_threadpool(
            self._delete_document_sync, case_id, document_id, user_id
        )

    def _delete_document_sync(
        self, case_id: int, document_id: int, user_id: int
    ) -> None:
        quarantine: Path | None = None
        destination: Path | None = None
        try:
            case = self._require_case(case_id, lock=True)
            document = self.repository.get_document(case_id, document_id)
            if document is None:
                raise NotFoundError(
                    f"Document with id {document_id} was not found for visa case {case_id}"
                )
            destination = self.storage._path_for(document.storage_key)
            quarantine = self.storage.stage_delete(document.storage_key)
            self.session.delete(document)
            self._record(
                case,
                old_status=None,
                new_status=None,
                action="document_deleted",
                user_id=user_id,
                comment=f"document_id={document_id}, type={document.document_type}",
            )
            self.session.commit()
        except Exception:
            self.session.rollback()
            if destination is not None:
                self.storage.restore(quarantine, destination)
            raise
        self.storage.purge(quarantine)

    @staticmethod
    def _validate_document(
        filename: str, mime_type: str | None, content: bytes
    ) -> tuple[str, str, str]:
        if not content or len(content) > MAX_DOCUMENT_SIZE:
            raise InvalidInputError(
                "Document size must be between 1 byte and 10 MiB"
            )
        normalized_name = filename.replace("\\", "/")
        if (
            not filename
            or "/" in normalized_name
            or normalized_name in {".", ".."}
            or "\x00" in filename
            or any(ord(character) < 32 for character in filename)
            or len(filename) > 255
        ):
            raise InvalidInputError("Document filename is invalid")
        suffix = Path(filename).suffix.lower()
        expected = _DOCUMENT_FORMATS.get(suffix)
        if expected is None:
            raise InvalidInputError(
                "Only PDF, JPEG, and PNG documents are accepted"
            )
        expected_mime, signature = expected
        if mime_type is None or mime_type.split(";", 1)[0].strip().lower() != expected_mime:
            raise InvalidInputError(
                "Document MIME type does not match its file extension"
            )
        if not content.startswith(signature):
            raise InvalidInputError(
                "Document content does not match its declared file format"
            )
        safe_filename = Path(filename).name
        if suffix == ".jpeg":
            suffix = ".jpg"
        return safe_filename, expected_mime, suffix

    @staticmethod
    def _clean_comment(comment: str | None) -> str | None:
        if comment is None:
            return None
        return comment.strip() or None

    @staticmethod
    def _validate_destination_country(booking: Booking, country_id: int) -> None:
        tour = booking.tour
        destination_ids = {tour.country_id}
        destination_ids.update(leg.country_id for leg in tour.legs)
        if country_id not in destination_ids:
            raise InvalidInputError(
                "The visa case country must be a destination on the booking tour"
            )

    def _require_case(self, case_id: int, *, lock: bool = False) -> VisaCase:
        case = (
            self.repository.get_case_for_update(case_id)
            if lock
            else self.repository.get_case(case_id)
        )
        if case is None:
            raise NotFoundError(f"Visa case with id {case_id} was not found")
        return case

    def _record(
        self,
        case: VisaCase,
        *,
        old_status: str | None,
        new_status: str | None,
        action: str,
        user_id: int,
        comment: str | None,
    ) -> None:
        self.session.add(
            VisaCaseHistory(
                visa_case_id=case.id,
                old_status=old_status,
                new_status=new_status,
                action=action,
                user_id=user_id,
                comment=comment,
            )
        )
