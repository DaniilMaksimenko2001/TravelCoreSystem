from datetime import date

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.repositories.report_repository import ReportRepository
from app.schemas.report_schema import BookingCountryReportRead


class ReportService:
    def __init__(self, session: Session) -> None:
        self.repository = ReportRepository(session)

    async def bookings_by_country(
        self, date_from: date | None, date_to: date | None
    ) -> list[BookingCountryReportRead]:
        rows = await run_in_threadpool(
            self.repository.bookings_by_country, date_from, date_to
        )
        return [BookingCountryReportRead.model_validate(row) for row in rows]
