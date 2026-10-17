from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.dependencies import get_db, require_role
from app.core.exceptions import (
    AlreadyExistsError,
    DocumentStorageError,
    InvalidInputError,
    InvalidStateError,
    NotFoundError,
)
from app.models.user_model import User
from app.schemas.visa_schema import (
    VisaCaseCreate,
    VisaCaseHistoryRead,
    VisaCaseRead,
    VisaCaseStatus,
    VisaCaseStatusUpdate,
    VisaCaseUpdate,
    VisaDocumentRead,
    VisaDocumentType,
)
from app.services.visa_service import MAX_DOCUMENT_SIZE, VisaService


router = APIRouter(prefix="/visa-cases", tags=["Visa cases"])
visa_access = Depends(require_role("admin", "manager"))


def _raise_visa_error(exc: Exception) -> None:
    if isinstance(exc, NotFoundError):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    if isinstance(exc, (AlreadyExistsError, InvalidStateError)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc
    if isinstance(exc, InvalidInputError):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from exc
    if isinstance(exc, DocumentStorageError):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The private document operation failed",
        ) from exc
    raise exc


@router.post(
    "",
    response_model=VisaCaseRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[visa_access],
)
async def create_visa_case(
    data: VisaCaseCreate,
    session: Session = Depends(get_db),
    user: User = Depends(require_role("admin", "manager")),
) -> VisaCaseRead:
    try:
        case = await VisaService(session).create(data, user.id)
    except (
        AlreadyExistsError,
        InvalidInputError,
        NotFoundError,
    ) as exc:
        _raise_visa_error(exc)
    return VisaCaseRead.model_validate(case)


@router.get("", response_model=list[VisaCaseRead], dependencies=[visa_access])
async def list_visa_cases(
    booking_id: int | None = Query(default=None, gt=0),
    booking_traveler_id: int | None = Query(default=None, gt=0),
    country_id: int | None = Query(default=None, gt=0),
    case_status: VisaCaseStatus | None = Query(default=None, alias="status"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    session: Session = Depends(get_db),
) -> list[VisaCaseRead]:
    try:
        cases = await VisaService(session).list(
            booking_id=booking_id,
            booking_traveler_id=booking_traveler_id,
            country_id=country_id,
            status=case_status.value if case_status else None,
            offset=offset,
            limit=limit,
        )
    except (InvalidInputError, NotFoundError) as exc:
        _raise_visa_error(exc)
    return [VisaCaseRead.model_validate(case) for case in cases]


@router.get(
    "/{case_id}", response_model=VisaCaseRead, dependencies=[visa_access]
)
async def get_visa_case(
    case_id: int, session: Session = Depends(get_db)
) -> VisaCaseRead:
    try:
        case = await VisaService(session).get(case_id)
    except NotFoundError as exc:
        _raise_visa_error(exc)
    return VisaCaseRead.model_validate(case)


@router.patch(
    "/{case_id}", response_model=VisaCaseRead, dependencies=[visa_access]
)
async def update_visa_case(
    case_id: int,
    data: VisaCaseUpdate,
    session: Session = Depends(get_db),
    user: User = Depends(require_role("admin", "manager")),
) -> VisaCaseRead:
    try:
        case = await VisaService(session).update(case_id, data, user.id)
    except (NotFoundError, InvalidStateError) as exc:
        _raise_visa_error(exc)
    return VisaCaseRead.model_validate(case)


@router.post(
    "/{case_id}/status",
    response_model=VisaCaseRead,
    dependencies=[visa_access],
)
async def change_visa_case_status(
    case_id: int,
    data: VisaCaseStatusUpdate,
    session: Session = Depends(get_db),
    user: User = Depends(require_role("admin", "manager")),
) -> VisaCaseRead:
    try:
        case = await VisaService(session).change_status(case_id, data, user.id)
    except (InvalidStateError, NotFoundError) as exc:
        _raise_visa_error(exc)
    return VisaCaseRead.model_validate(case)


@router.get(
    "/{case_id}/history",
    response_model=list[VisaCaseHistoryRead],
    dependencies=[visa_access],
)
async def get_visa_case_history(
    case_id: int, session: Session = Depends(get_db)
) -> list[VisaCaseHistoryRead]:
    try:
        history = await VisaService(session).history(case_id)
    except NotFoundError as exc:
        _raise_visa_error(exc)
    return [VisaCaseHistoryRead.model_validate(item) for item in history]


@router.post(
    "/{case_id}/documents",
    response_model=VisaDocumentRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[visa_access],
)
async def upload_visa_document(
    case_id: int,
    document_type: Annotated[VisaDocumentType, Form()],
    upload: Annotated[UploadFile, File()],
    session: Session = Depends(get_db),
    user: User = Depends(require_role("admin", "manager")),
) -> VisaDocumentRead:
    try:
        content = await upload.read(MAX_DOCUMENT_SIZE + 1)
        document = await VisaService(session).add_document(
            case_id,
            document_type,
            upload.filename or "",
            upload.content_type,
            content,
            user.id,
        )
    except (
        DocumentStorageError,
        InvalidInputError,
        NotFoundError,
    ) as exc:
        _raise_visa_error(exc)
    finally:
        await upload.close()
    return VisaDocumentRead.model_validate(document)


@router.get(
    "/{case_id}/documents",
    response_model=list[VisaDocumentRead],
    dependencies=[visa_access],
)
async def list_visa_documents(
    case_id: int, session: Session = Depends(get_db)
) -> list[VisaDocumentRead]:
    try:
        documents = await VisaService(session).documents(case_id)
    except NotFoundError as exc:
        _raise_visa_error(exc)
    return [VisaDocumentRead.model_validate(item) for item in documents]


@router.get(
    "/{case_id}/documents/{document_id}",
    dependencies=[visa_access],
    response_class=FileResponse,
)
async def download_visa_document(
    case_id: int, document_id: int, session: Session = Depends(get_db)
) -> FileResponse:
    try:
        path, document = await VisaService(session).document_path(
            case_id, document_id
        )
    except (DocumentStorageError, NotFoundError) as exc:
        _raise_visa_error(exc)
    return FileResponse(
        path,
        media_type=document.mime_type,
        filename=document.original_filename,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete(
    "/{case_id}/documents/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[visa_access],
)
async def delete_visa_document(
    case_id: int,
    document_id: int,
    session: Session = Depends(get_db),
    user: User = Depends(require_role("admin", "manager")),
) -> Response:
    try:
        await VisaService(session).delete_document(case_id, document_id, user.id)
    except (DocumentStorageError, NotFoundError) as exc:
        _raise_visa_error(exc)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
