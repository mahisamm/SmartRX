from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from .models import DoctorAccessGrant, User


def require_patient_grant(db: Session, doctor: User, patient_phone: str) -> None:
    grant = db.get(DoctorAccessGrant, (patient_phone, doctor.phone))
    now = datetime.now(timezone.utc)
    if not grant or not grant.expires_at:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "patient consent required")
    expires = grant.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires <= now:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "patient consent expired")
