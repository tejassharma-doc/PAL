"""Visits API - Appointments with clinical outputs and lab results"""
from typing import Union, Optional, List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from pydantic import BaseModel
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import uuid

# Appointment slot_time is stored in UTC (timestamptz). Patients are in India, so
# the date/time strings in the API are rendered in IST.
IST = ZoneInfo("Asia/Kolkata")


def _to_ist(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    # Treat naive datetimes as UTC, then convert to IST.
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST)

from database import get_db
from models import Patient, Appointment, LabTest, Consultation, Prescription
from models.clinical_output import ClinicalOutput
from auth import get_current_user_unified as get_current_user
from services.user_service import get_patient_by_auth_user
from models.user import User
from models.phone_user import PhoneUser
from dependencies.authz import verify_patient_ownership

router = APIRouter(prefix="/visits", tags=["visits"])


# Response Models
class LabTestSummary(BaseModel):
    id: str
    test_name: str
    result_date: Optional[str]
    abnormal_flag: bool
    interpretation: Optional[str]


class VisitSummary(BaseModel):
    id: str
    doctor_id: Optional[str]
    date: str
    reason: str
    status: str
    soap_note: Optional[str]
    management_plan: Optional[str]
    patient_summary: Optional[str]
    lab_tests: List[LabTestSummary]


