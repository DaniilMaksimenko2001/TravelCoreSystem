from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.booking_model import BookingTraveler
from app.models.visa_model import VisaCase, VisaCaseHistory, VisaDocument


class VisaRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get_case(self, case_id: int) -> VisaCase | None:
        statement = (
            select(VisaCase)
            .options(
                selectinload(VisaCase.traveler),
                selectinload(VisaCase.country),
            )
            .where(VisaCase.id == case_id)
        )
        return self.session.scalars(statement).one_or_none()

    def get_case_for_update(self, case_id: int) -> VisaCase | None:
        statement = (
            select(VisaCase)
            .options(
                selectinload(VisaCase.traveler),
                selectinload(VisaCase.country),
            )
            .where(VisaCase.id == case_id)
            .with_hint(VisaCase, "WITH (UPDLOCK, ROWLOCK)", dialect_name="mssql")
        )
        return self.session.scalars(statement).one_or_none()

    def find_case(
        self, booking_traveler_id: int, country_id: int
    ) -> VisaCase | None:
        statement = select(VisaCase).where(
            VisaCase.booking_traveler_id == booking_traveler_id,
            VisaCase.country_id == country_id,
        )
        return self.session.scalars(statement).one_or_none()

    def list_cases(
        self,
        *,
        booking_id: int | None = None,
        booking_traveler_id: int | None = None,
        country_id: int | None = None,
        status: str | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> list[VisaCase]:
        statement = select(VisaCase).options(selectinload(VisaCase.traveler))
        if booking_id is not None:
            statement = statement.join(
                BookingTraveler,
                BookingTraveler.id == VisaCase.booking_traveler_id,
            ).where(BookingTraveler.booking_id == booking_id)
        if booking_traveler_id is not None:
            statement = statement.where(
                VisaCase.booking_traveler_id == booking_traveler_id
            )
        if country_id is not None:
            statement = statement.where(VisaCase.country_id == country_id)
        if status is not None:
            statement = statement.where(VisaCase.status == status)
        statement = (
            statement.order_by(VisaCase.created_at.desc(), VisaCase.id.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(self.session.scalars(statement).unique().all())

    def history(self, case_id: int) -> list[VisaCaseHistory]:
        statement = (
            select(VisaCaseHistory)
            .where(VisaCaseHistory.visa_case_id == case_id)
            .order_by(VisaCaseHistory.changed_at, VisaCaseHistory.id)
        )
        return list(self.session.scalars(statement).all())

    def documents(self, case_id: int) -> list[VisaDocument]:
        statement = (
            select(VisaDocument)
            .where(VisaDocument.visa_case_id == case_id)
            .order_by(VisaDocument.uploaded_at, VisaDocument.id)
        )
        return list(self.session.scalars(statement).all())

    def get_document(self, case_id: int, document_id: int) -> VisaDocument | None:
        statement = select(VisaDocument).where(
            VisaDocument.visa_case_id == case_id,
            VisaDocument.id == document_id,
        )
        return self.session.scalars(statement).one_or_none()
