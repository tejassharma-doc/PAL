"""
Translations API — regional-language content endpoints.

Primary DB (pal)              → English source records
Regional DB (pal_regional_db) → translations (6 domain tables) + job tracking

Endpoints:
  GET  /translations/medications
  GET  /translations/nutrition
  GET  /translations/prescriptions
  GET  /translations/consultations
  GET  /translations/lab-results
  POST /translations/translate          one-off snippet
  POST /translations/prefetch           background batch job
  GET  /translations/jobs               job status list
  GET  /translations/jobs/{job_id}      single job status

All clinical GET endpoints accept ?patient_id=&lang= and return the same
response structure as the original endpoints — the frontend needs no structural
changes, only the endpoint path.

When lang='en' or the regional DB is unavailable, original English is returned.
"""
from __future__ import annotations

import logging
from typing import Union, Optional

from fastapi import APIRouter, Depends, Query, HTTPException, BackgroundTasks
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from auth import get_current_user_unified as get_current_user
from database import get_db
from database_regional import get_regional_db_or_none
from dependencies.authz import verify_patient_ownership
from models.phone_user import PhoneUser
from models.user import User
from services.translation.service import TranslationService, translate_text, _is_english
from services.translation.repository import TranslationRepository, domain_table

router = APIRouter(prefix="/translations", tags=["translations"])
log = logging.getLogger("pal.translations")

# ── Translatable fields per source table ──────────────────────────────────────
_MEDICATION_FIELDS   = ["medicine_name", "instructions", "notes",
                         "frequency_label", "food_timing_label", "dosage"]
_NUTRITION_FIELDS    = ["recipe_name", "instructions", "ingredients"]
_PRESCRIPTION_FIELDS = ["diagnosis", "notes", "follow_up_instructions",
                         "chief_complaint", "examination_findings"]
_CONSULTATION_FIELDS = ["chief_complaint", "diagnosis", "treatment_plan",
                         "examination_findings", "patient_summary"]
_LAB_FIELDS          = ["report_name", "report_type", "remarks", "display_name"]


def _target_lang(lang: Optional[str], user) -> str:
    if lang and not _is_english(lang):
        return lang
    pl = getattr(user, "preferred_language", None) or "en"
    return pl if not _is_english(pl) else "en"


# ── Medications ───────────────────────────────────────────────────────────────

@router.get("/medications")
async def translated_medications(
    patient_id: str,
    lang: Optional[str] = Query(None, description="e.g. hi-IN, ta-IN, ml-IN"),
    current_user: Union[PhoneUser, User] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    rdb: Optional[AsyncSession] = Depends(get_regional_db_or_none),
):
    """English from pal → translations stored/read in pal_regional_db."""
    await verify_patient_ownership(patient_id, current_user, db)
    target = _target_lang(lang, current_user)

    rows = (await db.execute(text(
        "SELECT id, medicine_name, dosage, notes, active, start_date, end_date "
        "FROM medication_schedules WHERE patient_id = :pid ORDER BY created_at DESC"
    ), {"pid": patient_id})).mappings().all()

    items = [dict(r) for r in rows]
    if items and not _is_english(target) and rdb is not None:
        svc = TranslationService(rdb, target)
        items = await svc.translate_list(
            items, "medication_schedules", "id", ["medicine_name", "dosage", "notes"])

    return {"medications": items, "language": target or "en",
            "translated": not _is_english(target) and rdb is not None}


# ── Nutrition ─────────────────────────────────────────────────────────────────

