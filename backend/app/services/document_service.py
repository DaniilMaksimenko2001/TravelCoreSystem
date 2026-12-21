import hashlib
import json
import os
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.exceptions import InvalidStateError, NotFoundError
from app.models.booking_model import Booking, BookingItem
from app.models.client_model import Client
from app.models.country_model import Country
from app.models.payment_model import CancellationRule, Payment
from app.repositories.booking_repository import BookingRepository
from app.schemas.flight_schema import FlightOffer


FONT_NAME = "TravelCoreCyrillic"
SYMBOL_FONT_NAME = "TravelCoreSymbols"
ACCENT = colors.HexColor("#176B87")
INK = colors.HexColor("#19313D")
MUTED = colors.HexColor("#647681")
PALE = colors.HexColor("#F0F6F8")
LINE = colors.HexColor("#D5E0E4")


@dataclass(frozen=True)
class TravelerDocumentData:
    name_cyrillic: str
    name_latin: str
    passport: str


@dataclass(frozen=True)
class HotelVoucherData:
    booking_id: int
    voucher_number: str
    issued_at: datetime
    hotel_name: str
    stars: int | None
    city: str
    country: str
    check_in: date
    check_out: date
    rooms: int
    guests: tuple[TravelerDocumentData, ...]
    nightly_price: Decimal | None
    total: Decimal
    currency: str
    payment_status: str
    cancellation_terms: str


@dataclass(frozen=True)
class TicketDocumentData:
    booking_id: int
    pnr: str
    ticket_number: str
    issued_at: datetime
    passenger: TravelerDocumentData
    origin: str
    destination: str
    departure_at: datetime | None
    arrival_at: datetime | None
    duration_minutes: int | None
    carrier: str
    flight_numbers: str
    cabin_class: str
    baggage: str
    total: Decimal
    currency: str


CYRILLIC_TRANSLITERATION = str.maketrans({
    "А": "A", "Б": "B", "В": "V", "Г": "G", "Д": "D", "Е": "E",
    "Ё": "E", "Ж": "ZH", "З": "Z", "И": "I", "Й": "I", "К": "K",
    "Л": "L", "М": "M", "Н": "N", "О": "O", "П": "P", "Р": "R",
    "С": "S", "Т": "T", "У": "U", "Ф": "F", "Х": "KH", "Ц": "TS",
    "Ч": "CH", "Ш": "SH", "Щ": "SHCH", "Ъ": "", "Ы": "Y", "Ь": "",
    "Э": "E", "Ю": "YU", "Я": "YA",
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e",
    "ё": "e", "ж": "zh", "з": "z", "и": "i", "й": "i", "к": "k",
    "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r",
    "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "shch", "ъ": "", "ы": "y", "ь": "",
    "э": "e", "ю": "yu", "я": "ya",
})


@lru_cache(maxsize=1)
def _register_font() -> None:
    if FONT_NAME in pdfmetrics.getRegisteredFontNames():
        return
    app_root = Path(__file__).resolve().parents[1]
    windows_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    candidates = [
        app_root / "assets" / "fonts" / "DejaVuSans.ttf",
        windows_fonts / "arial.ttf",
        windows_fonts / "segoeui.ttf",
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/dejavu/DejaVuSans.ttf"),
    ]
    font_path = next((path for path in candidates if path.is_file()), None)
    if font_path is None:
        raise RuntimeError(
            "A Cyrillic TrueType font is required to generate booking documents."
        )
    pdfmetrics.registerFont(TTFont(FONT_NAME, str(font_path)))
    symbol_candidates = [
        app_root / "assets" / "fonts" / "DejaVuSans.ttf",
        windows_fonts / "seguisym.ttf",
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/dejavu/DejaVuSans.ttf"),
    ]
    symbol_path = next((path for path in symbol_candidates if path.is_file()), None)
    if symbol_path is None:
        raise RuntimeError("A TrueType font with star and airplane symbols is required.")
    pdfmetrics.registerFont(TTFont(SYMBOL_FONT_NAME, str(symbol_path)))


