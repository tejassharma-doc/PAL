"""Nutrition API — serves the iNutriMon nutrition prescription for a patient.

  GET /nutrition/patient/{patient_id}  -> current nutrition plan (menu, targets, guidance)

The data is projected from the iNutriMon `nutrition_prescription.published` webhook
into the relational `nutrition_*` tables (see mcp-server/create_nutrition_tables.py and
nutrition_store.py). Those tables are NOT SQLAlchemy models, so this router reads them
with raw SQL on the shared async session.

Matching: the webhook best-effort resolves `pal_patient_id` by phone, but it can be
null if the plan arrived before the PAL patient existed. So we match on pal_patient_id
OR the patient phone's last 10 digits (same approach as visits.py).
"""
from __future__ import annotations

import json
import logging
import re
from datetime import date, timedelta
from typing import Union, Optional, Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from auth import get_current_user_unified as get_current_user
from database import get_db
from database_regional import get_regional_db_or_none
from dependencies.authz import verify_patient_ownership
from models.phone_user import PhoneUser
from models.user import User

router = APIRouter(prefix="/nutrition", tags=["nutrition"])
logger = logging.getLogger("pal.nutrition")
logger = logging.getLogger(__name__)

# ── Meal-type → iNutriMon feed-time code ───────────────────────────────────
# DocEHR uses uppercase underscore codes (EARLY_MORNING, MID_MO, BREAKFAST …).
# iNutriMon uses short codes (EM, MM, BF …). Map both so the frontend icons work.
_CODE_MAP: dict[str, str] = {
    # DocEHR underscore codes
    "EARLY_MORNING": "EM", "EARLY_MO": "EM",
    "BREAKFAST": "BF",
    "MID_MORNING": "MM", "MID_MO": "MM", "MID_MORNI": "MM",
    "LUNCH": "L",
    "AFTERNOON_SNACK": "T", "AFTERNOON": "T", "TEA_TIME": "T",
    "TEA": "T",
    "EVENING_SNACK": "EV", "EVENING_MEAL": "EV",
    "DINNER": "D", "SUPPER": "D",
    # iNutriMon native codes (pass-through)
    "EM": "EM", "BF": "BF", "MM": "MM",
    "L": "L", "LU": "L",
    "T": "T", "TE": "T",
    "ME": "EV", "EV": "EV",
    "D": "D",
}
# Human-readable fallback strings (lowercase startswith match)
_NAME_MAP: list[tuple[str, str]] = [
    ("early morning", "EM"),
    ("breakfast", "BF"),
    ("mid morning", "MM"), ("mid-morning", "MM"), ("morning snack", "MM"),
    ("lunch", "L"),
    ("tea time", "T"), ("tea", "T"), ("afternoon snack", "T"),
    ("evening snack", "EV"), ("evening meal", "EV"),
    ("dinner", "D"), ("supper", "D"),
]
_WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _meal_code(raw: Optional[str]) -> str:
    s = (raw or "").strip()
    # Try exact uppercase match first (DocEHR codes)
    upper = s.upper()
    if upper in _CODE_MAP:
        return _CODE_MAP[upper]
    # Try human-readable lowercase prefix match
    lower = s.lower()
    for prefix, code in _NAME_MAP:
        if lower == prefix or lower.startswith(prefix):
            return code
    # Fall back to the raw value (up to 10 chars) so the frontend at least shows it
    return upper[:10] or "MEAL"


def _get_macro(obj: dict, *keys: str) -> Optional[float]:
    """Try multiple field names at the top level AND inside a 'nutrients' sub-dict.
    DocEHR/iNutriMon nest macros as item['nutrients']['energyKcal'] etc."""
    nested = obj.get("nutrients") or {}
    for k in keys:
        v = _num(obj.get(k))
        if v is not None:
            return v
        v = _num(nested.get(k))
        if v is not None:
            return v
    return None


