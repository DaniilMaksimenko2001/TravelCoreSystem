from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_db, require_role
from app.schemas.report_schema import (
    BookingCountryReportRead,
    BookingMonthReportRead,
    BookingStatusReportRead,
    CountryRevenueReportRead,
)
from app.services.report_service import ReportService


router = APIRouter(prefix="/reports", tags=["Reports"])
report_access = Depends(require_role("admin", "manager"))


@router.get(
    "/bookings",
    response_model=list[BookingCountryReportRead],
    dependencies=[report_access],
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


@router.get(
    "/bookings-by-month",
    response_model=list[BookingMonthReportRead],
    dependencies=[report_access],
)
async def bookings_by_month_report(
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    session: Session = Depends(get_db),
) -> list[BookingMonthReportRead]:
    _validate_period(date_from, date_to)
    return await ReportService(session).bookings_by_month(date_from, date_to)


@router.get(
    "/revenue-by-country",
    response_model=CountryRevenueReportRead,
    dependencies=[report_access],
)
async def revenue_by_country_report(
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    top_n: int = Query(default=10, ge=1, le=100),
    session: Session = Depends(get_db),
) -> CountryRevenueReportRead:
    _validate_period(date_from, date_to)
    return await ReportService(session).revenue_by_country(
        date_from, date_to, top_n
    )


@router.get(
    "/booking-status-share",
    response_model=BookingStatusReportRead,
    dependencies=[report_access],
)
async def booking_status_share_report(
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    session: Session = Depends(get_db),
) -> BookingStatusReportRead:
    _validate_period(date_from, date_to)
    return await ReportService(session).booking_status_share(date_from, date_to)


def _validate_period(date_from: date | None, date_to: date | None) -> None:
    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="date_from must be on or before date_to",
        )
