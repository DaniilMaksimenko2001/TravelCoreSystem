from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.models.booking_model import BOOKING_STATUSES
from app.repositories.report_repository import ReportRepository
from app.schemas.report_schema import (
    BookingCountryReportRead,
    BookingMonthReportRead,
    BookingStatusReportRead,
    BookingStatusShareRead,
    CountryRevenueItemRead,
    CountryRevenueReportRead,
)


MONEY_QUANTUM = Decimal("0.01")
IN_PROGRESS_STATUSES = {
    "draft",
    "visa_pending",
    "awaiting_payment",
    "confirmed",
}
STATUS_LABELS = {
    "draft": "Черновик",
    "visa_pending": "Оформление визы",
    "awaiting_payment": "Ожидает оплаты",
    "confirmed": "Подтверждена",
    "completed": "Завершена",
    "expired": "Истекла",
    "cancelled": "Отменена",
}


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

    async def bookings_by_month(
        self, date_from: date | None, date_to: date | None
    ) -> list[BookingMonthReportRead]:
        rows = await run_in_threadpool(
            self.repository.bookings_by_month, date_from, date_to
        )
        row_by_month = {
            (int(row["year"]), int(row["month"])): row for row in rows
        }

        if date_from is not None:
            first = date_from
        elif rows:
            first = date(int(rows[0]["year"]), int(rows[0]["month"]), 1)
        elif date_to is not None:
            first = date_to
        else:
            return []

        last = date_to or max(date.today(), first)
        current = date(first.year, first.month, 1)
        last_month = date(last.year, last.month, 1)
        if current > last_month:
            return []

        report: list[BookingMonthReportRead] = []
        while current <= last_month:
            row = row_by_month.get((current.year, current.month), {})
            total_count = int(row.get("total_bookings", 0) or 0)
            in_progress_count = int(row.get("in_progress_count", 0) or 0)
            completed_count = int(row.get("completed_count", 0) or 0)
            cancelled_count = int(row.get("cancelled_count", 0) or 0)
            expired_count = int(row.get("expired_count", 0) or 0)
            report.append(
                BookingMonthReportRead(
                    month=current.strftime("%Y-%m"),
                    total_bookings=total_count,
                    total_price=self._decimal(row.get("total_price")),
                    in_progress_count=in_progress_count,
                    in_progress_total=self._decimal(row.get("in_progress_total")),
                    in_progress_percent=self._percentage(
                        in_progress_count, total_count
                    ),
                    completed_count=completed_count,
                    completed_total=self._decimal(row.get("completed_total")),
                    completed_percent=self._percentage(
                        completed_count, total_count
                    ),
                    cancelled_count=cancelled_count,
                    cancelled_total=self._decimal(row.get("cancelled_total")),
                    cancelled_percent=self._percentage(
                        cancelled_count, total_count
                    ),
                    expired_count=expired_count,
                    expired_total=self._decimal(row.get("expired_total")),
                    expired_percent=self._percentage(expired_count, total_count),
                )
            )
            current = (
                date(current.year + 1, 1, 1)
                if current.month == 12
                else date(current.year, current.month + 1, 1)
            )
        return report

    async def revenue_by_country(
        self,
        date_from: date | None,
        date_to: date | None,
        top_n: int,
    ) -> CountryRevenueReportRead:
        rows, total_revenue = await self._country_revenue_data(
            date_from, date_to, top_n
        )
        items = [
            CountryRevenueItemRead(
                country_id=row["country_id"],
                country_name=row["country_name"],
                bookings_count=row["bookings_count"],
                revenue=self._decimal(row["revenue"]),
                currency=row["currency"],
                revenue_percent=self._percentage(
                    self._decimal(row["revenue"]), total_revenue
                ),
            )
            for row in rows
        ]
        return CountryRevenueReportRead(
            items=items,
            total_revenue=total_revenue,
            currency=rows[0]["currency"] if rows else "RUB",
        )

    async def _country_revenue_data(
        self, date_from: date | None, date_to: date | None, top_n: int
    ) -> tuple[list[dict], Decimal]:
        rows, total_revenue = await run_in_threadpool(
            lambda: (
                self.repository.revenue_by_country(date_from, date_to, top_n),
                self.repository.net_revenue(date_from, date_to),
            )
        )
        return rows, self._decimal(total_revenue)

    async def booking_status_share(
        self, date_from: date | None, date_to: date | None
    ) -> BookingStatusReportRead:
        rows, net_revenue = await run_in_threadpool(
            lambda: (
                self.repository.booking_status_totals(date_from, date_to),
                self.repository.net_revenue(date_from, date_to),
            )
        )
        by_status = {row["status"]: row for row in rows}
        total_bookings = sum(
            int(row["booking_count"]) for row in rows
        )
        total_price = sum(
            (self._decimal(row["total_price"]) for row in rows),
            start=Decimal("0.00"),
        )
        average_check = (
            (total_price / total_bookings).quantize(
                MONEY_QUANTUM, rounding=ROUND_HALF_UP
            )
            if total_bookings
            else Decimal("0.00")
        )
        statuses = []
        for status in BOOKING_STATUSES:
            row = by_status.get(status, {})
            category = (
                "in_progress"
                if status in IN_PROGRESS_STATUSES
                else status
                if status in {"completed", "cancelled", "expired"}
                else "expired"
            )
            count = int(row.get("booking_count", 0) or 0)
            statuses.append(
                BookingStatusShareRead(
                    status=status,
                    label=STATUS_LABELS[status],
                    category=category,
                    booking_count=count,
                    total_price=self._decimal(row.get("total_price")),
                    percentage=self._percentage(count, total_bookings),
                )
            )
        return BookingStatusReportRead(
            statuses=statuses,
            total_bookings=total_bookings,
            total_price=total_price,
            average_check=average_check,
            cancelled_count=int(
                by_status.get("cancelled", {}).get("booking_count", 0) or 0
            ),
            net_revenue=self._decimal(net_revenue),
            currency="RUB",
        )

    @staticmethod
    def _decimal(value: Decimal | int | float | None) -> Decimal:
        if value is None:
            return Decimal("0.00")
        return value if isinstance(value, Decimal) else Decimal(str(value))

    @classmethod
    def _percentage(
        cls, value: Decimal | int, total: Decimal | int
    ) -> Decimal:
        value_decimal = cls._decimal(value)
        total_decimal = cls._decimal(total)
        if total_decimal == 0:
            return Decimal("0.00")
        return (value_decimal * 100 / total_decimal).quantize(
            MONEY_QUANTUM, rounding=ROUND_HALF_UP
        )