def _parse_docehr_days(result: Any) -> list[dict]:
    """Parse DocEHR's generate_diet_plan response into a list of day dicts.
    Handles both iNutriMon-style camelCase and plain snake_case field names.
    Returns: [{day_number, day_label, meals: [{feed_time, name, servings,
    energy_kcal, protein_g, carb_g, fat_g, instructions, ingredients}]}]"""
    days_raw: Any = None
    if isinstance(result, dict):
        days_raw = (
            result.get("days")
            or result.get("meal_plan")
            or (result.get("plan") or {}).get("days")
            or result.get("diet_plan")
        )
    elif isinstance(result, list):
        days_raw = result

    if not days_raw:
        logger.warning("generate_diet_plan: no recognisable days in DocEHR response: %s", result)
        return []

    today = date.today()
    out: list[dict] = []
    for i, d in enumerate(days_raw):
        if not isinstance(d, dict):
            continue
        day_num = d.get("day") or d.get("day_number") or (i + 1)
        # Weekday labels so today-tab auto-detection works in the frontend.
        day_label = d.get("day_label") or d.get("label") or _WEEKDAYS[(today + timedelta(days=i)).weekday()]

        meals_raw = d.get("meals") or d.get("meal_plan") or []
        meals: list[dict] = []
        for m in meals_raw:
            feed_time = _meal_code(
                m.get("feed_time") or m.get("meal_type") or m.get("type") or m.get("name")
            )
            items_raw = m.get("items") or m.get("recipes") or m.get("foods")
            if not items_raw:
                items_raw = [m]  # the meal object is the single item

            # Meal-level macros (fallback when items don't carry their own numbers).
            # DocEHR may use camelCase (energyKcal, proteinG, carbG, fatG) or
            # snake_case (energy_kcal, protein_g, carb_g, fat_g) or plain names.
            meal_kcal  = _get_macro(m, "energyKcal", "energy_kcal", "calories", "kcal", "energy", "total_calories")
            meal_prot  = _get_macro(m, "proteinG",   "protein_g",   "protein")
            meal_carb  = _get_macro(m, "carbG",      "carb_g",      "carbohydrateG", "carbohydrate_g", "carbs", "carbohydrates", "total_carbs")
            meal_fat   = _get_macro(m, "fatG",       "fat_g",       "fat", "total_fat")
            meal_instr = m.get("instructions") or m.get("recipe") or m.get("preparation") or m.get("method")
            meal_ing   = m.get("ingredientsPerServing") or m.get("ingredients_per_serving") or m.get("ingredients")

            n_items = len(items_raw)
            for item in items_raw:
                # Item-level macros — same camelCase + snake_case variants.
                i_kcal  = _get_macro(item, "energyKcal", "energy_kcal", "calories", "kcal", "energy", "total_calories")
                i_prot  = _get_macro(item, "proteinG",   "protein_g",   "protein")
                i_carb  = _get_macro(item, "carbG",      "carb_g",      "carbohydrateG", "carbohydrate_g", "carbs", "carbohydrates", "total_carbs")
                i_fat   = _get_macro(item, "fatG",       "fat_g",       "fat", "total_fat")
                i_instr = item.get("instructions") or item.get("recipe") or item.get("preparation") or item.get("method")
                # ingredientsPerServing is the iNutriMon/DocEHR field for the
                # semicolon-separated ingredient list shown as bullets.
                i_ing   = (item.get("ingredientsPerServing") or item.get("ingredients_per_serving")
                           or item.get("ingredients") or meal_ing)

                meals.append({
                    "feed_time":   feed_time,
                    "name": (item.get("recipeName") or item.get("name") or item.get("recipe_name")
                             or item.get("dish") or item.get("food") or "Dish"),
                    "servings":    _get_macro(item, "servings", "serving") or _get_macro(m, "servings") or 1,
                    # Prefer item-level; fall back to meal-level divided across items.
                    "energy_kcal": i_kcal if i_kcal is not None else (round(meal_kcal / n_items, 1) if meal_kcal is not None else None),
                    "protein_g":   i_prot if i_prot is not None else (round(meal_prot / n_items, 2) if meal_prot is not None else None),
                    "carb_g":      i_carb if i_carb is not None else (round(meal_carb / n_items, 2) if meal_carb is not None else None),
                    "fat_g":       i_fat  if i_fat  is not None else (round(meal_fat  / n_items, 2) if meal_fat  is not None else None),
                    "instructions": i_instr or meal_instr,
                    "ingredients":  i_ing,   # stored as JSONB (string is valid JSON)
                })

        if meals:
            out.append({"day_number": day_num, "day_label": day_label, "meals": meals})

    return out


def _iso(v: Any) -> Optional[str]:
    try:
        return v.isoformat() if v is not None and hasattr(v, "isoformat") else v
    except Exception:
        return None


def _num(v: Any) -> Optional[float]:
    if v is None:
        return None
    try:
        f = float(v)
        return int(f) if f.is_integer() else round(f, 2)
    except (TypeError, ValueError):
        return None