@router.get("/nutrition")
async def translated_nutrition(
    patient_id: str,
    lang: Optional[str] = Query(None),
    current_user: Union[PhoneUser, User] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    rdb: Optional[AsyncSession] = Depends(get_regional_db_or_none),
):
    await verify_patient_ownership(patient_id, current_user, db)
    target = _target_lang(lang, current_user)

    presc = (await db.execute(text(
        "SELECT id FROM nutrition_prescriptions "
        "WHERE pal_patient_id::text = :pid "
        "ORDER BY is_current DESC NULLS LAST, coalesce(published_at, received_at) DESC LIMIT 1"
    ), {"pid": patient_id})).mappings().first()

    if not presc:
        return {"has_plan": False, "language": target or "en"}

    pid = presc["id"]
    rows = (await db.execute(text(
        "SELECT id, day_number, day_label, feed_time, recipe_name, "
        "servings, energy_kcal, protein_g, carb_g, fat_g, instructions "
        "FROM nutrition_menu_items WHERE prescription_id = :pid ORDER BY day_number, id"
    ), {"pid": pid})).mappings().all()

    items = [dict(r) for r in rows]
    if items and not _is_english(target) and rdb is not None:
        svc = TranslationService(rdb, target)
        items = await svc.translate_list(
            items, "nutrition_menu_items", "id", _NUTRITION_FIELDS)

    return {"has_plan": True, "prescription_id": pid, "items": items,
            "language": target or "en", "translated": not _is_english(target) and rdb is not None}


# ── Prescriptions ─────────────────────────────────────────────────────────────

@router.get("/prescriptions")
async def translated_prescriptions(
    patient_id: str,
    lang: Optional[str] = Query(None),
    current_user: Union[PhoneUser, User] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    rdb: Optional[AsyncSession] = Depends(get_regional_db_or_none),
):
    await verify_patient_ownership(patient_id, current_user, db)
    target = _target_lang(lang, current_user)

    # prescriptions table has no free-text clinical notes (items is JSON medicine list)
    rows = (await db.execute(text(
        "SELECT id, pdf_url, shared_at, created_at "
        "FROM prescriptions WHERE patient_id = :pid ORDER BY created_at DESC LIMIT 10"
    ), {"pid": patient_id})).mappings().all()

    items = [dict(r) for r in rows]
    # Nothing to translate in prescriptions (no human-readable text fields)
    return {"prescriptions": items, "language": target or "en", "translated": False}


# ── Consultations ─────────────────────────────────────────────────────────────

@router.get("/consultations")
async def translated_consultations(
    patient_id: str,
    lang: Optional[str] = Query(None),
    current_user: Union[PhoneUser, User] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    rdb: Optional[AsyncSession] = Depends(get_regional_db_or_none),
):
    await verify_patient_ownership(patient_id, current_user, db)
    target = _target_lang(lang, current_user)

    # Real consultations columns: note_text, voice_transcript (joined via appointment)
    rows = (await db.execute(text(
        "SELECT c.id, c.note_text, c.voice_transcript, c.status, c.created_at "
        "FROM consultations c "
        "JOIN appointments a ON a.id = c.appointment_id "
        "WHERE a.patient_id = :pid ORDER BY c.created_at DESC LIMIT 10"
    ), {"pid": patient_id})).mappings().all()

    items = [dict(r) for r in rows]
    if items and not _is_english(target) and rdb is not None:
        svc = TranslationService(rdb, target)
        items = await svc.translate_list(
            items, "consultations", "id", ["note_text", "voice_transcript"])

    return {"consultations": items, "language": target or "en",
            "translated": not _is_english(target) and rdb is not None}


# ── Lab results ───────────────────────────────────────────────────────────────

@router.get("/lab-results")
async def translated_lab_results(
    patient_id: str,
    lang: Optional[str] = Query(None),
    current_user: Union[PhoneUser, User] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    rdb: Optional[AsyncSession] = Depends(get_regional_db_or_none),
):
    await verify_patient_ownership(patient_id, current_user, db)
    target = _target_lang(lang, current_user)

    rows = (await db.execute(text(
        "SELECT id, report_name, report_type, remarks, display_name, "
        "analyte, result, numeric_value, unit, flag, collected_at "
        "FROM lab_tests WHERE patient_id = :pid ORDER BY collected_at DESC LIMIT 20"
    ), {"pid": patient_id})).mappings().all()

    items = [dict(r) for r in rows]
    if items and not _is_english(target) and rdb is not None:
        svc = TranslationService(rdb, target)
        items = await svc.translate_list(
            items, "lab_tests", "id", _LAB_FIELDS)

    return {"lab_results": items, "language": target or "en",
            "translated": not _is_english(target) and rdb is not None}