class DocumentService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.repository = BookingRepository(session)

    async def hotel_voucher(self, booking_id: int, item_id: int) -> bytes:
        return await run_in_threadpool(self._hotel_voucher_sync, booking_id, item_id)

    async def traveler_tickets(self, booking_id: int, traveler_id: int) -> bytes:
        return await run_in_threadpool(
            self._traveler_tickets_sync, booking_id, traveler_id
        )

    def _hotel_voucher_sync(self, booking_id: int, item_id: int) -> bytes:
        booking = self._document_booking(booking_id)
        item = next(
            (
                candidate for candidate in booking.items
                if candidate.id == item_id and candidate.item_type == "hotel"
            ),
            None,
        )
        if item is None:
            raise NotFoundError(
                f"Hotel item with id {item_id} was not found in booking {booking_id}"
            )
        if item.check_in is None or item.check_out is None:
            raise NotFoundError(f"Hotel dates for item {item_id} were not found")

        hotel = item.hotel
        country = self.session.get(Country, hotel.country_id) if hotel else None
        data = HotelVoucherData(
            booking_id=booking.id,
            voucher_number=f"TC-V-{booking.id:08d}-{item.id:04d}",
            issued_at=datetime.now(),
            hotel_name=hotel.name if hotel else item.description.partition(", ")[0],
            stars=hotel.stars if hotel else None,
            city=hotel.city if hotel else self._description_city(item.description),
            country=country.name if country else "Не указана",
            check_in=item.check_in,
            check_out=item.check_out,
            rooms=item.rooms or 1,
            guests=tuple(
                self._traveler_data(traveler.client_id)
                for traveler in booking.travelers
            ),
            nightly_price=hotel.price_per_night if hotel else None,
            total=item.line_total,
            currency=item.currency,
            payment_status=self._payment_status(booking),
            cancellation_terms=self._cancellation_terms(booking, item),
        )
        return self._render_voucher(data)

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
                item for item in booking.items
                if item.item_type == "flight" and item.traveler_id == traveler_id
            ),
            key=lambda item: item.id,
        )
        if not flights:
            raise NotFoundError("У путешественника нет перелётов")
        passenger = self._traveler_data(traveler.client_id)
        return self._render_tickets([
            self._ticket_data(booking, passenger, item) for item in flights
        ])

    def _ticket_data(
        self, booking: Booking, passenger: TravelerDocumentData, item: BookingItem
    ) -> TicketDocumentData:
        offer = FlightOffer.model_validate(json.loads(item.flight_snapshot or "{}"))
        itinerary = offer.itineraries[0] if offer.itineraries else None
        segments = itinerary.segments if itinerary else []
        first_segment = segments[0] if segments else None
        last_segment = segments[-1] if segments else None
        departure = (itinerary.departure_at if itinerary else None) or (
            first_segment.departure_at if first_segment else None
        )
        arrival = (itinerary.arrival_at if itinerary else None) or (
            last_segment.arrival_at if last_segment else None
        )
        duration = itinerary.duration_minutes if itinerary else None
        if duration is None and departure is not None and arrival is not None:
            duration = int((arrival - departure).total_seconds() // 60)
        digest = hashlib.sha256(
            f"TravelCore:{booking.id}:{item.id}:{item.traveler_id}".encode("ascii")
        ).hexdigest().upper()
        return TicketDocumentData(
            booking_id=booking.id,
            pnr=digest[:6],
            ticket_number=str(
                1_000_000_000_000
                + int(digest[6:18], 16) % 9_000_000_000_000
            ),
            issued_at=datetime.now(),
            passenger=passenger,
            origin=(itinerary.origin if itinerary else None)
            or (first_segment.origin if first_segment else None) or "—",
            destination=(itinerary.destination if itinerary else None)
            or (last_segment.destination if last_segment else None) or "—",
            departure_at=departure,
            arrival_at=arrival,
            duration_minutes=duration,
            carrier=offer.carrier
            or (first_segment.carrier if first_segment else None)
            or "Не указана",
            flight_numbers=", ".join(
                offer.flight_numbers
                or [s.flight_number for s in segments if s.flight_number]
            ) or "Не указан",
            cabin_class=offer.cabin_class
            or next((s.cabin_class for s in segments if s.cabin_class), None)
            or "Не указан",
            baggage=", ".join(bag for s in segments for bag in s.baggage)
            or "Не указано",
            total=item.line_total,
            currency=item.currency,
        )

    def _document_booking(self, booking_id: int) -> Booking:
        booking = self.repository.get(booking_id)
        if booking is None:
            raise NotFoundError(f"Booking with id {booking_id} was not found")
        if booking.status not in {"confirmed", "completed"}:
            raise InvalidStateError(
                "Документы доступны только для подтверждённой или завершённой брони"
            )
        return booking

    def _traveler_data(self, client_id: int) -> TravelerDocumentData:
        client = self.session.get(Client, client_id)
        if client is None:
            raise NotFoundError(f"Client with id {client_id} was not found")
        full_name = f"{client.surname} {client.name}".strip()
        latin_surname = client.surname.translate(CYRILLIC_TRANSLITERATION).upper()
        latin_name = client.name.translate(CYRILLIC_TRANSLITERATION).upper()
        return TravelerDocumentData(
            name_cyrillic=full_name,
            name_latin=f"{latin_surname}/{latin_name}",
            passport=self._mask_passport(client.passport),
        )

    def _payment_status(self, booking: Booking) -> str:
        payments = self.session.scalars(
            select(Payment).where(Payment.booking_id == booking.id)
        ).all()
        successful = [payment for payment in payments if payment.status == "succeeded"]
        if any(payment.requires_manual_review for payment in successful):
            return "Оплата требует ручной проверки"
        paid = sum((payment.amount for payment in successful), Decimal("0.00"))
        if successful and paid >= booking.total_price:
            return "Оплачено полностью"
        if paid > 0:
            return (
                f"Оплачено частично: {self._money(paid, booking.currency)} "
                f"из {self._money(booking.total_price, booking.currency)}"
            )
        if any(payment.status == "pending" for payment in payments):
            return "Ожидает оплаты"
        if payments:
            return "Статус оплаты: " + ", ".join(sorted({p.status for p in payments}))
        return f"Оплата не подтверждена (статус брони: {booking.status})"

    def _cancellation_terms(self, booking: Booking, item: BookingItem) -> str:
        rules = self.session.scalars(
            select(CancellationRule).where(
                (CancellationRule.booking_id == booking.id)
                | (
                    CancellationRule.booking_id.is_(None)
                    & (CancellationRule.tour_id == booking.tour_id)
                )
            )
        ).all()
        if not rules:
            return "Условия отмены в системе не указаны."
        descriptions = []
        for rule in rules:
            date_range = (
                f"{self._date(rule.valid_from) if rule.valid_from else 'без начала'}"
                f" — {self._date(rule.valid_until) if rule.valid_until else 'без окончания'}"
            )
            day_range = (
                f"{rule.days_before_departure_min if rule.days_before_departure_min is not None else 'без минимума'}"
                f"–{rule.days_before_departure_max if rule.days_before_departure_max is not None else 'без максимума'}"
                " дн. до выезда"
            )
            if not rule.is_cancellation_allowed:
                condition = "отмена не разрешена"
            elif rule.retention_percent is not None:
                condition = f"удержание {rule.retention_percent}%"
            elif rule.fixed_retention_amount is not None:
                currency = rule.fixed_currency or item.currency
                condition = (
                    "удержание "
                    f"{self._money(rule.fixed_retention_amount, currency)}"
                )
            else:
                condition = "удержание не указано"
            descriptions.append(
                f"{date_range}; {day_range}: {condition}"
            )
        return "Правила: " + "; ".join(descriptions)

    @staticmethod
    def _description_city(description: str) -> str:
        _, separator, city = description.partition(", ")
        return city if separator else "Не указан"

    @staticmethod
    def _mask_passport(passport: str | None) -> str:
        if not passport:
            return "Не указан"
        return f"{'*' * max(4, len(passport) - 4)}{passport[-4:]}"

    @staticmethod
    def _money(amount: Decimal, currency: str) -> str:
        return f"{amount:,.2f} {currency}".replace(",", " ").replace(".", ",")

    @staticmethod
    def _date(value: date) -> str:
        return value.strftime("%d.%m.%Y")

    @staticmethod
    def _date_time(value: datetime | None) -> str:
        return value.strftime("%d.%m.%Y %H:%M") if value is not None else "Не указано"

    @staticmethod
    def _qr(payload: str, size: int = 64) -> Drawing:
        widget = QrCodeWidget(payload)
        bounds = widget.getBounds()
        width, height = bounds[2] - bounds[0], bounds[3] - bounds[1]
        drawing = Drawing(
            size, size, transform=[size / width, 0, 0, size / height, 0, 0]
        )
        drawing.add(widget)
        return drawing

    @staticmethod
    def _styles() -> dict[str, ParagraphStyle]:
        _register_font()
        base = getSampleStyleSheet()["Normal"]
        return {
            "body": ParagraphStyle(
                "TravelCoreBody", parent=base, fontName=FONT_NAME,
                fontSize=9, leading=12, textColor=INK,
            ),
            "small": ParagraphStyle(
                "TravelCoreSmall", parent=base, fontName=FONT_NAME,
                fontSize=7.5, leading=10, textColor=MUTED,
            ),
            "value": ParagraphStyle(
                "TravelCoreValue", parent=base, fontName=FONT_NAME,
                fontSize=10, leading=13, textColor=INK,
            ),
            "section": ParagraphStyle(
                "TravelCoreSection", parent=base, fontName=FONT_NAME,
                fontSize=10, leading=13, textColor=ACCENT,
            ),
            "center": ParagraphStyle(
                "TravelCoreCenter", parent=base, fontName=FONT_NAME,
                fontSize=8, leading=11, textColor=MUTED, alignment=1,
            ),
            "airport": ParagraphStyle(
                "TravelCoreAirport", parent=base, fontName=FONT_NAME,
                fontSize=25, leading=28, textColor=INK, alignment=1,
            ),
        }

    @staticmethod
    def _field(
        label: str,
        value: str,
        style: ParagraphStyle,
        value_font: str = FONT_NAME,
    ) -> Paragraph:
        return Paragraph(
            f'<font size="7" color="#647681">{escape(label.upper())}</font>'
            f'<br/><font name="{value_font}"><b>{escape(value)}</b></font>',
            style,
        )

    def _section(
        self, title: str, rows: list[list[object]], widths: list[float]
    ) -> list[object]:
        styles = self._styles()
        heading = Table(
            [[Paragraph(escape(title.upper()), styles["section"])]],
            colWidths=[sum(widths)],
        )
        heading.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), PALE),
            ("BOX", (0, 0), (-1, -1), 0.5, LINE),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        grid = Table(rows, colWidths=widths, hAlign="LEFT")
        grid.setStyle(TableStyle([
            ("BOX", (0, 0), (-1, -1), 0.5, LINE),
            ("INNERGRID", (0, 0), (-1, -1), 0.35, LINE),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 9),
            ("RIGHTPADDING", (0, 0), (-1, -1), 9),
            ("TOPPADDING", (0, 0), (-1, -1), 7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ]))
        return [heading, grid, Spacer(1, 8)]

    def _header(self, title: str, subtitle: str, right: str) -> Table:
        logo = Paragraph(
            f'<font name="{FONT_NAME}" size="19" color="#FFFFFF"><b>TravelCore</b></font>'
            f'<br/><font name="{FONT_NAME}" size="8" color="#D8E9EF">{escape(subtitle)}</font>',
            self._styles()["body"],
        )
        heading = Paragraph(
            f'<font name="{FONT_NAME}" size="12" color="#FFFFFF"><b>{escape(title)}</b></font>'
            f'<br/><font name="{FONT_NAME}" size="8" color="#D8E9EF">{escape(right)}</font>',
            self._styles()["body"],
        )
        table = Table([[logo, heading]], colWidths=[210, 300])
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), ACCENT),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("ALIGN", (1, 0), (1, 0), "RIGHT"),
            ("LEFTPADDING", (0, 0), (-1, -1), 14),
            ("RIGHTPADDING", (0, 0), (-1, -1), 14),
            ("TOPPADDING", (0, 0), (-1, -1), 12),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 12),
        ]))
        return table

    def _render_voucher(self, data: HotelVoucherData) -> bytes:
        styles = self._styles()
        width = A4[0] - 84
        half = width / 2
        nights = (data.check_out - data.check_in).days
        stars = f"{'★' * data.stars}{'☆' * (5 - data.stars)}" if data.stars else "Не указана"
        story: list[object] = [
            self._header(
                "ВАУЧЕР / HOTEL VOUCHER",
                "Подтверждение размещения",
                f"Ваучер {data.voucher_number}  |  Бронь №{data.booking_id}",
            ),
            Spacer(1, 12),
        ]
        story.extend(self._section("Отель", [[
            self._field("Название", data.hotel_name, styles["value"]),
            self._field(
                "Категория", stars, styles["value"], value_font=SYMBOL_FONT_NAME
            ),
        ], [
            self._field("Местоположение", f"{data.city}, {data.country}", styles["value"]),
            self._field("Тип номера", "Не указан в системе", styles["value"]),
        ]], [half, half]))
        story.extend(self._section("Проживание", [[
            self._field("Заезд", f"{self._date(data.check_in)} · после 14:00", styles["value"]),
            self._field("Выезд", f"{self._date(data.check_out)} · до 12:00", styles["value"]),
        ], [
            self._field("Ночей", str(nights), styles["value"]),
            self._field("Номеров", str(data.rooms), styles["value"]),
        ], [
            self._field("Питание", "Не указано в системе", styles["value"]),
            self._field("Дата выдачи", data.issued_at.strftime("%d.%m.%Y"), styles["value"]),
        ]], [half, half]))

        guest_rows = [[
            Paragraph(
                f"{escape(guest.name_cyrillic)}<br/>"
                f'<font size="8" color="#647681">'
                f'{escape(guest.name_latin.replace("/", " "))}</font>',
                styles["value"],
            ),
            self._field("Документ", guest.passport, styles["value"]),
        ] for guest in data.guests] or [[
            Paragraph("Гости не указаны", styles["body"]), ""
        ]]
        story.extend(self._section("Гости", guest_rows, [half, half]))
        nightly = (
            self._money(data.nightly_price, data.currency)
            if data.nightly_price is not None else "Не указана"
        )
        story.extend(self._section("Оплата", [[
            self._field("Статус", data.payment_status, styles["value"]),
            self._field("Стоимость за ночь", nightly, styles["value"]),
        ], [
            self._field("Итого за размещение", self._money(data.total, data.currency), styles["value"]),
            self._field("Номер брони", str(data.booking_id), styles["value"]),
        ]], [half, half]))
        important = Paragraph(
            "<b>При заезде предъявите этот ваучер и документ, удостоверяющий личность.</b>"
            f"<br/>Условия отмены: {escape(data.cancellation_terms)}"
            "<br/>Контакты компании: не указаны в системе. "
            "Экстренный телефон: не указан в системе.",
            styles["body"],
        )
        story.extend(self._section("Важная информация", [[important]], [width]))
        footer = Table([[
            self._qr(
                f"TravelCore|BOOKING={data.booking_id}|VOUCHER={data.voucher_number}"
            ),
            Paragraph(
                "Документ сформирован автоматически.<br/>"
                "Учебный проект TravelCore. Демонстрационный документ, "
                "не является действительным подтверждением брони.",
                styles["small"],
            ),
        ]], colWidths=[76, width - 76])
        footer.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LINEABOVE", (0, 0), (-1, -1), 0.6, LINE),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
        ]))
        story.append(footer)
        return self._build_pdf(story)

    def _render_tickets(self, tickets: list[TicketDocumentData]) -> bytes:
        styles = self._styles()
        width = A4[0] - 84
        half = width / 2
        story: list[object] = []
        for index, ticket in enumerate(tickets):
            if index:
                story.append(PageBreak())
            story.extend([
                self._header(
                    "МАРШРУТНАЯ КВИТАНЦИЯ ЭЛЕКТРОННОГО БИЛЕТА",
                    "E-TICKET ITINERARY RECEIPT",
                    f"PNR {ticket.pnr}  |  № {ticket.ticket_number}",
                ),
                Spacer(1, 8),
                Paragraph(
                    f'<font name="{FONT_NAME}" size="8" color="#647681">'
                    f"БРОНЬ {ticket.booking_id}  ·  ВЫДАН {ticket.issued_at:%d.%m.%Y}</font>",
                    styles["body"],
                ),
                Spacer(1, 8),
            ])
            route = Table([[
                Paragraph(escape(ticket.origin), styles["airport"]),
                Paragraph(
                    f'<font name="{SYMBOL_FONT_NAME}">✈</font>',
                    styles["airport"],
                ),
                Paragraph(escape(ticket.destination), styles["airport"]),
            ], [
                Paragraph("ВЫЛЕТ · IATA", styles["center"]),
                Paragraph(
                    f"{self._duration(ticket.duration_minutes)}<br/>----------",
                    styles["center"],
                ),
                Paragraph("ПРИЛЁТ · IATA", styles["center"]),
            ]], colWidths=[half * 0.36, half * 0.28, half * 0.36])
            route.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), PALE),
                ("BOX", (0, 0), (-1, -1), 0.6, LINE),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]))
            story.extend([route, Spacer(1, 8)])
            story.extend(self._section("Пассажир", [[
                self._field("Фамилия / имя", ticket.passenger.name_latin, styles["value"]),
                self._field("ФИО", ticket.passenger.name_cyrillic, styles["value"]),
            ], [
                self._field("Документ", ticket.passenger.passport, styles["value"]),
                self._field("Код бронирования (PNR)", ticket.pnr, styles["value"]),
            ]], [half, half]))
            story.extend(self._section("Маршрут и рейс", [[
                self._field("Вылет", self._date_time(ticket.departure_at), styles["value"]),
                self._field("Прилёт", self._date_time(ticket.arrival_at), styles["value"]),
            ], [
                self._field("Авиакомпания", ticket.carrier, styles["value"]),
                self._field("Номер рейса", ticket.flight_numbers, styles["value"]),
            ], [
                self._field("Класс обслуживания", ticket.cabin_class, styles["value"]),
                self._field("Багаж", ticket.baggage, styles["value"]),
            ], [
                self._field("Терминал / выход", "Не указаны", styles["value"]),
                self._field("Номер билета", ticket.ticket_number, styles["value"]),
            ]], [half, half]))
            story.extend(self._section("Тариф и оплата", [[
                self._field("Тариф", "Не указан в системе", styles["value"]),
                self._field("Таксы", "Не указаны в системе", styles["value"]),
            ], [
                self._field("Итого", self._money(ticket.total, ticket.currency), styles["value"]),
                self._field("Валюта", ticket.currency, styles["value"]),
            ]], [half, half]))
            stub = Table([[
                Paragraph(f"BOARDING PASS<br/><b>{escape(ticket.pnr)}</b>", styles["center"]),
            ]], colWidths=[94])
            stub.setStyle(TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]))
            receipt_footer = Table([[
                self._qr(f"TravelCore|PNR={ticket.pnr}|TICKET={ticket.ticket_number}"),
                Paragraph(
                    "<b>Электронный билет. Предъявите паспорт при регистрации.</b>"
                    "<br/>Документ сформирован автоматически.",
                    styles["body"],
                ),
                stub,
            ]], colWidths=[76, width - 180, 104])
            receipt_footer.setStyle(TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LINEABOVE", (0, 0), (-1, -1), 0.8, ACCENT),
                ("LINEBEFORE", (2, 0), (2, 0), 0.8, ACCENT),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
            ]))
            story.extend([
                receipt_footer,
                Spacer(1, 5),
                Paragraph(
                    "Учебный проект TravelCore. Демонстрационный документ, "
                    "не является действительным проездным документом или подтверждением брони.",
                    styles["small"],
                ),
            ])
        return self._build_pdf(story)

    @staticmethod
    def _duration(minutes: int | None) -> str:
        if minutes is None:
            return "Длительность не указана"
        return f"{minutes // 60} ч {minutes % 60:02d} мин"

    @staticmethod
    def _build_pdf(story: list[object]) -> bytes:
        output = BytesIO()
        SimpleDocTemplate(
            output,
            pagesize=A4,
            leftMargin=42,
            rightMargin=42,
            topMargin=36,
            bottomMargin=34,
            title="TravelCore — демонстрационный документ",
            author="TravelCore",
        ).build(story)
        return output.getvalue()
