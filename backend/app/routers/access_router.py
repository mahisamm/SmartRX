from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..auth import require_role
from ..database import get_db
from ..models import DoctorAccessGrant, User
from ..schemas import AccessGrantIn, AccessGrantOut

router = APIRouter(prefix="/access-grants", tags=["consent"])


@router.get("", response_model=list[AccessGrantOut])
def list_grants(patient: User = Depends(require_role("patient")), db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    rows = db.query(DoctorAccessGrant).filter_by(patient_phone=patient.phone).all()
    result = []
    for row in rows:
        expires = row.expires_at
        if expires and expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if not expires or expires <= now:
            continue
        doctor = db.get(User, row.doctor_phone)
        if doctor:
            result.append(AccessGrantOut(doctor_phone=doctor.phone, doctor_name=doctor.name, expires_at=expires))
    return result


@router.post("", response_model=AccessGrantOut, status_code=status.HTTP_201_CREATED)
def grant_access(body: AccessGrantIn, patient: User = Depends(require_role("patient")), db: Session = Depends(get_db)):
    doctor = db.get(User, body.doctor_phone)
    if not doctor or doctor.role != "doctor":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "verified doctor account not found")
    expires = datetime.now(timezone.utc) + timedelta(hours=body.expires_in_hours)
    grant = db.get(DoctorAccessGrant, (patient.phone, doctor.phone))
    if grant:
        grant.expires_at = expires
    else:
        db.add(DoctorAccessGrant(patient_phone=patient.phone, doctor_phone=doctor.phone, expires_at=expires))
    db.commit()
    return AccessGrantOut(doctor_phone=doctor.phone, doctor_name=doctor.name, expires_at=expires)


@router.delete("/{doctor_phone}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_access(doctor_phone: str, patient: User = Depends(require_role("patient")), db: Session = Depends(get_db)):
    grant = db.get(DoctorAccessGrant, (patient.phone, doctor_phone))
    if grant:
        db.delete(grant)
        db.commit()