# ── One-off snippet ───────────────────────────────────────────────────────────

class TranslateRequest(BaseModel):
    text: str
    target_language: str
    source_language: str = "en-IN"


@router.post("/translate")
async def translate_snippet(
    req: TranslateRequest,
    current_user: Union[PhoneUser, User] = Depends(get_current_user),
):
    """Translate a text snippet on demand (no cache). Max 2 000 chars."""
    if not req.text.strip():
        return {"translated": req.text, "language": req.target_language}
    if _is_english(req.target_language):
        return {"translated": req.text, "language": "en"}
    if len(req.text) > 2000:
        raise HTTPException(400, "Text too long (max 2 000 chars).")
    result = await translate_text(
        req.text, req.target_language, source_language=req.source_language)
    return {"translated": result, "language": req.target_language}


# ── Prefetch / background jobs ────────────────────────────────────────────────

class PrefetchRequest(BaseModel):
    patient_id: str
    lang: str
    tables: list[str] = ["medications", "nutrition", "prescriptions",
                          "consultations", "lab-results"]


@router.post("/prefetch")
async def prefetch_translations(
    req: PrefetchRequest,
    background_tasks: BackgroundTasks,
    current_user: Union[PhoneUser, User] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    rdb: Optional[AsyncSession] = Depends(get_regional_db_or_none),
):
    """
    Queue background translation of all clinical data for a patient+language.
    Returns immediately; each table is translated asynchronously.
    Progress is tracked in translation_jobs.
    """
    if _is_english(req.lang):
        return {"queued": False, "reason": "English needs no translation"}
    if rdb is None:
        return {"queued": False, "reason": "Regional DB not configured"}

    await verify_patient_ownership(req.patient_id, current_user, db)

    async def _run_prefetch(patient_id: str, lang: str, tables: list[str]) -> None:
        from database import AsyncSessionLocal
        from database_regional import _RegionalSessionLocal

        # SQL queries use only columns that actually exist in the PAL schema.
        # Inspected from models/medication.py, models/consultation.py, etc.
        _TABLE_CONFIG = {
            "medications": (
                "medication_schedules", "id",
                ["medicine_name", "dosage", "notes"],  # real translatable columns
                "SELECT id, medicine_name, dosage, notes "
                "FROM medication_schedules WHERE patient_id = :pid",
            ),
            "nutrition": (
                "nutrition_menu_items", "id",
                ["recipe_name", "instructions"],
                # ni.id avoids ambiguous column error when joining with np
                "SELECT ni.id, ni.recipe_name, ni.instructions "
                "FROM nutrition_menu_items ni "
                "JOIN nutrition_prescriptions np ON np.id = ni.prescription_id "
                "WHERE np.pal_patient_id::text = :pid",
            ),
            "prescriptions": (
                # prescriptions has no free-text — items is a JSON medicine list.
                # Nothing to translate; skip.
                "prescriptions", "id", [],
                "SELECT id FROM prescriptions WHERE patient_id = :pid LIMIT 0",
            ),
            "consultations": (
                # Real columns: note_text, voice_transcript (joined via appointments)
                "consultations", "id",
                ["note_text", "voice_transcript"],
                "SELECT c.id, c.note_text, c.voice_transcript "
                "FROM consultations c "
                "JOIN appointments a ON a.id = c.appointment_id "
                "WHERE a.patient_id = :pid ORDER BY c.created_at DESC LIMIT 20",
            ),
            "lab-results": (
                "lab_tests", "id",
                ["report_name", "report_type", "remarks", "display_name"],
                "SELECT id, report_name, report_type, remarks, display_name "
                "FROM lab_tests WHERE patient_id = :pid",
            ),
        }

        async with AsyncSessionLocal() as bg_db:
            if _RegionalSessionLocal is None:
                return
            async with _RegionalSessionLocal() as bg_rdb:
                svc = TranslationService(bg_rdb, lang)
                repo = TranslationRepository(bg_rdb)

                for table in tables:
                    cfg = _TABLE_CONFIG.get(table)
                    if not cfg:
                        continue
                    source_tbl, id_field, fields, sql = cfg

                    try:
                        # 1. Fetch English records from primary DB.
                        rows = (await bg_db.execute(
                            text(sql), {"pid": patient_id}
                        )).mappings().all()
                        await bg_db.commit()   # close the read transaction cleanly
                        items = [dict(r) for r in rows]

                        if not items:
                            log.info("prefetch %s/%s/%s: no records", patient_id, lang, table)
                            continue

                        # 2. Create job in regional DB.
                        dtbl = domain_table(source_tbl)
                        try:
                            job_id = await repo.create_job(patient_id, lang, dtbl, len(items))
                            await bg_rdb.commit()
                        except Exception as je:
                            log.warning("prefetch job create failed: %s — continuing without job tracking", je)
                            await bg_rdb.rollback()
                            job_id = 0

                        # 3. Translate batch.
                        try:
                            await repo.update_job(job_id, 0, 0, "running")
                            await bg_rdb.commit()
                        except Exception:
                            await bg_rdb.rollback()

                        done, failed = await svc.batch_prefetch(
                            items, source_tbl, id_field, fields, job_id=job_id)

                        try:
                            status = "failed" if failed == len(items) else "done"
                            await repo.update_job(job_id, done, failed, status)
                            await bg_rdb.commit()
                        except Exception:
                            await bg_rdb.rollback()

                        log.info("prefetch %s/%s/%s done=%d failed=%d",
                                 patient_id, lang, table, done, failed)

                    except Exception as exc:
                        log.error("prefetch table=%s lang=%s error: %s", table, lang, exc)
                        # Rollback both sessions so the next table starts clean.
                        try:
                            await bg_db.rollback()
                        except Exception:
                            pass
                        try:
                            await bg_rdb.rollback()
                        except Exception:
                            pass

    background_tasks.add_task(_run_prefetch, req.patient_id, req.lang, req.tables)
    return {
        "queued": True,
        "patient_id": req.patient_id,
        "lang": req.lang,
        "tables": req.tables,
        "message": "Background translation started. Use GET /translations/jobs to check progress.",
    }