def _jsonb(v: Any) -> Any:
    """asyncpg returns JSONB columns as str; parse to objects for the API."""
    if isinstance(v, str):
        try:
            return json.loads(v)
        except (ValueError, TypeError):
            return v
    return v


@router.get("/patient/{patient_id}")
async def get_patient_nutrition(
    patient_id: str,
    current_user: Union[PhoneUser, User] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    rdb: Optional[AsyncSession] = Depends(get_regional_db_or_none),
):
    """Return the current nutrition prescription for a patient, or {has_plan: False}.
    Automatically serves translated content from pal_regional_db when the user's
    preferred_language is a regional language (non-English)."""
    patient = await verify_patient_ownership(patient_id, current_user, db)

    phone10 = ""
    for cand in (getattr(patient, "phone", None), getattr(current_user, "phone_number", None)):
        d = re.sub(r"\D", "", cand or "")[-10:]
        if len(d) == 10:
            phone10 = d
            break

    presc = (await db.execute(
        text(
            """
            SELECT * FROM nutrition_prescriptions
            WHERE pal_patient_id::text = :pid
               OR (:phone10 <> '' AND right(regexp_replace(coalesce(patient_phone,''), '\\D', '', 'g'), 10) = :phone10)
            ORDER BY is_current DESC NULLS LAST, coalesce(published_at, received_at) DESC
            LIMIT 1
            """
        ),
        {"pid": patient_id, "phone10": phone10},
    )).mappings().first()

    if not presc:
        return {"has_plan": False}

    pid = presc["id"]

    async def _rows(sql: str):
        return (await db.execute(text(sql), {"pid": pid})).mappings().all()

    # `ingredients` was added after the table first shipped; tolerate DBs where the
    # migration hasn't run yet so a missing column never blanks the whole plan.
    has_ingredients_col = (await db.execute(text(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_name = 'nutrition_menu_items' AND column_name = 'ingredients' LIMIT 1"
    ))).first() is not None

    menu_rows = await _rows(
        "SELECT day_number, day_label, feed_time, recipe_id, recipe_name, servings, "
        "energy_kcal, protein_g, carb_g, fat_g, fibre_g, sugar_g, "
        "serving_qty, serving_unit, instructions"
        + (", ingredients " if has_ingredients_col else " ")
        + "FROM nutrition_menu_items WHERE prescription_id = :pid "
        "ORDER BY day_number, id"
    )
    daytotal_rows = await _rows(
        "SELECT day_number, day_label, energy_kcal, protein_g, carb_g, fat_g, fibre_g, sugar_g "
        "FROM nutrition_day_totals WHERE prescription_id = :pid ORDER BY day_number"
    )
    diagnosis_rows = await _rows(
        "SELECT code, description FROM nutrition_diagnoses WHERE prescription_id = :pid ORDER BY id"
    )
    instruction_rows = await _rows(
        "SELECT text, source FROM nutrition_instructions WHERE prescription_id = :pid ORDER BY id"
    )
    guidance_rows = await _rows(
        "SELECT kind, text, source FROM nutrition_guidance WHERE prescription_id = :pid ORDER BY id"
    )
    lab_rows = await _rows(
        "SELECT analyte, display_name, result, numeric_value, unit, flag, stale, age_days, collected_at "
        "FROM nutrition_labs WHERE prescription_id = :pid ORDER BY id"
    )
    checkin_rows = await _rows(
        "SELECT label, prompt, stream, frequency FROM nutrition_checkins WHERE prescription_id = :pid ORDER BY id"
    )

    # Group menu items by day, keyed by day_number, preserving order.
    totals_by_day = {r["day_number"]: r for r in daytotal_rows}
    days: dict = {}
    for r in menu_rows:
        dn = r["day_number"]
        if dn not in days:
            tot = totals_by_day.get(dn)
            days[dn] = {
                "day_number": dn,
                "day_label": r["day_label"],
                "totals": {
                    "energy_kcal": _num(tot["energy_kcal"]) if tot else None,
                    "protein_g": _num(tot["protein_g"]) if tot else None,
                    "carb_g": _num(tot["carb_g"]) if tot else None,
                    "fat_g": _num(tot["fat_g"]) if tot else None,
                    "fibre_g": _num(tot["fibre_g"]) if tot else None,
                    "sugar_g": _num(tot["sugar_g"]) if tot else None,
                } if tot else None,
                "items": [],
            }
        days[dn]["items"].append({
            "feed_time": r["feed_time"],
            "recipe_id": r["recipe_id"],
            "recipe_name": r["recipe_name"],
            "servings": _num(r["servings"]),
            "energy_kcal": _num(r["energy_kcal"]),
            "protein_g": _num(r["protein_g"]),
            "carb_g": _num(r["carb_g"]),
            "fat_g": _num(r["fat_g"]),
            "fibre_g": _num(r["fibre_g"]),
            "sugar_g": _num(r["sugar_g"]),
            "serving_qty": _num(r["serving_qty"]),
            "serving_unit": r["serving_unit"],
            "instructions": r["instructions"],
            "ingredients": _jsonb(r["ingredients"]) if has_ingredients_col else None,
        })

    # ── Auto-translate menu items when user has a regional language ──────────
    # Strategy: serve from cache only (never block on Sarvam).
    # If translations are cached → return translated data immediately.
    # If not cached → return English now + trigger background prefetch so
    #                 the next page load will have translations ready.
    lang = _user_lang(current_user)
    from services.translation.service import TranslationService, _is_english
    from services.translation.repository import TranslationRepository
    if not _is_english(lang) and rdb is not None and days:
        try:
            repo = TranslationRepository(rdb)
            all_items = [item for day in days.values() for item in day["items"]]
            # Check if at least the first item is already cached.
            first_item = all_items[0] if all_items else None
            first_cached = None
            if first_item:
                to_check = {f: first_item.get(f) for f in ["recipe_name", "instructions", "ingredients"]
                            if isinstance(first_item.get(f), str) and first_item.get(f)}
                first_cached = await repo.get(
                    "nutrition_menu_items", str(first_item.get("id", "")),
                    lang, to_check
                ) if to_check else None

            if first_cached is not None:
                # Translations are cached — serve them all from regional DB (fast).
                svc = TranslationService(rdb, lang)
                for dn, day in days.items():
                    days[dn]["items"] = await svc.translate_list(
                        day["items"], "nutrition_menu_items", "id",
                        ["recipe_name", "instructions", "ingredients"]
                    )
            else:
                # Not cached yet — return English now, prefetch in background.
                logger.info("Nutrition translations not cached for lang=%s — returning English, triggering prefetch", lang)
                from fastapi import BackgroundTasks as _BT
                async def _bg_prefetch():
                    from database import AsyncSessionLocal
                    from database_regional import _RegionalSessionLocal
                    if _RegionalSessionLocal is None:
                        return
                    async with AsyncSessionLocal() as bg_db, _RegionalSessionLocal() as bg_rdb:
                        try:
                            from sqlalchemy import text as _t
                            rows = (await bg_db.execute(_t(
                                "SELECT ni.id, ni.recipe_name, ni.instructions, ni.ingredients "
                                "FROM nutrition_menu_items ni "
                                "JOIN nutrition_prescriptions np ON np.id = ni.prescription_id "
                                "WHERE np.pal_patient_id::text = :pid"
                            ), {"pid": patient_id})).mappings().all()
                            items = [dict(r) for r in rows]
                            bg_svc = TranslationService(bg_rdb, lang)
                            await bg_svc.translate_list(
                                items, "nutrition_menu_items", "id",
                                ["recipe_name", "instructions", "ingredients"]
                            )
                            logger.info("Background nutrition prefetch done for lang=%s, %d items", lang, len(items))
                        except Exception as _be:
                            logger.warning("Background nutrition prefetch failed: %s", _be)
                import asyncio as _aio
                _aio.ensure_future(_bg_prefetch())
        except Exception as _te:
            logger.warning("Nutrition auto-translate check failed (%s): %s", lang, _te)

    return {
        "has_plan": True,
        "prescription": {
            "id": presc["id"],
            "status": presc["status"],
            "version": presc["version"],
            "is_current": presc["is_current"],
            "dietitian_name": presc["dietitian_name"],
            "clinic_name": presc["clinic_name"],
            "issued_at": _iso(presc["published_at"]) or _iso(presc["created_at"]) or _iso(presc["received_at"]),
            "goal": {
                "label": presc["goal_label"],
                "direction": presc["goal_direction"],
                "summary": presc["goal_summary"],
            },
            "diet_pattern": presc["diet_pattern"],
            "cuisine": presc["cuisine"],
            "cycle_days": presc["cycle_days"],
            "targets": {
                "energy_kcal_min": _num(presc["energy_kcal_min"]),
                "energy_kcal_max": _num(presc["energy_kcal_max"]),
                "protein_g": _num(presc["protein_g"]),
                "carb_g": _num(presc["carb_g"]),
                "fat_g": _num(presc["fat_g"]),
            },
            "anthropometry": {
                "bmi": _num(presc["bmi"]),
                "bmi_status": presc["bmi_status"],
                "height_cm": _num(presc["height_cm"]),
                "weight_kg": _num(presc["weight_kg"]),
                "ree_kcal": _num(presc["ree_kcal"]),
            },
            "consultation_summary": presc["consultation_summary"],
            "followup": _jsonb(presc["followup"]),
            "diagnoses": [{"code": r["code"], "description": r["description"]} for r in diagnosis_rows],
            "days": list(days.values()),
            "instructions": [{"text": r["text"], "source": r["source"]} for r in instruction_rows],
            "guidance": [{"kind": r["kind"], "text": r["text"], "source": r["source"]} for r in guidance_rows],
            "labs": [{
                "analyte": r["analyte"],
                "display_name": r["display_name"],
                "result": r["result"],
                "numeric_value": _num(r["numeric_value"]),
                "unit": r["unit"],
                "flag": r["flag"],
                "stale": r["stale"],
                "age_days": r["age_days"],
                "collected_at": _iso(r["collected_at"]),
            } for r in lab_rows],
            "checkins": [{
                "label": r["label"],
                "prompt": r["prompt"],
                "stream": r["stream"],
                "frequency": r["frequency"],
            } for r in checkin_rows],
        },
    }


