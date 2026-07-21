"""Pydantic schemas — request/response shapes + LLM-output validation."""
import datetime as dt
from typing import Literal, Optional

import re
from pydantic import BaseModel, Field, field_validator


def _phone(value: str) -> str:
    normalized = re.sub(r"[\s()\-]", "", value or "")
    if not re.fullmatch(r"\+?[1-9]\d{7,14}", normalized):
        raise ValueError("enter a valid phone number with country code")
    return normalized


# ---- auth ----
class RegisterIn(BaseModel):
    phone: str = Field(min_length=8, max_length=16)
    name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=10, max_length=128)
    role: Literal["patient", "doctor"]
    hospital_name: Optional[str] = Field(None, max_length=160)
    specialization: Optional[str] = Field(None, max_length=100)
    doctor_registration_code: Optional[str] = Field(None, max_length=128)

    _normalize_phone = field_validator("phone", mode="before")(_phone)

    @field_validator("password")
    @classmethod
    def strong_password(cls, value: str) -> str:
        if not (re.search(r"[A-Za-z]", value) and re.search(r"\d", value)):
            raise ValueError("password must contain letters and numbers")
        return value


class LoginIn(BaseModel):
    phone: str
    password: str
    _normalize_phone = field_validator("phone", mode="before")(_phone)


class UserOut(BaseModel):
    phone: str
    name: str
    role: str


class AuthOut(BaseModel):
    token: str
    user: UserOut


# ---- medicines / prescriptions ----
class MedicineOut(BaseModel):
    name: str
    dose: Optional[str] = None
    frequency: Optional[str] = None
    duration: Optional[str] = None
    instructions: Optional[str] = None


class MedicineIn(BaseModel):
    name: str = Field(min_length=1)
    dose: Optional[str] = None
    frequency: Optional[str] = None
    duration: Optional[str] = None
    instructions: Optional[str] = None


class ExtractionResult(BaseModel):
    """What the OCR/AI layer returns. Validates raw Gemini JSON."""
    doctor_name: Optional[str] = None
    hospital: Optional[str] = None
    date: Optional[dt.date] = None
    engine: str
    confidence: Optional[float] = None
    medicines: list[MedicineOut] = []


class PrescriptionOut(BaseModel):
    id: int
    phone: str
    doctor_name: Optional[str] = None
    hospital: Optional[str] = None
    date: Optional[dt.date] = None
    engine: Optional[str] = None
    confidence: Optional[float] = None
    medicines: list[MedicineOut] = []
    review_status: str = "verified"


class PrescriptionLite(BaseModel):
    id: int
    doctor_name: Optional[str] = None
    hospital: Optional[str] = None
    date: Optional[dt.date] = None
    image_path: Optional[str] = None
    medicines: list[MedicineOut] = []
    review_status: str = "verified"


class PrescriptionPatch(BaseModel):
    """Partial update for editing extracted prescription data."""
    doctor_name: Optional[str] = None
    hospital: Optional[str] = None
    date: Optional[dt.date] = None
    medicines: Optional[list[MedicineIn]] = None


class PatientLogOut(BaseModel):
    phone: str
    name: str
    prescriptions: list[PrescriptionLite] = []


# ---- structured summary ----
class StructuredMed(BaseModel):
    name: str
    dose: Optional[str] = None
    frequency: Optional[str] = None
    last_prescribed: Optional[str] = None
    status: str = "unknown"  # "ongoing" | "completed" | "unknown"


class StructuredCondition(BaseModel):
    name: str
    onset: Optional[str] = None
    status: str = "unknown"  # "stable" | "improving" | "worsening" | "unknown"

class DrugInteraction(BaseModel):
    medicines: list[str]
    severity: str = "moderate"  # "mild" | "moderate" | "severe"
    description: str = ""
    sources: list[str] = []
    confidence: Optional[float] = None

class StructuredSummary(BaseModel):
    clinical_notes: str
    current_medicines: list[StructuredMed] = []
    conditions: list[StructuredCondition] = []
    allergies: list[str] = []
    interactions: list[DrugInteraction] = []
    last_consultation: Optional[str] = None
    trend: str = "insufficient_data"  # "stable" | "improving" | "worsening" | "insufficient_data"


class SummaryOut(BaseModel):
    phone: str
    name: str
    summary: str
    structured: Optional[StructuredSummary] = None
    medicine_count: int
    generated_at: Optional[dt.datetime] = None
    ai_generated: bool = True
    data_quality_notice: str = "AI-assisted summary. Verify against source prescriptions and the patient."
    source_prescription_ids: list[int] = []
    stub_mode: bool = False

class InteractionReportOut(BaseModel):
    phone: str
    name: str
    medicines_analyzed: list[str] = []
    interactions: list[DrugInteraction] = []
    signal_counts: dict[str, int] = {}
    generated_at: Optional[dt.datetime] = None


# ---- doctor notes ----
class NoteIn(BaseModel):
    note: str = Field(min_length=1, max_length=2000)


class NoteOut(BaseModel):
    id: int
    note: str
    created_at: dt.datetime
    doctor_name: str


class NotesListOut(BaseModel):
    notes: list[NoteOut] = []


# ---- user settings ----
class SettingsPatch(BaseModel):
    language: Optional[Literal["en", "hi"]] = None
    notifications_enabled: Optional[bool] = None
    reminder_time: Optional[str] = None
    hospital_name: Optional[str] = Field(None, max_length=160)
    specialization: Optional[str] = Field(None, max_length=100)


class SettingsOut(BaseModel):
    language: str
    notifications_enabled: bool
    reminder_time: str
    hospital_name: Optional[str] = None
    specialization: Optional[str] = None


# ---- audit log ----
class AuditEntry(BaseModel):
    id: int
    accessed_by_name: str
    accessed_by_phone: str
    patient_phone: str
    action: str
    accessed_at: dt.datetime


class AuditLogOut(BaseModel):
    entries: list[AuditEntry] = []


class AccessGrantIn(BaseModel):
    doctor_phone: str
    expires_in_hours: int = Field(default=24, ge=1, le=720)
    _normalize_phone = field_validator("doctor_phone")(_phone)


class AccessGrantOut(BaseModel):
    doctor_phone: str
    doctor_name: str
    expires_at: dt.datetime