# ── Job status ────────────────────────────────────────────────────────────────

@router.get("/jobs")
async def list_translation_jobs(
    patient_id: Optional[str] = Query(None),
    lang: Optional[str] = Query(None),
    current_user: Union[PhoneUser, User] = Depends(get_current_user),
    rdb: Optional[AsyncSession] = Depends(get_regional_db_or_none),
):
    """List translation jobs for a patient (or all jobs for admin)."""
    if rdb is None:
        return {"jobs": [], "error": "Regional DB not configured"}

    conditions = []
    params: dict = {}
    if patient_id:
        conditions.append("patient_id = :pid::uuid")
        params["pid"] = patient_id
    if lang:
        conditions.append("target_language = :lang")
        params["lang"] = lang

    where = "WHERE " + " AND ".join(conditions) if conditions else ""
    rows = (await rdb.execute(text(
        f"SELECT id, patient_id, target_language, domain_table, status, "  # noqa: S608
        f"total_records, done_records, failed_records, error_message, "
        f"started_at, finished_at, created_at "
        f"FROM translation_jobs {where} ORDER BY created_at DESC LIMIT 50"
    ), params)).mappings().all()

    return {"jobs": [dict(r) for r in rows]}


@router.get("/jobs/{job_id}")
async def get_translation_job(
    job_id: int,
    current_user: Union[PhoneUser, User] = Depends(get_current_user),
    rdb: Optional[AsyncSession] = Depends(get_regional_db_or_none),
):
    """Get the status of a single translation job."""
    if rdb is None:
        raise HTTPException(503, "Regional DB not configured")

    row = (await rdb.execute(text(
        "SELECT * FROM translation_jobs WHERE id = :jid"
    ), {"jid": job_id})).mappings().first()

    if not row:
        raise HTTPException(404, f"Job {job_id} not found")
    return dict(row)
