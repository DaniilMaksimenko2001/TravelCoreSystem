from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Unicode,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.tables import Base


VISA_CASE_STATUSES = (
    "not_started",
    "documents_required",
    "documents_review",
    "ready_to_submit",
    "appointment_scheduled",
    "submitted",
    "under_review",
    "approved",
    "rejected",
    "cancelled",
)


def utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class VisaCase(Base):
    __tablename__ = "visa_cases"
    __table_args__ = (
        CheckConstraint(
            "status IN ('not_started', 'documents_required', 'documents_review', "
            "'ready_to_submit', 'appointment_scheduled', 'submitted', "
            "'under_review', 'approved', 'rejected', 'cancelled')",
            name="ck_visa_cases_status",
        ),
        UniqueConstraint(
            "booking_traveler_id",
            "country_id",
            name="uq_visa_cases_traveler_country",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    booking_traveler_id: Mapped[int] = mapped_column(
        ForeignKey("booking_travelers.id"), nullable=False, index=True
    )
    country_id: Mapped[int] = mapped_column(
        ForeignKey("countries.id"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="not_started", index=True
    )
    visa_required: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    manager_comment: Mapped[str | None] = mapped_column(Unicode, nullable=True)
    created_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow_naive
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive
    )

    traveler = relationship("BookingTraveler")
    country = relationship("Country")
    created_by = relationship("User")
    documents: Mapped[list["VisaDocument"]] = relationship(
        back_populates="visa_case", cascade="all, delete-orphan"
    )
    history: Mapped[list["VisaCaseHistory"]] = relationship(
        back_populates="visa_case", cascade="all, delete-orphan"
    )


class VisaDocument(Base):
    __tablename__ = "visa_documents"
    __table_args__ = (
        CheckConstraint("size_bytes > 0", name="ck_visa_documents_size_positive"),
        CheckConstraint(
            "document_type IN ('passport', 'photo', 'application', 'financial', "
            "'itinerary', 'other')",
            name="ck_visa_documents_type",
        ),
        UniqueConstraint("storage_key", name="uq_visa_documents_storage_key"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    visa_case_id: Mapped[int] = mapped_column(
        ForeignKey("visa_cases.id"), nullable=False, index=True
    )
    document_type: Mapped[str] = mapped_column(String(30), nullable=False)
    original_filename: Mapped[str] = mapped_column(Unicode(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(64), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow_naive
    )
    uploaded_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    visa_case: Mapped[VisaCase] = relationship(back_populates="documents")
    uploaded_by = relationship("User")


class VisaCaseHistory(Base):
    __tablename__ = "visa_case_history"
    __table_args__ = (
        CheckConstraint(
            "old_status IS NULL OR old_status IN ('not_started', "
            "'documents_required', 'documents_review', 'ready_to_submit', "
            "'appointment_scheduled', 'submitted', 'under_review', 'approved', "
            "'rejected', 'cancelled')",
            name="ck_visa_history_old_status",
        ),
        CheckConstraint(
            "new_status IS NULL OR new_status IN ('not_started', "
            "'documents_required', 'documents_review', 'ready_to_submit', "
            "'appointment_scheduled', 'submitted', 'under_review', 'approved', "
            "'rejected', 'cancelled')",
            name="ck_visa_history_new_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    visa_case_id: Mapped[int] = mapped_column(
        ForeignKey("visa_cases.id"), nullable=False, index=True
    )
    old_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    new_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    changed_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow_naive
    )
    comment: Mapped[str | None] = mapped_column(Unicode, nullable=True)

    visa_case: Mapped[VisaCase] = relationship(back_populates="history")
    user = relationship("User")
