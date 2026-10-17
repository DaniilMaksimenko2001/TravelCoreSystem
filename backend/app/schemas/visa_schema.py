from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class VisaCaseStatus(str, Enum):
    NOT_STARTED = "not_started"
    DOCUMENTS_REQUIRED = "documents_required"
    DOCUMENTS_REVIEW = "documents_review"
    READY_TO_SUBMIT = "ready_to_submit"
    APPOINTMENT_SCHEDULED = "appointment_scheduled"
    SUBMITTED = "submitted"
    UNDER_REVIEW = "under_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class VisaDocumentType(str, Enum):
    PASSPORT = "passport"
    PHOTO = "photo"
    APPLICATION = "application"
    FINANCIAL = "financial"
    ITINERARY = "itinerary"
    OTHER = "other"


class VisaCaseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    booking_traveler_id: int = Field(gt=0)
    country_id: int = Field(gt=0)
    manager_comment: str | None = Field(default=None, max_length=4000)


class VisaCaseUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    visa_required: bool | None = None
    manager_comment: str | None = Field(default=None, max_length=4000)

    @field_validator("visa_required")
    @classmethod
    def require_explicit_decision(cls, value: bool | None) -> bool:
        if value is None:
            raise ValueError("visa_required must be true or false when provided")
        return value


class VisaCaseStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: VisaCaseStatus
    comment: str | None = Field(default=None, max_length=4000)


class VisaCaseRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    booking_traveler_id: int
    country_id: int
    status: VisaCaseStatus
    visa_required: bool | None
    manager_comment: str | None
    created_by_user_id: int | None
    created_at: datetime
    updated_at: datetime


class VisaCaseHistoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    visa_case_id: int
    old_status: VisaCaseStatus | None
    new_status: VisaCaseStatus | None
    action: str
    user_id: int | None
    changed_at: datetime
    comment: str | None


class VisaDocumentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    visa_case_id: int
    document_type: VisaDocumentType
    original_filename: str
    mime_type: str
    size_bytes: int
    uploaded_at: datetime
    uploaded_by_user_id: int | None
