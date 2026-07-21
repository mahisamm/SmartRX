"""Patient endpoints: upload prescription, view/edit/delete medicine log."""
import os
import uuid
import hashlib
import io
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, status
from fastapi.responses import FileResponse
from PIL import Image, UnidentifiedImageError
from sqlalchemy.orm import Session

from ..auth import current_user, require_role
from ..config import get_settings
from ..database import get_db
from ..models import User, Prescription, Medicine, AccessLog, PrescriptionReview
from ..access_control import require_patient_grant
from ..ocr import extract_prescription
from ..schemas import (
    PrescriptionOut, MedicineOut, PatientLogOut, PrescriptionLite, PrescriptionPatch,
)

settings = get_settings()
router = APIRouter(tags=["prescriptions"])


def _rx_to_out(rx: Prescription, phone: str) -> PrescriptionOut:
    review = rx.review
    return PrescriptionOut(
        id=rx.id,
        phone=phone,
        doctor_name=rx.doctor_name,
        hospital=rx.hospital,
        date=rx.date,
        engine=rx.engine,
        confidence=rx.confidence,
        medicines=[MedicineOut.model_validate(m, from_attributes=True) for m in rx.medicines],
        review_status=review.status if review else "verified",
    )


@router.post("/upload", response_model=PrescriptionOut, status_code=status.HTTP_201_CREATED)
async def upload_prescription(
    file: UploadFile = File(...),
    user: User = Depends(require_role("patient")),
    db: Session = Depends(get_db),
):
    if file.content_type not in settings.allowed_image_types:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "file must be a JPEG or PNG image")

    data = await file.read()
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "image exceeds 10MB limit")

    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "image is empty")
    try:
        image = Image.open(io.BytesIO(data))
        image.verify()
        if image.format not in {"JPEG", "PNG"}:
            raise ValueError("unsupported image")
    except (UnidentifiedImageError, OSError, ValueError):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "file content is not a valid JPEG or PNG")

    digest = hashlib.sha256(data).hexdigest()
    duplicate = db.query(PrescriptionReview).filter_by(patient_phone=user.phone, content_sha256=digest).first()
    if duplicate:
        raise HTTPException(status.HTTP_409_CONFLICT, f"this prescription was already uploaded as #{duplicate.prescription_id}")

    try:
        result = extract_prescription(data, file.content_type)
    except Exception:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "could not read prescription image")

    os.makedirs(settings.upload_dir, exist_ok=True)
    ext = ".png" if "png" in (file.content_type or "") else ".jpg"
    image_path = os.path.join(settings.upload_dir, f"{uuid.uuid4().hex}{ext}")
    with open(image_path, "wb") as fh:
        fh.write(data)

    rx = Prescription(
        patient_phone=user.phone,
        doctor_name=result.doctor_name,
        hospital=result.hospital,
        date=result.date,
        image_path=image_path,
        engine=result.engine,
        confidence=result.confidence,
        medicines=[Medicine(**m.model_dump()) for m in result.medicines],
    )
    db.add(rx)
    db.flush()
    review = PrescriptionReview(prescription_id=rx.id, patient_phone=user.phone, status="pending", content_sha256=digest)
    db.add(review)
    db.commit()
    db.refresh(rx)
    return _rx_to_out(rx, user.phone)


@router.patch("/prescription/{rx_id}", response_model=PrescriptionOut)
def patch_prescription(
    rx_id: int,
    body: PrescriptionPatch,
    user: User = Depends(require_role("patient")),
    db: Session = Depends(get_db),
):
    rx = db.get(Prescription, rx_id)
    if not rx or rx.patient_phone != user.phone:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "access denied")

    if body.doctor_name is not None:
        rx.doctor_name = body.doctor_name
    if body.hospital is not None:
        rx.hospital = body.hospital
    if body.date is not None:
        rx.date = body.date

    if body.medicines is not None:
        for m in list(rx.medicines):
            db.delete(m)
        db.flush()
        for med in body.medicines:
            db.add(Medicine(prescription_id=rx.id, **med.model_dump()))

    if rx.review:
        rx.review.status = "verified"
        rx.review.verified_at = datetime.now(timezone.utc)

    db.commit()
    db.refresh(rx)
    return _rx_to_out(rx, user.phone)


@router.delete("/prescription/{rx_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_prescription(
    rx_id: int,
    user: User = Depends(require_role("patient")),
    db: Session = Depends(get_db),
):
    rx = db.get(Prescription, rx_id)
    if not rx or rx.patient_phone != user.phone:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "access denied")

    if rx.image_path and os.path.exists(rx.image_path):
        try:
            os.unlink(rx.image_path)
        except OSError:
            pass

    db.delete(rx)
    db.commit()


@router.get("/patient/{phone}", response_model=PatientLogOut)
def patient_log(
    phone: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if user.role == "patient" and user.phone != phone:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "access denied")

    # Check consent before existence: otherwise a doctor without consent could
    # tell "unregistered phone" (404) apart from "registered, no consent" (403).
    if user.role == "doctor":
        require_patient_grant(db, user, phone)

    patient = db.get(User, phone)
    if not patient or patient.role != "patient":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no records found")

    # Audit log: record doctor access
    if user.role == "doctor":
        db.add(AccessLog(
            accessed_by_phone=user.phone,
            accessed_by_name=user.name,
            patient_phone=phone,
            action="view_log",
        ))
        db.commit()

    return PatientLogOut(
        phone=patient.phone,
        name=patient.name,
        prescriptions=[
            PrescriptionLite(
                id=rx.id,
                doctor_name=rx.doctor_name,
                hospital=rx.hospital,
                date=rx.date,
                image_path=f"/prescription/{rx.id}/image",
                medicines=[MedicineOut.model_validate(m, from_attributes=True) for m in rx.medicines],
                review_status=rx.review.status if rx.review else "verified",
            )
            for rx in patient.prescriptions
            if user.role == "patient" or not rx.review or rx.review.status == "verified"
        ],
    )


@router.get("/prescription/{rx_id}/image")
def prescription_image(rx_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    rx = db.get(Prescription, rx_id)
    if not rx:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "image not found")
    if user.role == "patient":
        if rx.patient_phone != user.phone:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "access denied")
    elif user.role == "doctor":
        require_patient_grant(db, user, rx.patient_phone)
        if rx.review and rx.review.status != "verified":
            raise HTTPException(status.HTTP_403_FORBIDDEN, "prescription is awaiting patient verification")
    else:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "access denied")
    if not rx.image_path or not os.path.exists(rx.image_path):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "image not found")
    return FileResponse(rx.image_path, media_type="image/png" if rx.image_path.endswith(".png") else "image/jpeg", headers={"Cache-Control": "private, no-store"})
