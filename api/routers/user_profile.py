"""User profile and credits endpoints"""
from typing import Union
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from database import get_db
from models import User, UserLLMCredits
from models.phone_user import PhoneUser
from auth_unified import get_current_user_unified

router = APIRouter(prefix="/user", tags=["user"])


@router.get("/profile")
async def get_user_profile(
    user: Union[PhoneUser, User] = Depends(get_current_user_unified),
    db: AsyncSession = Depends(get_db)
):
    """Get complete user profile with credits"""

    # Get patient record by phone or email
    from models import Patient

    # Build query based on user type
    if isinstance(user, PhoneUser):
        # Phone user: search by phone number
        patient_result = await db.execute(
            select(Patient).where(
                Patient.phone == user.phone_number,
                Patient.is_active == True
            ).limit(1)
        )
    else:
        # Email user: search by email or username
        patient_result = await db.execute(
            select(Patient).where(
                ((Patient.email == user.email) | (Patient.email == user.username)),
                Patient.is_active == True
            ).limit(1)
        )
    patient = patient_result.scalar_one_or_none()

    # Get user's LLM credits
    credits_result = await db.execute(
        select(UserLLMCredits).where(UserLLMCredits.user_id == user.id)
    )
    credits = credits_result.scalar_one_or_none()

    # If no credits record exists, create one with default values
    if not credits:
        credits = UserLLMCredits(
            user_id=user.id,
            balance=20,  # Default starting balance
            total_purchased=0,
            total_used=0
        )
        db.add(credits)
        await db.commit()
        await db.refresh(credits)

    # Build user info based on type
    if isinstance(user, PhoneUser):
        user_info = {
            "id": str(user.id),
            "phone_number": user.phone_number,
            "is_active": user.is_active,
            "is_verified": user.is_verified,
            "auth_type": "phone",
            "created_at": user.created_at.isoformat() if user.created_at else None,
        }
    else:
        user_info = {
            "id": str(user.id),
            "username": user.username,
            "email": user.email,
            "is_active": user.is_active,
            "auth_type": "email",
            "created_at": user.created_at.isoformat() if user.created_at else None,
        }

    return {
        "user": user_info,
        "patient": {
            "id": str(patient.id),
            "mrn": patient.mrn,
            "abha_id": patient.abha_id,
            "abha_address": patient.abha_address,
            "full_name": patient.full_name,
            "date_of_birth": str(patient.date_of_birth) if patient.date_of_birth else None,
            "gender": patient.gender,
            "phone": patient.phone,
            "email": patient.email,
            "blood_group": patient.blood_group,
            "address": patient.address,
            "allergies": patient.allergies,
            "chronic_conditions": patient.chronic_conditions,
            "current_medications": patient.current_medications,
            "emergency_contact": patient.emergency_contact,
            "photo_url": patient.photo_url,
        } if patient else None,
        "credits": {
            "balance": credits.balance,
            "total_purchased": credits.total_purchased,
            "total_used": credits.total_used,
            "last_refill_date": str(credits.last_refill_date) if credits.last_refill_date else None,
        }
    }


@router.get("/credits")
async def get_user_credits(
    user: Union[PhoneUser, User] = Depends(get_current_user_unified),
    db: AsyncSession = Depends(get_db)
):
    """Get user's LLM credits"""

    credits_result = await db.execute(
        select(UserLLMCredits).where(UserLLMCredits.user_id == user.id)
    )
    credits = credits_result.scalar_one_or_none()

    # If no credits record exists, create one with default values
    if not credits:
        credits = UserLLMCredits(
            user_id=user.id,
            balance=20,
            total_purchased=0,
            total_used=0
        )
        db.add(credits)
        await db.commit()
        await db.refresh(credits)

    return {
        "balance": credits.balance,
        "total_purchased": credits.total_purchased,
        "total_used": credits.total_used,
        "last_refill_date": str(credits.last_refill_date) if credits.last_refill_date else None,
    }