@router.get("/patient/{patient_id}")
async def get_patient_visits(
    patient_id: str,
    current_user: Union[PhoneUser, User] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get all visits (appointments) for a patient with clinical outputs and lab tests"""

    # ✅ SECURITY FIX: Verify user owns or has permission for this patient record
    patient = await verify_patient_ownership(patient_id, current_user, db)

    # A booking webhook may attach to a different `patients` row that shares this
    # phone (e.g. a clinic-created record), so match appointments across every
    # patient row with the same phone (last 10 digits), not just this id.
    import re
    from sqlalchemy import func
    patient_ids = {patient_id}
    phone_digits = ""
    for cand in (patient.phone, getattr(current_user, "phone_number", None)):
        d = re.sub(r"\D", "", cand or "")[-10:]
        if len(d) == 10:
            phone_digits = d
            break
    if len(phone_digits) == 10:
        sib = await db.execute(
            select(Patient.id).where(
                func.right(
                    func.regexp_replace(func.coalesce(Patient.phone, ""), r"\D", "", "g"), 10
                ) == phone_digits
            )
        )
        patient_ids |= {str(x) for x in sib.scalars().all()}

    # Get appointments for any of those patient rows
    appointments_result = await db.execute(
        select(Appointment)
        .where(Appointment.patient_id.in_(list(patient_ids)))
        .order_by(desc(Appointment.slot_time))
    )
    appointments = appointments_result.scalars().all()

    from datetime import timezone as _tz
    now = datetime.now(_tz.utc)
    upcoming = []
    past = []

    for appt in appointments:
        # Clinical output (SOAP note / management plan) for this appointment.
        clinical_output = (await db.execute(
            select(ClinicalOutput).where(ClinicalOutput.appointment_id == appt.id)
        )).scalar_one_or_none()

        # Medications: appointment → consultation(s) → prescription(s) → items.
        consult_ids = (await db.execute(
            select(Consultation.id).where(Consultation.appointment_id == appt.id)
        )).scalars().all()
        medications: list = []
        if consult_ids:
            prescriptions = (await db.execute(
                select(Prescription).where(Prescription.consultation_id.in_(consult_ids))
            )).scalars().all()
            for p in prescriptions:
                for item in (p.items or []):
                    if isinstance(item, dict):
                        medications.append(item)

        # Lab tests attached to this appointment.
        lab_tests = (await db.execute(
            select(LabTest)
            .where(LabTest.appointment_id == appt.id)
            .order_by(desc(LabTest.result_date))
        )).scalars().all()
        lab_tests_summary = [
            {
                "id": str(test.id),
                "test_name": test.report_name,
                "result_date": test.result_date.strftime("%Y-%m-%d") if test.result_date else None,
                "abnormal_flag": bool(test.has_abnormal_values),
                "interpretation": test.interpretation,
            }
            for test in lab_tests
        ]

        has_prescription = bool(
            medications or (clinical_output and (clinical_output.management_plan or clinical_output.soap_note))
        )

        # Dietitian visits: find the most recent nutrition prescription for this
        # patient (matched by patient_id OR phone — same as nutrition.py) and
        # show its summary on the visit that is closest in date to when the
        # prescription was issued AND from the same clinic.
        dietitian_summary = None
        from sqlalchemy import text as _t
        _phone10 = phone_digits if len(phone_digits) == 10 else ""
        # Use text-cast on the column side (:pid stays a plain string param) to
        # avoid the ::type SQLAlchemy named-param parsing bug.
        np_row = (await db.execute(_t(
            "SELECT goal_label, goal_summary, consultation_summary, "
            "       dietitian_name, clinic_name, "
            "       coalesce(published_at, received_at) AS issued_at "
            "FROM nutrition_prescriptions "
            "WHERE pal_patient_id::text = :pid "
            "   OR (:phone10 <> '' AND "
            "       right(regexp_replace(coalesce(patient_phone,''), '\\D', '', 'g'), 10) "
            "       = :phone10) "
            "ORDER BY is_current DESC NULLS LAST, "
            "         coalesce(published_at, received_at) DESC "
            "LIMIT 1"
        ), {"pid": patient_id, "phone10": _phone10})).mappings().first()

        if np_row and np_row["issued_at"]:
            # Clinic-name match (case-insensitive, partial word overlap).
            np_clinic  = (np_row["clinic_name"] or "").lower().strip()
            apt_clinic = (appt.clinic_name or "").lower().strip()
            clinic_match = not np_clinic or not apt_clinic or (
                np_clinic in apt_clinic or apt_clinic in np_clinic or
                any(w in apt_clinic for w in np_clinic.split() if len(w) > 3)
            )

            # Also match by dietitian name vs doctor name.
            np_dietitian = (np_row["dietitian_name"] or "").lower().strip()
            apt_doctor   = (appt.doctor_name or "").lower().strip()
            doctor_match = bool(
                np_dietitian and apt_doctor and
                any(w in apt_doctor for w in np_dietitian.split() if len(w) > 2)
            )

            # Find the visit closest to the prescription's issued date.
            if appt.slot_time and (clinic_match or doctor_match):
                from datetime import timezone as _tz2
                issued = np_row["issued_at"]
                if issued.tzinfo is None:
                    issued = issued.replace(tzinfo=_tz2.utc)
                slot = appt.slot_time
                if slot.tzinfo is None:
                    slot = slot.replace(tzinfo=_tz2.utc)
                # Show on the visit that is on or just after (±7 days) the prescription date.
                days_diff = (slot - issued).days
                is_closest_visit = -1 <= days_diff <= 7

                if is_closest_visit:
                    parts = []
                    if np_row["goal_label"]:
                        parts.append(f"Goal: {np_row['goal_label']}")
                    if np_row["goal_summary"]:
                        parts.append(np_row["goal_summary"])
                    if np_row["consultation_summary"]:
                        parts.append(np_row["consultation_summary"])
                    dietitian_summary = "\n\n".join(parts) if parts else None

        visit = {
            "id": str(appt.id),
            "doctor_id": str(appt.doctor_id) if appt.doctor_id else None,
            "doctor_name": appt.doctor_name,
            "clinic_name": appt.clinic_name,
            "date": _to_ist(appt.slot_time).strftime("%d %b %Y") if appt.slot_time else None,
            "time": _to_ist(appt.slot_time).strftime("%H:%M") if appt.slot_time else None,
            "reason": appt.reason_for_visit or "General Consultation",
            "status": appt.status,
            "previsit_url": appt.previsit_url,
            "previsit_status": appt.previsit_status,
            "has_prescription": has_prescription,
            # soap_note is the doctor's internal clinical note — intentionally NOT
            # exposed to the patient-facing app (only patient_summary/management_plan are).
            "management_plan": clinical_output.management_plan if clinical_output else None,
            "patient_summary": clinical_output.patient_summary if clinical_output else None,
            "dietitian_summary": dietitian_summary,   # nutrition plan summary for dietitian visits
            "medications": medications,
            "lab_tests": lab_tests_summary,
        }

        # A visit is "past" once it's done — not only when its slot time passes.
        # Done = a terminal status, OR the doctor has recorded a clinical output
        # (SOAP / management plan), which only happens after the consultation.
        done_statuses = {"completed", "complete", "done", "cancelled", "canceled", "no_show", "missed", "closed"}
        is_done = (appt.status or "").strip().lower() in done_statuses or clinical_output is not None
        is_future = appt.slot_time is not None and appt.slot_time >= now
        if is_future and not is_done:
            upcoming.append(visit)
        else:
            past.append(visit)

    return {"upcoming": upcoming, "past": past}


@router.post("/{appointment_id}/previsit-complete")
async def mark_previsit_complete(
    appointment_id: str,
    current_user: Union[PhoneUser, User] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Mark the pre-visit interview as completed for an appointment."""
    try:
        appt = await db.get(Appointment, uuid.UUID(appointment_id))
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid appointment id")
    if not appt:
        raise HTTPException(status_code=404, detail="Appointment not found")
    # Ensure the caller owns this appointment's patient.
    await verify_patient_ownership(str(appt.patient_id), current_user, db)
    appt.previsit_status = "completed"
    await db.commit()
    return {"status": "completed"}
