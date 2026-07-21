import unittest
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.access_control import require_patient_grant
from app.database import Base
from app.models import DoctorAccessGrant, User
from app.schemas import RegisterIn
from app.config import Settings


class SecurityRegressionTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.db = sessionmaker(bind=self.engine)()
        self.patient = User(phone="+919999999991", name="Patient", role="patient", password_hash="x")
        self.doctor = User(phone="+919999999992", name="Doctor", role="doctor", password_hash="x")
        self.db.add_all([self.patient, self.doctor])
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_doctor_access_requires_patient_grant(self):
        with self.assertRaises(HTTPException) as error:
            require_patient_grant(self.db, self.doctor, self.patient.phone)
        self.assertEqual(error.exception.status_code, 403)

    def test_expired_grant_is_rejected(self):
        self.db.add(DoctorAccessGrant(
            patient_phone=self.patient.phone,
            doctor_phone=self.doctor.phone,
            expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        ))
        self.db.commit()
        with self.assertRaises(HTTPException):
            require_patient_grant(self.db, self.doctor, self.patient.phone)

    def test_active_grant_is_accepted(self):
        self.db.add(DoctorAccessGrant(
            patient_phone=self.patient.phone,
            doctor_phone=self.doctor.phone,
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        ))
        self.db.commit()
        require_patient_grant(self.db, self.doctor, self.patient.phone)

    def test_weak_password_is_rejected(self):
        with self.assertRaises(ValidationError):
            RegisterIn(phone="+919999999993", name="Weak", password="passwordonly", role="patient")

    def test_phone_is_normalized(self):
        body = RegisterIn(phone="+91 99999-99993", name="Valid", password="securepass1", role="patient")
        self.assertEqual(body.phone, "+919999999993")

    def test_production_rejects_default_secret(self):
        settings = Settings()
        settings.environment = "production"
        settings.jwt_secret = "dev-secret-change-me"
        with self.assertRaises(RuntimeError):
            settings.validate_for_startup()


if __name__ == "__main__":
    unittest.main()