@router.get("/data-export")
async def export_user_data(
    format: str = "json",   # "json" or "xml"
    user: Union[PhoneUser, User] = Depends(get_current_user_unified),
    db: AsyncSession = Depends(get_db),
):
    """
    Download all PAL data for the authenticated user (GDPR / App Store requirement).
    Returns a JSON or XML file containing the patient's complete health record.
    """
    import json as _json
    import datetime as _dt
    from fastapi.responses import Response
    from sqlalchemy import text as _t
    from models import Patient

    # ── Gather patient ────────────────────────────────────────────────────────
    if isinstance(user, PhoneUser):
        p_res = await db.execute(select(Patient).where(Patient.phone == user.phone_number))
    else:
        p_res = await db.execute(select(Patient).where(Patient.email == user.email))
    patient = p_res.scalar_one_or_none()
    patient_id = str(patient.id) if patient else None

    def _iso(v):
        if v is None: return None
        return v.isoformat() if hasattr(v, 'isoformat') else str(v)

    def _rows(rows):
        return [dict(r) for r in rows] if rows else []

    # ── Build export dict ─────────────────────────────────────────────────────
    export: dict = {
        "exported_at": _dt.datetime.now(_dt.timezone.utc).isoformat(),
        "exported_by": "PAL — palcare.life",
        "format_version": "1.0",
        "patient": None,
        "medications": [],
        "nutrition_plan": None,
        "visits": [],
        "lab_tests": [],
        "health_records": [],
        "conversations": [],
    }

    if patient:
        ec = patient.emergency_contact or {}
        export["patient"] = {
            "full_name": patient.full_name,
            "phone": patient.phone,
            "email": patient.email,
            "date_of_birth": _iso(patient.date_of_birth),
            "gender": patient.gender,
            "blood_group": patient.blood_group,
            "address": patient.address,
            "allergies": patient.allergies,
            "chronic_conditions": patient.chronic_conditions,
            "current_medications": patient.current_medications,
            "mrn": patient.mrn,
            "abha_id": patient.abha_id,
            "abha_address": patient.abha_address,
            "emergency_contact": ec,
        }

    if patient_id:
        # Medications
        rows = (await db.execute(_t(
            "SELECT medicine_name, dosage, times, days_of_week, start_date, end_date, notes, active "
            "FROM medication_schedules WHERE patient_id = :pid ORDER BY created_at DESC"
        ), {"pid": patient_id})).mappings().all()
        export["medications"] = [dict(r) for r in rows]

        # Nutrition prescription
        np = (await db.execute(_t(
            "SELECT goal_label, goal_summary, diet_pattern, cuisine, "
            "energy_kcal_min, energy_kcal_max, protein_g, carb_g, fat_g, "
            "bmi, height_cm, weight_kg, dietitian_name, clinic_name, consultation_summary, "
            "coalesce(published_at, received_at) AS issued_at "
            "FROM nutrition_prescriptions WHERE pal_patient_id::text = :pid "
            "ORDER BY is_current DESC NULLS LAST, coalesce(published_at, received_at) DESC LIMIT 1"
        ), {"pid": patient_id})).mappings().first()
        if np:
            menu = (await db.execute(_t(
                "SELECT day_number, day_label, feed_time, recipe_name, servings, "
                "energy_kcal, protein_g, carb_g, fat_g, instructions "
                "FROM nutrition_menu_items ni "
                "JOIN nutrition_prescriptions np ON np.id = ni.prescription_id "
                "WHERE np.pal_patient_id::text = :pid ORDER BY day_number, ni.id"
            ), {"pid": patient_id})).mappings().all()
            export["nutrition_plan"] = {**dict(np), "menu": [dict(r) for r in menu]}

        # Visits / Appointments
        rows = (await db.execute(_t(
            "SELECT a.doctor_name, a.clinic_name, a.reason_for_visit, a.status, a.slot_time, "
            "       co.patient_summary, co.management_plan "
            "FROM appointments a "
            "LEFT JOIN clinical_outputs co ON co.appointment_id = a.id "
            "WHERE a.patient_id = :pid ORDER BY a.slot_time DESC"
        ), {"pid": patient_id})).mappings().all()
        export["visits"] = [dict(r) for r in rows]

        # Lab tests
        rows = (await db.execute(_t(
            "SELECT report_name, report_type, result_date, interpretation, "
            "has_abnormal_values, status "
            "FROM lab_tests WHERE patient_id = :pid ORDER BY result_date DESC"
        ), {"pid": patient_id})).mappings().all()
        export["lab_tests"] = [dict(r) for r in rows]

        # Health records / facts
        rows = (await db.execute(_t(
            "SELECT type, key, value, unit, recorded_at "
            "FROM health_facts WHERE patient_id = :pid ORDER BY recorded_at DESC LIMIT 100"
        ), {"pid": patient_id})).mappings().all()
        export["health_records"] = [dict(r) for r in rows]

        # Conversation summaries (no raw messages — privacy)
        rows = (await db.execute(_t(
            "SELECT title, scope_tag, created_at "
            "FROM conversations WHERE member_id = :pid ORDER BY created_at DESC LIMIT 50"
        ), {"pid": patient_id})).mappings().all()
        export["conversations"] = [dict(r) for r in rows]

    # ── Serialise ─────────────────────────────────────────────────────────────
    def _clean(obj):
        """Make all values JSON-serialisable."""
        if isinstance(obj, dict):
            return {k: _clean(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [_clean(v) for v in obj]
        if hasattr(obj, 'isoformat'):
            return obj.isoformat()
        return obj

    export = _clean(export)

    if format.lower() == "xml":
        import xml.etree.ElementTree as ET

        def _to_xml(parent: ET.Element, data, tag: str = "item"):
            if isinstance(data, dict):
                for k, v in data.items():
                    child = ET.SubElement(parent, str(k).replace(" ", "_"))
                    _to_xml(child, v, tag)
            elif isinstance(data, list):
                for item in data:
                    child = ET.SubElement(parent, tag)
                    _to_xml(child, item, tag)
            elif data is None:
                parent.text = ""
            else:
                parent.text = str(data)

        root = ET.Element("PALDataExport")
        _to_xml(root, export)
        xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
        return Response(
            content=xml_bytes,
            media_type="application/xml",
            headers={"Content-Disposition": "attachment; filename=pal-data.xml"},
        )

    # Default: JSON
    json_str = _json.dumps(export, indent=2, ensure_ascii=False, default=str)
    return Response(
        content=json_str.encode("utf-8"),
        media_type="application/json",
        headers={"Content-Disposition": "attachment; filename=pal-data.json"},
    )