def _user_lang(user: Any) -> str:
    """Get the user's preferred language, defaulting to English."""
    return getattr(user, "preferred_language", None) or "en"


@router.post("/patient/{patient_id}/generate-menu")
async def generate_patient_nutrition_menu(
    patient_id: str,
    current_user: Union[PhoneUser, User] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Generate a daily menu via DocEHR and store it in nutrition_menu_items.
    Called when the patient clicks 'Generate daily menu' on the nutrition page.
    Requires a prescription with targets already on file (from iNutriMon).
    Returns the full updated nutrition plan on success."""
    from services.mcp_auth import mint_mcp_token, owned_patient_ids
    from services.fastmcp_client import get_fastmcp_client

    patient = await verify_patient_ownership(patient_id, current_user, db)

    # Locate the patient's current prescription ─ same matching logic as GET.
    phone10 = ""
    for cand in (getattr(patient, "phone", None), getattr(current_user, "phone_number", None)):
        d = re.sub(r"\D", "", cand or "")[-10:]
        if len(d) == 10:
            phone10 = d
            break

    presc = (await db.execute(
        text("""
            SELECT id FROM nutrition_prescriptions
            WHERE pal_patient_id::text = :pid
               OR (:phone10 <> '' AND right(regexp_replace(coalesce(patient_phone,''), '\\D', '', 'g'), 10) = :phone10)
            ORDER BY is_current DESC NULLS LAST, coalesce(published_at, received_at) DESC
            LIMIT 1
        """),
        {"pid": patient_id, "phone10": phone10},
    )).mappings().first()

    if not presc:
        raise HTTPException(status_code=404, detail="No nutrition prescription found for this patient.")

    prescription_id = presc["id"]

    # Call DocEHR via the fastmcp orchestration (gathers demographics + targets from PAL DB).
    allowed_pids = await owned_patient_ids(db, current_user)
    mcp_token = mint_mcp_token(str(current_user.id), allowed_pids)
    result = await get_fastmcp_client().generate_diet_plan_for_patient(patient_id, db, mcp_token)

    # Distinguish "no plan in DB" vs "DocEHR technical failure".
    if isinstance(result, dict):
        reason = result.get("reason")
        if reason in ("no_nutrition_plan", "no_targets"):
            raise HTTPException(status_code=422, detail=result.get("message", "No nutrition targets on file."))
        if reason == "generation_failed":
            logger.error("generate-menu: DocEHR error=%s sent=%s", result.get("docehr_error"), result.get("sent_arguments"))
            raise HTTPException(status_code=502, detail=f"Diet plan generation failed: {result.get('docehr_error', 'unknown')}")
        if "error" in result:
            raise HTTPException(status_code=502, detail=str(result["error"]))

    # DocEHR response format (confirmed from live response):
    # {
    #   "plan_id": "...", "days": [
    #     { "day": 1, "meals": [
    #       { "meal_type": "breakfast", "feed_time_code": "BF",
    #         "recipe_id": "nr_...", "recipe_name": "...", "servings": 1,
    #         "instructions": "...", "ingredientsPerServing": "A - 100g; B - 50g",
    #         "nutrition": {"calories": 609.8, "protein": 33.2, "carbs": 76.3,
    #                       "fat": 17.5, "fibre": 25.3} }
    #     ], "daily_summary": {...} }
    #   ]
    # }
    days_raw = result.get("days") if isinstance(result, dict) else None
    if not days_raw:
        logger.error("generate-menu: no days in DocEHR response: %s", str(result)[:500])
        raise HTTPException(status_code=502, detail="Diet plan returned no days. Please try again.")

    today = date.today()

    # Clear existing generated items for this prescription.
    await db.execute(text("DELETE FROM nutrition_menu_items WHERE prescription_id = :pid"), {"pid": prescription_id})
    await db.execute(text("DELETE FROM nutrition_day_totals  WHERE prescription_id = :pid"), {"pid": prescription_id})

    for i, day in enumerate(days_raw):
        day_num   = day.get("day") or (i + 1)
        # Compute weekday label from today so the today-tab auto-detection works.
        day_label = _WEEKDAYS[(today + timedelta(days=i)).weekday()]

        day_kcal = 0.0; day_prot = 0.0; day_carb = 0.0; day_fat = 0.0

        for meal in (day.get("meals") or []):
            n    = meal.get("nutrition") or {}
            kcal = _num(n.get("calories"))
            prot = _num(n.get("protein"))
            carb = _num(n.get("carbs"))
            fat  = _num(n.get("fat"))
            fibr = _num(n.get("fibre"))
            ing  = meal.get("ingredientsPerServing")  # str | None
            ft   = meal.get("feed_time_code") or _meal_code(meal.get("meal_type"))

            # INSERT without ingredients first (no JSONB cast needed).
            await db.execute(text(
                "INSERT INTO nutrition_menu_items"
                " (prescription_id, day_number, day_label, feed_time, recipe_id,"
                "  recipe_name, servings, energy_kcal, protein_g, carb_g, fat_g,"
                "  fibre_g, instructions)"
                " VALUES"
                " (:pid, :dn, :dl, :ft, :rid, :name, :srv, :kcal, :pro, :carb,"
                "  :fat, :fib, :instr)"
                " RETURNING id"
            ), {
                "pid":  prescription_id, "dn": day_num,  "dl": day_label,
                "ft":   ft,              "rid": meal.get("recipe_id"),
                "name": meal.get("recipe_name"),
                "srv":  _num(meal.get("servings")),
                "kcal": kcal, "pro": prot, "carb": carb, "fat": fat, "fib": fibr,
                "instr": meal.get("instructions"),
            })

            # Store ingredientsPerServing in a follow-up UPDATE.
            # We use a JSON string value (the semicolon-separated ingredient text
            # stored as a JSONB string), fetched and displayed by toIngredients().
            if ing:
                ing_escaped = json.dumps(ing)   # e.g. '"Tomato - 100g; ..."'
                await db.execute(text(
                    "UPDATE nutrition_menu_items"
                    " SET ingredients = CAST(:v AS jsonb)"
                    " WHERE prescription_id = :pid AND day_number = :dn"
                    "   AND feed_time = :ft AND recipe_name = :name"
                    "   AND id = (SELECT id FROM nutrition_menu_items"
                    "             WHERE prescription_id = :pid AND day_number = :dn"
                    "               AND feed_time = :ft AND recipe_name = :name"
                    "             ORDER BY id DESC LIMIT 1)"
                ), {"v": ing_escaped, "pid": prescription_id, "dn": day_num,
                    "ft": ft, "name": meal.get("recipe_name")})

            day_kcal += float(kcal or 0); day_prot += float(prot or 0)
            day_carb += float(carb or 0); day_fat  += float(fat  or 0)

        await db.execute(text(
            "INSERT INTO nutrition_day_totals"
            " (prescription_id, day_number, day_label, energy_kcal, protein_g, carb_g, fat_g)"
            " VALUES (:pid, :dn, :dl, :kcal, :pro, :carb, :fat)"
        ), {"pid": prescription_id, "dn": day_num, "dl": day_label,
            "kcal": round(day_kcal, 2), "pro": round(day_prot, 2),
            "carb": round(day_carb, 2), "fat": round(day_fat, 2)})

    await db.commit()
    logger.info("generate-menu: stored %d days for prescription %s", len(days_raw), prescription_id)

    # Return the full updated plan (same as the GET endpoint).
    return await get_patient_nutrition(patient_id, current_user, db)
