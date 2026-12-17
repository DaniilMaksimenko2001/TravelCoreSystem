import json
import os
from datetime import datetime
from decimal import Decimal
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.exceptions import InvalidStateError, NotFoundError
from app.models.booking_model import Booking, BookingItem
from app.models.client_model import Client
from app.repositories.booking_repository import BookingRepository
from app.schemas.flight_schema import FlightOffer


FONT_NAME = "TravelCoreCyrillic"


@lru_cache(maxsize=1)
def _register_font() -> None:
    if FONT_NAME in pdfmetrics.getRegisteredFontNames():
        return

    app_root = Path(__file__).resolve().parents[1]
    candidates = [
        app_root / "assets" / "fonts" / "DejaVuSans.ttf",
        Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / "arial.ttf",
        Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / "segoeui.ttf",
    ]
    font_path = next((path for path in candidates if path.is_file()), None)
    if font_path is None:
        raise RuntimeError(
            "A Cyrillic TrueType font is required to generate booking documents."
        )
    pdfmetrics.registerFont(TTFont(FONT_NAME, str(font_path)))


class DocumentService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.repository = BookingRepository(session)

    async def hotel_voucher(self, booking_id: int, item_id: int) -> bytes:
        return await run_in_threadpool(
            self._hotel_voucher_sync, booking_id, item_id
        )

    async def traveler_tickets(self, booking_id: int, traveler_id: int) -> bytes:
        return await run_in_threadpool(
            self._traveler_tickets_sync, booking_id, traveler_id
        )

    def _hotel_voucher_sync(self, booking_id: int, item_id: int) -> bytes:
        booking = self._document_booking(booking_id)
        item = next(
            (
                candidate
                for candidate in booking.items
                if candidate.id == item_id and candidate.item_type == "hotel"
            ),
            None,
        )
        if item is None:
            raise NotFoundError(
                f"Hotel item with id {item_id} was not found in booking {booking_id}"
            )

        hotel_name, city = self._hotel_details(item)
        guests = [
            self._client_name(traveler.client_id)
            for traveler in booking.travelers
        ]
        check_in = item.check_in
        check_out = item.check_out
        if check_in is None or check_out is None:
            raise NotFoundError(
                f"Hotel dates for item {item_id} were not found"
            )

        rows = [
            ("Номер брони", str(booking.id)),
            ("Отель", hotel_name),
            ("Город", city),
            ("Заезд", check_in.strftime("%d.%m.%Y")),
            ("Выезд", check_out.strftime("%d.%m.%Y")),
            ("Ночей", str((check_out - check_in).days)),
            ("Номеров", str(item.rooms or "—")),
            ("Гости", ", ".join(guests) if guests else "—"),
            ("Стоимость", self._money(item.line_total, item.currency)),
            ("Дата формирования", datetime.now().strftime("%d.%m.%Y %H:%M")),
        ]
        return self._render_pdf(
            f"Ваучер отеля — бронь №{booking.id}",
            rows,
            "Тестовый документ",
        )

    def _traveler_tickets_sync(self, booking_id: int, traveler_id: int) -> bytes:
        booking = self._document_booking(booking_id)
        traveler = next(
            (entry for entry in booking.travelers if entry.id == traveler_id),
            None,
        )
        if traveler is None:
            raise NotFoundError(
                f"Traveler with id {traveler_id} was not found in booking {booking_id}"
            )

        flights = sorted(
            (
                item
                for item in booking.items
                if item.item_type == "flight" and item.traveler_id == traveler_id
            ),
            key=lambda item: item.id,
        )
        if not flights:
            raise NotFoundError("У путешественника нет перелётов")

        traveler_name = self._client_name(traveler.client_id)
        pages: list[tuple[str, list[tuple[str, str]], str]] = []
        for item in flights:
            offer = FlightOffer.model_validate(json.loads(item.flight_snapshot or "{}"))
            itinerary = offer.itineraries[0] if offer.itineraries else None
            segments = itinerary.segments if itinerary else []
            first_segment = segments[0] if segments else None
            last_segment = segments[-1] if segments else None

            carrier = offer.carrier or (
                first_segment.carrier if first_segment is not None else None
            )
            flight_numbers = offer.flight_numbers or [
                segment.flight_number
                for segment in segments
                if segment.flight_number
            ]
            cabin_class = offer.cabin_class or next(
                (segment.cabin_class for segment in segments if segment.cabin_class),
                None,
            )
            departure_at = (
                itinerary.departure_at if itinerary else None
            ) or (first_segment.departure_at if first_segment else None)
            arrival_at = (
                itinerary.arrival_at if itinerary else None
            ) or (last_segment.arrival_at if last_segment else None)
            rows = [
                ("Номер брони", str(booking.id)),
                ("Путешественник", traveler_name),
                (
                    "Маршрут",
                    f"{itinerary.origin or '—'} → {itinerary.destination or '—'}"
                    if itinerary
                    else "—",
                ),
                ("Авиакомпания", carrier or "—"),
                ("Номер рейса", ", ".join(flight_numbers) or "—"),
                ("Класс", cabin_class or "—"),
                ("Вылет", self._date_time(departure_at)),
                ("Прилёт", self._date_time(arrival_at)),
                ("Цена", self._money(item.line_total, item.currency)),
                ("Номер документа", f"TC-{booking.id}-{item.id}"),
            ]
            pages.append(
                (
                    f"Билет — {traveler_name}",
                    rows,
                    "Тестовый документ, не является авиабилетом",
                )
            )

        return self._render_pdf_pages(pages)

    def _document_booking(self, booking_id: int) -> Booking:
        booking = self.repository.get(booking_id)
        if booking is None:
            raise NotFoundError(f"Booking with id {booking_id} was not found")
        if booking.status not in {"confirmed", "completed"}:
            raise InvalidStateError(
                "Документы доступны только для подтверждённой или завершённой брони"
            )
        return booking

    def _client_name(self, client_id: int) -> str:
        client = self.session.get(Client, client_id)
        if client is None:
            raise NotFoundError(f"Client with id {client_id} was not found")
        return f"{client.surname} {client.name}".strip()

    @staticmethod
    def _hotel_details(item: BookingItem) -> tuple[str, str]:
        if item.hotel is not None:
            return item.hotel.name, item.hotel.city
        name, separator, city = item.description.partition(", ")
        return name, city if separator else "—"

    @staticmethod
    def _money(amount: Decimal, currency: str) -> str:
        return f"{amount:,.2f} {currency}".replace(",", " ").replace(".", ",")

    @staticmethod
    def _date_time(value: datetime | None) -> str:
        return value.strftime("%d.%m.%Y %H:%M") if value is not None else "—"

    def _render_pdf(
        self, title: str, rows: list[tuple[str, str]], notice: str
    ) -> bytes:
        return self._render_pdf_pages([(title, rows, notice)])

    def _render_pdf_pages(
        self, pages: list[tuple[str, list[tuple[str, str]], str]]
    ) -> bytes:
        _register_font()
        styles = getSampleStyleSheet()
        normal = ParagraphStyle(
            "TravelCoreNormal",
            parent=styles["Normal"],
            fontName=FONT_NAME,
            fontSize=11,
            leading=16,
        )
        title_style = ParagraphStyle(
            "TravelCoreTitle",
            parent=styles["Title"],
            fontName=FONT_NAME,
            fontSize=17,
            leading=22,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#172B4D"),
        )
        notice_style = ParagraphStyle(
            "TravelCoreNotice",
            parent=normal,
            textColor=colors.HexColor("#9B1C1C"),
        )
        story = []
        for index, (title, rows, notice) in enumerate(pages):
            if index:
                story.append(PageBreak())
            story.extend(
                [
                    Paragraph(escape(title), title_style),
                    Spacer(1, 24),
                ]
            )
            story.extend(
                Paragraph(
                    f"<b>{escape(label)}:</b> {escape(value)}",
                    normal,
                )
                for label, value in rows
            )
            story.extend([Spacer(1, 20), Paragraph(escape(notice), notice_style)])

        output = BytesIO()
        SimpleDocTemplate(
            output,
            pagesize=A4,
            leftMargin=48,
            rightMargin=48,
            topMargin=48,
            bottomMargin=48,
        ).build(story)
        return output.getvalue()
