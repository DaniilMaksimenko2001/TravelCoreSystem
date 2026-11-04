from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_db, require_role
from app.schemas.report_schema import BookingCountryReportRead
from app.services.report_service import ReportService


router = APIRouter(prefix="/reports", tags=["Reports"])


@router.get(
    "/bookings",
    response_model=list[BookingCountryReportRead],
    dependencies=[Depends(require_role("admin", "manager"))],
)
async def bookings_report(
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    session: Session = Depends(get_db),
) -> list[BookingCountryReportRead]:
    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="date_from must be on or before date_to",
        )
    return await ReportService(session).bookings_by_country(date_from, date_to)
