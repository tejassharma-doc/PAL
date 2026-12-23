"""
FastMCP Client - Bridge to multiple MCP servers
Connects to:
1. FastMCP server (http://fastmcp:8002) - Patient data tools
2. External MCP-DocEHR (from config DOCEHR_MCP_URL) - Doctor/appointment tools
3. bioRxiv MCP (from config BIORXIV_MCP_URL) - Medical research paper tools
4. PubMed - served directly via NCBI E-utilities (clinical/pubmed.py), no external server required
"""
import logging
import json
import httpx
from typing import Any, Dict, List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from config import get_settings
from models.patient import Patient
from models.doctor import Doctor
from models.clinic import Clinic

logger = logging.getLogger(__name__)

# MCP Server URLs
FASTMCP_SERVER_URL = "http://fastmcp:8002"  # Internal docker network

# ---------------------------------------------------------------------------
# bioRxiv human-relevance guardrail
#
# bioRxiv has no MeSH Terms, so we use two layers:
#   1. Query augmentation  — append human-relevant terms before sending the
#      search to the MCP server, biasing results toward clinical/human work.
#   2. Post-filter         — drop articles whose title+abstract carry animal-
#      model signals but no human signals.  Conservative by design: only the
#      clearly non-human articles are dropped, so a human study that mentions
#      an animal model in passing is kept.
# ---------------------------------------------------------------------------

_BIORXIV_HUMAN_SIGNALS = (
    "human", "humans", "patient", "patients", "clinical",
    "participant", "participants", "volunteer", "volunteers",
    "cohort", "randomized", "randomised", "trial", "trials",
    "person", "persons", "people",
)

# Anything here without a human signal → drop.  Kept short and unambiguous to
# avoid false positives (e.g. "rat" alone excluded "rat poison" studies that
# actually enrolled humans).
_BIORXIV_ANIMAL_SIGNALS = (
    "mouse", "mice", "murine",
    "zebrafish", "drosophila", "c. elegans",
    "xenograft", "hek293", "hela",
)


def _word_in(text: str, word: str) -> bool:
    """True when *word* appears as a whole word in *text* (already lowercased)."""
    idx = text.find(word)
    while idx >= 0:
        before_ok = idx == 0 or not text[idx - 1].isalpha()
        after_ok = (idx + len(word) >= len(text)) or not text[idx + len(word)].isalpha()
        if before_ok and after_ok:
            return True
        idx = text.find(word, idx + 1)
    return False


def _augment_biorxiv_query(query: str) -> str:
    """Append a human-relevance clause unless the query already expresses one."""
    lower = query.lower()
    if any(_word_in(lower, t) for t in ("human", "patient", "clinical", "cohort", "trial")):
        return query
    return f"{query} (human OR patients OR clinical)"


def _article_text(article: dict) -> str:
    """Concatenate title and abstract fields from a bioRxiv article dict."""
    parts = []
    for key in ("title", "abstract", "rel_title", "rel_abs"):
        val = article.get(key, "")
        if isinstance(val, str):
            parts.append(val)
    return " ".join(parts).lower()


def _is_animal_only(text: str) -> bool:
    """True when the article text has animal signals but no human signals."""
    has_animal = any(_word_in(text, t) for t in _BIORXIV_ANIMAL_SIGNALS)
    if not has_animal:
        return False
    has_human = any(_word_in(text, t) for t in _BIORXIV_HUMAN_SIGNALS)
    return not has_human


def _filter_biorxiv_for_humans(result: Any) -> Any:
    """
    Post-filter a bioRxiv MCP result to human-relevant preprints.
    Handles list results and dicts with a recognised collection key.
    Unknown shapes are passed through unchanged.
    """
    articles: List[Any] | None = None
    wrapper_key: str | None = None

    if isinstance(result, list):
        articles = result
    elif isinstance(result, dict):
        for key in ("results", "collection", "articles", "preprints", "data"):
            if isinstance(result.get(key), list):
                articles = result[key]
                wrapper_key = key
                break

    if articles is None:
        logger.debug("MCP-bioRxiv: unknown result shape, skipping human filter")
        return result

    before = len(articles)
    kept = [
        a for a in articles
        if not isinstance(a, dict) or not _is_animal_only(_article_text(a))
    ]
    dropped = before - len(kept)
    if dropped:
        logger.info(
            "MCP-bioRxiv: human guardrail dropped %d/%d non-human preprint(s)",
            dropped, before,
        )

    if wrapper_key is not None:
        return {**result, wrapper_key: kept}
    return kept

# bioRxiv tools - for research paper lookups
BIORXIV_TOOLS = [
    "biorxiv_search_preprints",
    "biorxiv_get_preprint",
    "biorxiv_get_fulltext",
    "biorxiv_list_recent",
    "biorxiv_get_published_version",
    "biorxiv_list_categories"
]

# PubMed tools - served directly via NCBI E-utilities (clinical/pubmed.py)
PUBMED_TOOLS = [
    "pubmed_search",
    "pubmed_search_advanced"
]

# Honorific prefixes that the LLM may include in a doctor name but that are
# never stored in the doctors table.  Stripped before the ilike lookup so that
# "Dr. Rajesh Kumar", "Dr Rajesh Kumar" and "Rajesh Kumar" all resolve to the
# same row.
_DOCTOR_PREFIXES = (
    "dr. ", "dr ", "prof. ", "prof ", "doctor ", "professor ",
    "mr. ", "mr ", "ms. ", "ms ", "mrs. ", "mrs ",
)


def _strip_doctor_prefix(name: str) -> str:
    """Return *name* with any leading honorific prefix removed."""
    lower = name.lower().lstrip()
    for prefix in _DOCTOR_PREFIXES:
        if lower.startswith(prefix):
            return name.lstrip()[len(prefix):].strip()
    return name.strip()


# ── Diet-plan generation (DocEHR) ────────────────────────────────────────────
# PAL assembles the generate_diet_plan arguments from its own DB — the patient's
# demographics and the daily calorie/macro targets their dietitian prescribed —
# and forwards them to the DocEHR MCP. The small model only passes patient_id, so
# it can't get the nine numeric/enum args wrong. DocEHR's own schema for this tool
# is hidden (see _fetch_external_tools) so only the simplified PAL schema is shown.
DIET_PLAN_TOOL = "generate_diet_plan"


def _norm(s: Optional[str]) -> str:
    return (s or "").strip().lower()


def _map_diet_goal(goal_label: Optional[str], goal_summary: Optional[str] = "") -> str:
    """Map PAL's free-text nutrition goal to DocEHR's goal enum."""
    text = f"{_norm(goal_label)} {_norm(goal_summary)}"
    if any(w in text for w in ("loss", "lose", "reduce", "reduc", "slim")):
        return "weight_loss"
    if any(w in text for w in ("gain", "muscle", "bulk")):
        return "weight_gain"
    return "maintenance"


def _map_diet_pref(diet_pattern: Optional[str]) -> str:
    """Map PAL's diet pattern to DocEHR's dietary_preference enum."""
    t = _norm(diet_pattern)
    if "vegan" in t:
        return "VEGAN"
    if "non" in t:            # "non-vegetarian", "non veg"
        return "NON_VEGETARIAN"
    if "egg" in t:
        return "EGGETARIAN"
    if "veg" in t:
        return "VEGETARIAN"
    return "VEGETARIAN"


def _age_from_dob(dob: Any) -> Optional[int]:
    """Best-effort age in whole years from a date / datetime / ISO string."""
    from datetime import date, datetime as _dt
    if not dob:
        return None
    try:
        if isinstance(dob, str):
            d = _dt.fromisoformat(dob[:10]).date()
        elif isinstance(dob, _dt):
            d = dob.date()
        elif isinstance(dob, date):
            d = dob
        else:
            return None
        today = date.today()
        return today.year - d.year - ((today.month, today.day) < (d.month, d.day))
    except Exception:  # noqa: BLE001
        return None


class FastMCPClient:
    """Bridge client connecting to FastMCP, DocEHR, bioRxiv, and PubMed MCP servers"""

    def __init__(self):
        settings = get_settings()
        self.fastmcp_url = FASTMCP_SERVER_URL

        # DocEHR MCP
        self.external_mcp_url = settings.docehr_mcp_url
        self.external_mcp_enabled = settings.docehr_enabled and bool(settings.docehr_mcp_url)

        # bioRxiv MCP
        self.biorxiv_mcp_url = getattr(settings, 'biorxiv_mcp_url', None)
        self.biorxiv_mcp_enabled = getattr(settings, 'biorxiv_mcp_enabled', False) and bool(self.biorxiv_mcp_url)

        self.timeout = 30.0

        if self.external_mcp_enabled:
            logger.info(f"MCP-DocEHR enabled: {self.external_mcp_url}")
        else:
            logger.info("MCP-DocEHR disabled")

        if self.biorxiv_mcp_enabled:
            logger.info(f"MCP-bioRxiv enabled: {self.biorxiv_mcp_url}")
        else:
            logger.info("MCP-bioRxiv disabled")

    async def call_tool(
        self,
        tool_name: str,
        arguments: Dict[str, Any],
        db: AsyncSession,
        mcp_token: Optional[str] = None,
    ) -> Any:
        """
        Route tool calls to appropriate MCP server

        Args:
            tool_name: Name of the tool
            arguments: Tool arguments as dict
            db: Database session (for external MCP ID translation)
            mcp_token: Short-lived, patient-scoped JWT minted by the API for the
                local FastMCP (patient-data) server. Required by that server now
                that it authenticates every call; ignored by the other MCPs,
                which carry no PHI.

        Returns:
            Tool result from MCP server
        """
        try:
            # Check if it's a local FastMCP tool (patient data)
            if tool_name in ["get_patient_info", "get_patient_records", "get_latest_prescription", "get_lab_results", "get_medication_schedule", "get_nutrition_plan", "search_patients"]:
                logger.info(f"FastMCP: Calling {tool_name}")
                result = await self._call_fastmcp_tool(tool_name, arguments, mcp_token)
                logger.info(f"FastMCP: Got response from {tool_name}")
                return result

            # Diet-plan generation: PAL gathers demographics + prescribed targets
            # from its own DB and forwards to DocEHR (patient must have a plan).
            elif tool_name == DIET_PLAN_TOOL:
                logger.info("Diet-plan: orchestrating generate_diet_plan from PAL data")
                return await self._orchestrate_diet_plan(arguments, db, mcp_token)

            # Knowledge retrieval (embedding RAG over the PubMed corpus)
            elif tool_name == "search_medical_literature":
                logger.info("Knowledge: Calling search_medical_literature")
                result = await self._call_knowledge_search(arguments)
                logger.info("Knowledge: Got response from search_medical_literature")
                return result

            # Check if it's a bioRxiv research tool
            elif tool_name in BIORXIV_TOOLS:
                logger.info(f"MCP-bioRxiv: Calling {tool_name}")
                result = await self._call_biorxiv_tool(tool_name, arguments)
                logger.info(f"MCP-bioRxiv: Got response from {tool_name}")
                return result

            # Check if it's a PubMed literature search tool
            elif tool_name in PUBMED_TOOLS:
                logger.info(f"PubMed-direct: Calling {tool_name}")
                result = await self._call_pubmed_direct(tool_name, arguments)
                logger.info(f"PubMed-direct: Got response from {tool_name}")
                return result

            else:
                # External MCP tool (doctor/appointment) - needs ID translation
                logger.info(f"MCP-DocEHR: Calling {tool_name} with args: {arguments}")
                result = await self._call_external_mcp_tool(tool_name, arguments, db)
                logger.info(f"MCP-DocEHR: Got response from {tool_name}")
                return result

        except Exception as e:
            logger.error(f"Error calling tool {tool_name}: {e}")
            raise

    async def _call_fastmcp_tool(
        self, tool_name: str, arguments: Dict[str, Any], mcp_token: Optional[str] = None
    ) -> Any:
        """Call a tool on the FastMCP server (uses HTTP wrapper over FastMCP).

        The token travels in the Authorization header; the FastMCP server
        rejects the call with 401/403 if it is missing, invalid, or does not
        cover the requested patient.
        """
        headers = {"Authorization": f"Bearer {mcp_token}"} if mcp_token else None
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.post(
                f"{self.fastmcp_url}/tools/call",
                json={
                    "name": tool_name,
                    "arguments": arguments
                },
                headers=headers,
            )
            response.raise_for_status()
            result = response.json()

            # Extract content from response
            if isinstance(result, dict) and "content" in result:
                return result["content"]
            return result

    async def _orchestrate_diet_plan(
        self, arguments: Dict[str, Any], db: AsyncSession, mcp_token: Optional[str]
    ) -> Any:
        """Build a generate_diet_plan request from PAL's own records, then forward
        it to DocEHR. The patient must already have a dietitian nutrition plan so
        the daily calorie/macro targets exist — otherwise we decline (per product
        decision) and ask them to consult a dietitian first, rather than inventing
        targets. The agent only needs to pass patient_id."""
        patient_id = arguments.get("patient_id")
        if not patient_id:
            return {"error": "patient_id is required to generate a diet plan"}

        # 1) Existing dietitian plan → daily targets, anthropometry, goal, pattern.
        try:
            plan = await self._call_fastmcp_tool(
                "get_nutrition_plan", {"patient_id": patient_id}, mcp_token
            )
        except Exception as exc:  # noqa: BLE001
            logger.error("generate_diet_plan: get_nutrition_plan failed: %s", exc)
            return {"error": f"Could not read the patient's nutrition plan: {exc}"}

        if not isinstance(plan, dict) or not plan.get("has_plan"):
            return {
                "generated": False,
                "reason": "no_nutrition_plan",
                "message": (
                    "The patient has no nutrition plan on file, so there are no prescribed "
                    "daily calorie/protein/carb targets to build a diet plan from. Tell the "
                    "patient they need to consult a dietitian first — a new diet plan can only "
                    "be generated once their targets are recorded. Do NOT invent a plan."
                ),
            }

        targets = plan.get("daily_targets") or {}
        anthro = plan.get("anthropometry") or {}
        kcal = targets.get("energy_kcal_max") or targets.get("energy_kcal_min")
        protein_g = targets.get("protein_g")
        carb_g = targets.get("carb_g")
        fat_g = targets.get("fat_g")

        # A plan row with no macro targets is as good as no plan for this purpose.
        if not any(v is not None for v in (kcal, protein_g, carb_g)):
            return {
                "generated": False,
                "reason": "no_targets",
                "message": (
                    "The patient's nutrition plan has no calorie or macro targets set, so a "
                    "diet plan can't be generated from it. Tell the patient to consult a "
                    "dietitian so their daily targets are recorded first. Do NOT invent a plan."
                ),
            }

        # 2) Demographics (age from DOB, gender) — best-effort, non-fatal.
        age: Optional[int] = None
        gender: Optional[str] = None
        try:
            info = await self._call_fastmcp_tool(
                "get_patient_info", {"patient_id": patient_id}, mcp_token
            )
            if isinstance(info, dict):
                age = _age_from_dob(info.get("date_of_birth")) or info.get("age")
                gender = _norm(info.get("gender")) or None
        except Exception as exc:  # noqa: BLE001
            logger.warning("generate_diet_plan: get_patient_info failed, continuing: %s", exc)

        # 3) meals/day — from the stored plan unless the caller overrides it.
        meals_per_day = arguments.get("meals_per_day")
        if not meals_per_day:
            mp_days = plan.get("meal_plan_days") or []
            first_meals = mp_days[0].get("meals") if mp_days else None
            meals_per_day = len(first_meals) if first_meals else 5

        goal_obj = plan.get("goal") or {}
        built = {
            "age": age,
            "gender": gender or "unspecified",
            "height_cm": anthro.get("height_cm"),
            "weight_kg": anthro.get("weight_kg"),
            "activity_level": arguments.get("activity_level") or "moderately_active",
            "goal": _map_diet_goal(goal_obj.get("label"), goal_obj.get("summary")),
            "dietary_preference": _map_diet_pref(plan.get("diet_pattern")),
            "meals_per_day": int(meals_per_day) if meals_per_day else 5,
            "duration_days": int(arguments.get("duration_days") or 7),
            # Prescribed daily targets from the dietitian consultation (PAL DB),
            # under DocEHR's generate_diet_plan field names (calories/protein/carbs/
            # fat, all in grams except calories in kcal). Omitting any lets DocEHR
            # auto-derive it, so we only send the ones we actually have.
            "calories": float(kcal) if kcal is not None else None,
            "protein": float(protein_g) if protein_g is not None else None,
            "carbs": float(carb_g) if carb_g is not None else None,
            "fat": float(fat_g) if fat_g is not None else None,
        }
        # Drop empty values so DocEHR gets a clean payload.
        built = {k: v for k, v in built.items() if v is not None}

        logger.info("generate_diet_plan: forwarding to DocEHR with %s", built)
        try:
            result = await self._call_external_mcp_tool(DIET_PLAN_TOOL, built, db)
        except Exception as exc:  # noqa: BLE001
            # A DocEHR-side failure (tool missing, schema/enum rejection, auth,
            # timeout) is a TECHNICAL error — the patient's plan and targets are
            # fine, so the agent must NOT tell them to consult a dietitian here.
            logger.error("generate_diet_plan: DocEHR call failed: %s", exc, exc_info=True)
            return {
                "generated": False,
                "reason": "generation_failed",
                "docehr_error": str(exc),
                "sent_arguments": built,
                "message": (
                    "A technical problem with the diet-plan system stopped the plan from being "
                    "generated. Apologise to the patient and ask them to try again in a little "
                    "while. Do NOT tell them to consult a dietitian — their nutrition plan and "
                    "targets are already on file and are fine."
                ),
            }
        return result

    async def generate_diet_plan_for_patient(
        self, patient_id: str, db: AsyncSession, mcp_token: Optional[str] = None
    ) -> Any:
        """Public entry point used by the nutrition router's 'Generate menu' button.
        Gathers demographics + targets from PAL, calls DocEHR, returns raw result."""
        return await self._orchestrate_diet_plan({"patient_id": patient_id}, db, mcp_token)

    def _diet_plan_tool_schema(self) -> List[Dict[str, Any]]:
        """PAL-side schema for generate_diet_plan: the model only passes patient_id
        (and optional overrides); PAL fills the rest from the patient's records."""
        return [{
            "type": "function",
            "function": {
                "name": DIET_PLAN_TOOL,
                "description": (
                    "Generate a NEW personalised diet/meal plan for the patient via the "
                    "dietitian system (DocEHR). Call this ONLY when the patient explicitly asks "
                    "to make, create or generate a new diet plan — for questions about their "
                    "EXISTING plan use get_nutrition_plan instead. PAL automatically fills in "
                    "the patient's age, gender, height, weight, goal, dietary preference and "
                    "their prescribed daily calorie/protein/carb targets from their records, so "
                    "you normally only need to pass patient_id. The patient must already have a "
                    "dietitian nutrition plan on file; if not, this returns a message telling "
                    "you to ask them to consult a dietitian first — relay that, never invent a plan."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "patient_id": {
                            "type": "string",
                            "description": "PAL internal patient UUID (current logged-in user)",
                        },
                        "duration_days": {
                            "type": "integer",
                            "description": "Days the plan should cover (default 7). Only set if the user asks for a specific length.",
                        },
                        "meals_per_day": {
                            "type": "integer",
                            "description": "Meals per day (default: taken from the patient's existing plan). Only set if the user asks.",
                        },
                        "activity_level": {
                            "type": "string",
                            "description": "Optional activity override: sedentary, lightly_active, moderately_active, or very_active. Defaults to moderately_active.",
                        },
                    },
                    "required": ["patient_id"],
                },
            },
        }]

    async def _translate_external_params(self, tool_name: str, arguments: Dict[str, Any], db: AsyncSession) -> Dict[str, Any]:
        """
        Translate PAL parameters to DocEHR external IDs

        Translations:
        - patient_id (UUID) → patient_phonenumber (phone from patients)
        - doctor_name (string) → doctorId (external_id from doctors by name)
        - clinic_name (string) → clinicId (external_id from clinics by name)
        """
        translated = {}

        # Translate patient_id to phone number
        if "patient_id" in arguments:
            patient_id = arguments["patient_id"]
            logger.info(f"MCP-DocEHR: Translating patient_id {patient_id} to phone number")

            # Use ORM query instead of raw SQL
            result = await db.execute(
                select(Patient).where(Patient.id == patient_id)
            )
            patient = result.scalar_one_or_none()

            logger.info(f"MCP-DocEHR: Patient found: {patient is not None}")

            if patient:
                logger.info(f"MCP-DocEHR: Patient phone: {patient.phone}, phone_user_id: {patient.phone_user_id}")

                if patient.phone:
                    translated["patient_phonenumber"] = patient.phone
                    logger.info(f"MCP-DocEHR: patient_id → patient_phonenumber: {patient.phone}")
                else:
                    logger.error(f"MCP-DocEHR: Patient phone is null for id: {patient_id}")
                    raise Exception(f"Patient phone number is null for id: {patient_id}")
            else:
                logger.error(f"MCP-DocEHR: No patient found with id: {patient_id}")
                raise Exception(f"No patient found with id: {patient_id}")

        # Translate doctor_name to external_id
        if "doctor_name" in arguments:
            doctor_name = arguments["doctor_name"]
            search_name = _strip_doctor_prefix(doctor_name)
            logger.info(
                f"MCP-DocEHR: Translating doctor_name '{doctor_name}' "
                f"(searching as '{search_name}') to external_id"
            )

            # Use ORM query — match on name without honorific prefix
            result = await db.execute(
                select(Doctor).where(Doctor.full_name.ilike(f"%{search_name}%"))
            )
            doctor = result.scalars().first()

            if doctor and doctor.external_id:
                translated["doctorId"] = doctor.external_id
                logger.info(f"MCP-DocEHR: doctor_name '{doctor_name}' → doctorId: {doctor.external_id}")
            else:
                # Don't hard-fail on a near-miss name. Return the real doctor names
                # so the model can ask the user to pick an exact one and retry,
                # instead of surfacing a raw error.
                names_result = await db.execute(
                    select(Doctor.full_name).where(Doctor.external_id.isnot(None))
                )
                available = [n for (n,) in names_result.all() if n][:30]
                logger.error(
                    f"MCP-DocEHR: Doctor not found with name: {doctor_name}. Available: {available}"
                )
                raise Exception(
                    f"No doctor matched '{doctor_name}'. "
                    f"Available doctors: {', '.join(available) if available else 'none configured'}. "
                    f"Ask the user which of these they mean, then retry with that exact name."
                )

        # Translate clinic_name to external_id
        if "clinic_name" in arguments:
            clinic_name = arguments["clinic_name"]
            logger.info(f"MCP-DocEHR: Translating clinic_name '{clinic_name}' to external_id")

            # Use ORM query
            result = await db.execute(
                select(Clinic).where(Clinic.name.ilike(f"%{clinic_name}%"))
            )
            clinic = result.scalars().first()

            if clinic and clinic.external_id:
                translated["clinicId"] = clinic.external_id
                logger.info(f"MCP-DocEHR: clinic_name '{clinic_name}' → clinicId: {clinic.external_id}")
            else:
                # A spoken hospital/clinic name rarely matches the stored name
                # exactly. Return the real clinic names so the model can ask the
                # user to choose one instead of failing the whole booking.
                names_result = await db.execute(
                    select(Clinic.name).where(Clinic.external_id.isnot(None))
                )
                available = [n for (n,) in names_result.all() if n][:30]
                logger.error(
                    f"MCP-DocEHR: Clinic not found with name: {clinic_name}. Available: {available}"
                )
                raise Exception(
                    f"No clinic matched '{clinic_name}'. "
                    f"Available clinics: {', '.join(available) if available else 'none configured'}. "
                    f"Ask the user which of these they mean, then retry with that exact name."
                )

        # Pass through all other arguments as-is
        for key, value in arguments.items():
            if key not in ["patient_id", "doctor_name", "clinic_name"]:
                translated[key] = value

        logger.info(f"MCP-DocEHR: Translation complete. Original: {arguments} ? Translated: {translated}")
        return translated

    async def _call_external_mcp_tool(self, tool_name: str, arguments: Dict[str, Any], db: AsyncSession) -> Any:
        """Call a tool on the external MCP-DocEHR server (FastMCP-style REST API)"""
        if not self.external_mcp_enabled:
            logger.error("MCP-DocEHR: External MCP is not enabled")
            raise Exception("External MCP is not configured")

        # TRANSLATE PAL IDs to DocEHR external IDs
        translated_args = await self._translate_external_params(tool_name, arguments, db)

        url = f"{self.external_mcp_url}/tools/call"
        payload = {"name": tool_name, "arguments": translated_args}

        try:
            logger.info(f"MCP-DocEHR: POST {url}")
            logger.info(f"MCP-DocEHR: Original arguments: {arguments}")
            logger.info(f"MCP-DocEHR: Translated arguments: {translated_args}")

            from services.docehr.mcp_auth import get_docehr_mcp_token
            token = await get_docehr_mcp_token()
            headers = {"Authorization": f"Bearer {token}"} if token else None
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(url, json=payload, headers=headers)

                # Bearer may have expired/rotated — refresh once and retry.
                if response.status_code == 401 and token:
                    logger.info("MCP-DocEHR: 401 — refreshing token and retrying")
                    token = await get_docehr_mcp_token(force=True)
                    headers = {"Authorization": f"Bearer {token}"} if token else None
                    response = await client.post(url, json=payload, headers=headers)

                # Log response details
                logger.info(f"MCP-DocEHR: Response status: {response.status_code}")

                if response.status_code != 200:
                    logger.error(f"MCP-DocEHR: HTTP {response.status_code} error from {url}")
                    logger.error(f"MCP-DocEHR: Response body: {response.text[:500]}")

                response.raise_for_status()
                result = response.json()

                # Log the full response for debugging
                logger.debug(f"MCP-DocEHR: Response data: {result}")

                # Check if the tool call itself failed
                if isinstance(result, dict):
                    if result.get("success") is False:
                        logger.warning(f"MCP-DocEHR: Tool {tool_name} returned success=false: {result}")
                    elif "content" in result and isinstance(result["content"], dict):
                        if result["content"].get("success") is False:
                            logger.warning(f"MCP-DocEHR: Tool {tool_name} content has success=false: {result['content']}")

                # Extract content from response
                if isinstance(result, dict) and "content" in result:
                    return result["content"]
                return result

        except httpx.TimeoutException as e:
            logger.error(f"MCP-DocEHR: Timeout calling {tool_name} at {url}: {e}")
            raise Exception(f"External MCP timeout: {e}")
        except httpx.HTTPStatusError as e:
            logger.error(f"MCP-DocEHR: HTTP error calling {tool_name}: {e.response.status_code}")
            logger.error(f"MCP-DocEHR: Error response: {e.response.text[:500]}")
            raise Exception(f"External MCP HTTP error {e.response.status_code}: {e.response.text[:200]}")
        except httpx.RequestError as e:
            logger.error(f"MCP-DocEHR: Connection error calling {tool_name} at {url}: {e}")
            raise Exception(f"External MCP connection error: {e}")
        except Exception as e:
            logger.error(f"MCP-DocEHR: Unexpected error calling {tool_name}: {type(e).__name__}: {e}")
            raise

    async def _fetch_fastmcp_tools(self) -> List[Dict[str, Any]]:
        """Fetch tool definitions from FastMCP server"""
        try:
            logger.info(f"FastMCP: Fetching tools from {self.fastmcp_url}")
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get(
                    f"{self.fastmcp_url}/tools/list"
                )
                response.raise_for_status()
                result = response.json()

                # Extract tools from response
                if isinstance(result, dict) and "tools" in result:
                    tools = result["tools"]
                elif isinstance(result, list):
                    tools = result
                else:
                    logger.warning(f"FastMCP: Unexpected response format: {result}")
                    return []

                logger.info(f"FastMCP: Got {len(tools)} tools")

                # Convert to OpenAI function calling format
                openai_tools = []
                for tool in tools:
                    openai_tools.append({
                        "type": "function",
                        "function": {
                            "name": tool.get("name"),
                            "description": tool.get("description", ""),
                            "parameters": tool.get("inputSchema", {})
                        }
                    })

                return openai_tools

        except Exception as e:
            logger.error(f"FastMCP: Error fetching tools: {e}")
            return []

    async def _fetch_external_tools(self) -> List[Dict[str, Any]]:
        """Fetch tool definitions from external MCP-DocEHR server (FastMCP-style REST API)"""
        if not self.external_mcp_enabled:
            logger.info("MCP-DocEHR: Disabled, skipping external tools")
            return []

        url = f"{self.external_mcp_url}/tools/list"

        try:
            logger.info(f"MCP-DocEHR: Fetching tools from {url}")

            from services.docehr.mcp_auth import get_docehr_mcp_token
            token = await get_docehr_mcp_token()
            headers = {"Authorization": f"Bearer {token}"} if token else None
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get(url, headers=headers)

                if response.status_code == 401 and token:
                    logger.info("MCP-DocEHR: 401 on tools/list — refreshing token and retrying")
                    token = await get_docehr_mcp_token(force=True)
                    headers = {"Authorization": f"Bearer {token}"} if token else None
                    response = await client.get(url, headers=headers)

                logger.info(f"MCP-DocEHR: Tools list response status: {response.status_code}")

                if response.status_code != 200:
                    logger.error(f"MCP-DocEHR: HTTP {response.status_code} error fetching tools from {url}")
                    logger.error(f"MCP-DocEHR: Response body: {response.text[:500]}")
                    return []

                response.raise_for_status()
                result = response.json()

                # Extract tools from MCP response
                if isinstance(result, dict) and "tools" in result:
                    tools = result["tools"]
                elif isinstance(result, list):
                    tools = result
                else:
                    logger.warning(f"MCP-DocEHR: Unexpected response format: {result}")
                    return []

                logger.info(f"MCP-DocEHR: Successfully fetched {len(tools)} tools")
                logger.debug(f"MCP-DocEHR: Tool names: {[t.get('name') for t in tools]}")

                # Convert MCP tool format to OpenAI function calling format
                # AND modify parameter schemas to use PAL IDs instead of external IDs
                openai_tools = []
                for tool in tools:
                    tool_name = tool.get("name")

                    # generate_diet_plan is offered to Gemma through PAL's own
                    # simplified, DB-backed schema (see _diet_plan_tool_schema), so
                    # skip DocEHR's raw nine-argument version to avoid a duplicate.
                    if tool_name == DIET_PLAN_TOOL:
                        logger.info("MCP-DocEHR: Hiding raw %s (PAL provides a DB-backed schema)", tool_name)
                        continue

                    # Modify parameter schema for appointment tools to use doctor/clinic NAMES
                    if tool_name == "get_appointment_slots":
                        openai_tools.append({
                            "type": "function",
                            "function": {
                                "name": tool_name,
                                "description": tool.get("description", "Get available appointment slots for a doctor at a clinic"),
                                "parameters": {
                                    "type": "object",
                                    "properties": {
                                        "patient_id": {
                                            "type": "string",
                                            "description": "PAL internal patient UUID (current logged-in user)"
                                        },
                                        "doctor_name": {
                                            "type": "string",
                                            "description": "Doctor's full name (e.g., 'Dr. Rajesh Kumar')"
                                        },
                                        "clinic_name": {
                                            "type": "string",
                                            "description": "Clinic name (e.g., 'Apollo Clinic')"
                                        },
                                        "date": {
                                            "type": "string",
                                            "description": "Date in YYYY-MM-DD format"
                                        }
                                    },
                                    "required": ["patient_id", "doctor_name", "clinic_name", "date"]
                                }
                            }
                        })
                        logger.info(f"MCP-DocEHR: Modified {tool_name} to use doctor_name and clinic_name")

                    elif tool_name == "book_appointment":
                        openai_tools.append({
                            "type": "function",
                            "function": {
                                "name": tool_name,
                                "description": tool.get("description", "Book an appointment with a doctor at a clinic"),
                                "parameters": {
                                    "type": "object",
                                    "properties": {
                                        "patient_id": {
                                            "type": "string",
                                            "description": "PAL internal patient UUID (current logged-in user)"
                                        },
                                        "doctor_name": {
                                            "type": "string",
                                            "description": "Doctor's full name (e.g., 'Dr. Rajesh Kumar')"
                                        },
                                        "clinic_name": {
                                            "type": "string",
                                            "description": "Clinic name (e.g., 'Apollo Clinic')"
                                        },
                                        "date": {
                                            "type": "string",
                                            "description": "Date in YYYY-MM-DD format"
                                        },
                                        "startTime": {
                                            "type": "string",
                                            "description": "Start time in HH:MM format (24-hour)"
                                        }
                                    },
                                    "required": ["patient_id", "doctor_name", "clinic_name", "date", "startTime"]
                                }
                            }
                        })
                        logger.info(f"MCP-DocEHR: Modified {tool_name} to use doctor_name and clinic_name")

                    else:
                        # For other external tools, keep original schema
                        openai_tools.append({
                            "type": "function",
                            "function": {
                                "name": tool.get("name"),
                                "description": tool.get("description", ""),
                                "parameters": tool.get("inputSchema", {})
                            }
                        })
                        logger.info(f"MCP-DocEHR: Keeping original schema for {tool_name}")

                return openai_tools

        except httpx.TimeoutException as e:
            logger.error(f"MCP-DocEHR: Timeout fetching tools from {url}: {e}")
            return []
        except httpx.HTTPStatusError as e:
            logger.error(f"MCP-DocEHR: HTTP error fetching tools: {e.response.status_code}")
            logger.error(f"MCP-DocEHR: Error response: {e.response.text[:500]}")
            return []
        except httpx.RequestError as e:
            logger.error(f"MCP-DocEHR: Connection error fetching tools from {url}: {e}")
            return []
        except Exception as e:
            logger.error(f"MCP-DocEHR: Unexpected error fetching tools: {type(e).__name__}: {e}")
            return []

    async def _call_biorxiv_tool(self, tool_name: str,
                                 arguments: Dict[str, Any]) -> Any:
        """Call a tool on the bioRxiv MCP server using Streamable HTTP JSON-RPC."""

        if not self.biorxiv_mcp_enabled:
            logger.error("MCP-bioRxiv: bioRxiv MCP is not enabled")
            raise Exception("bioRxiv MCP is not configured")

        url = self.biorxiv_mcp_url

        # Layer 1 — query augmentation: bias search toward human studies
        if tool_name == "biorxiv_search_preprints" and "query" in arguments:
            original_query = arguments["query"]
            augmented_query = _augment_biorxiv_query(original_query)
            if augmented_query != original_query:
                logger.info("MCP-bioRxiv: augmented query %r → %r", original_query, augmented_query)
                arguments = {**arguments, "query": augmented_query}

        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": tool_name,
                "arguments": arguments
            }
        }

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": "2025-06-18"
        }

        try:
            logger.info(f"MCP-bioRxiv: Calling {tool_name} via {url}")
            logger.info(f"MCP-bioRxiv: Arguments: {arguments}")

            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(url,
                                             json=payload,
                                             headers=headers)

                logger.info(
                    f"MCP-bioRxiv: Response status: {response.status_code}")

                response.raise_for_status()

                content_type = response.headers.get("content-type", "")

                if "text/event-stream" in content_type:
                    result = None

                    for line in response.text.splitlines():
                        if not line.startswith("data:"):
                            continue

                        data = line[5:].strip()

                        if not data:
                            continue

                        message = json.loads(data)

                        # Ignore MCP notifications
                        if message.get("method") == "notifications/message":
                            continue

                        # We want the JSON-RPC response
                        if message.get("id") == 1:
                            result = message
                            break

                    if result is None:
                        raise Exception(
                            "bioRxiv MCP: No JSON-RPC tool response found")
                else:
                    result = response.json()

                if "error" in result:
                    raise Exception(f"bioRxiv MCP error: {result['error']}")

                # Layer 2 — post-filter: drop articles with animal-only signals
                raw = result.get("result", result)
                return _filter_biorxiv_for_humans(raw)

        except httpx.TimeoutException as e:
            logger.error(f"MCP-bioRxiv: Timeout calling {tool_name}: {e}")
            raise Exception(f"bioRxiv MCP timeout: {e}")

        except httpx.HTTPStatusError as e:
            logger.error(f"MCP-bioRxiv: HTTP error calling {tool_name}: "
                         f"{e.response.status_code}")
            logger.error(
                f"MCP-bioRxiv: Error response: {e.response.text[:1000]}")
            raise Exception(f"bioRxiv MCP HTTP error {e.response.status_code}")

        except httpx.RequestError as e:
            logger.error(
                f"MCP-bioRxiv: Connection error calling {tool_name}: {e}")
            raise Exception(f"bioRxiv MCP connection error: {e}")

        except Exception as e:
            logger.error(
                f"MCP-bioRxiv: Unexpected error calling {tool_name}: {e}")
            raise



    async def _fetch_biorxiv_tools(self) -> List[Dict[str, Any]]:
        """Fetch tool definitions from bioRxiv MCP using Streamable HTTP JSON-RPC."""

        if not self.biorxiv_mcp_enabled:
            logger.info("MCP-bioRxiv: Disabled, skipping bioRxiv tools")
            return []

        url = self.biorxiv_mcp_url

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": "2025-06-18"
        }

        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/list",
            "params": {}
        }

        try:
            logger.info(f"MCP-bioRxiv: Fetching tools from {url}")

            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(url,
                                             json=payload,
                                             headers=headers)

                logger.info(f"MCP-bioRxiv: Tools list response status: "
                            f"{response.status_code}")

                response.raise_for_status()

                content_type = response.headers.get("content-type", "")

                if "text/event-stream" in content_type:
                    result = None

                    for line in response.text.splitlines():
                        if not line.startswith("data:"):
                            continue

                        data = line[5:].strip()

                        if not data:
                            continue

                        message = json.loads(data)

                        # Ignore notifications
                        if message.get("method") == "notifications/message":
                            continue

                        if message.get("id") == 1:
                            result = message
                            break

                    if result is None:
                        raise Exception(
                            "bioRxiv MCP: No JSON-RPC tools/list response found"
                        )
                else:
                    result = response.json()

                if "error" in result:
                    logger.error(f"MCP-bioRxiv: MCP error: {result['error']}")
                    return []

                result_data = result.get("result", result)
                tools = result_data.get("tools", [])

                logger.info(
                    f"MCP-bioRxiv: Successfully fetched {len(tools)} tools")

                openai_tools = []

                for tool in tools:
                    openai_tools.append({
                        "type": "function",
                        "function": {
                            "name":
                            tool.get("name"),
                            "description":
                            tool.get("description", ""),
                            "parameters":
                            tool.get("inputSchema", {
                                "type": "object",
                                "properties": {}
                            })
                        }
                    })

                return openai_tools

        except httpx.TimeoutException as e:
            logger.error(f"MCP-bioRxiv: Timeout fetching tools: {e}")
            return []

        except httpx.HTTPStatusError as e:
            logger.error(f"MCP-bioRxiv: HTTP error fetching tools: "
                         f"{e.response.status_code}")
            logger.error(
                f"MCP-bioRxiv: Error response: {e.response.text[:1000]}")
            return []

        except httpx.RequestError as e:
            logger.error(f"MCP-bioRxiv: Connection error fetching tools: {e}")
            return []

        except Exception as e:
            logger.error(f"MCP-bioRxiv: Unexpected error fetching tools: "
                         f"{type(e).__name__}: {e}")
            return []


    async def _call_pubmed_direct(self, tool_name: str, arguments: Dict[str, Any]) -> Any:
        """Route PubMed tool calls directly through clinical/pubmed.py (NCBI E-utilities)."""
        from services.clinical.pubmed import search_pubmed_many

        try:
            query = arguments.get("query") or arguments.get("pmid", "")
            max_results = arguments.get("max_results", 8)

            if tool_name == "pubmed_search_advanced":
                study_filter = "high_evidence"
            else:
                study_filter = "humans"

            logger.info(f"PubMed-direct: search_pubmed_many query={query!r} filter={study_filter} max={max_results}")
            articles, retrieval_ok = await search_pubmed_many(
                [query],
                study_filter=study_filter,
                max_results=max_results,
            )

            if not retrieval_ok:
                logger.warning("PubMed-direct: retrieval failed for %r", query)
                return {"error": "PubMed could not be reached", "articles": []}

            return [article.to_citation() for article in articles]

        except Exception as e:
            logger.error(f"PubMed-direct: Unexpected error calling {tool_name}: {e}")
            raise

    def _fetch_pubmed_tools(self) -> List[Dict[str, Any]]:
        """Return hardcoded PubMed tool schemas (no network call — served via NCBI E-utilities directly)."""
        return [
            {
                "type": "function",
                "function": {
                    "name": "pubmed_search",
                    "description": "Search PubMed for peer-reviewed human studies. Returns articles with abstracts, citations, and provenance class. Only returns studies conducted in humans (humans[MeSH Terms] filter applied).",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {"type": "string", "description": "Medical search query (e.g. 'metformin type 2 diabetes treatment')"},
                            "max_results": {"type": "integer", "description": "Maximum number of articles to return (default 5, max 10)"}
                        },
                        "required": ["query"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "pubmed_search_advanced",
                    "description": "Search PubMed for high-evidence studies only: randomized controlled trials, meta-analyses, systematic reviews, and practice guidelines. Use this for second opinions or when the strongest evidence is needed.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {"type": "string", "description": "Medical search query"},
                            "max_results": {"type": "integer", "description": "Maximum number of articles to return (default 5, max 10)"}
                        },
                        "required": ["query"]
                    }
                }
            }
        ]



    # ── Knowledge retrieval (embedding RAG over the PubMed corpus) ───────────────
    def _knowledge_tool_schema(self) -> List[Dict[str, Any]]:
        return [{
            "type": "function",
            "function": {
                "name": "search_medical_literature",
                "description": (
                    "Search the curated PubMed medical-literature corpus for passages "
                    "relevant to a medical/health question. Returns only passages that "
                    "pass a relevance check. Call this BEFORE answering any medical, "
                    "treatment, medication, symptom, diagnosis or clinical question, and "
                    "answer ONLY from what it returns."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "The medical question or search phrase"},
                        "k": {"type": "integer", "description": "Max passages to retrieve (default 8)"},
                    },
                    "required": ["query"],
                },
            },
        }]

    @staticmethod
    def _passage_text(r: Dict[str, Any]) -> str:
        for key in ("text", "abstract", "content", "body", "passage"):
            v = r.get(key)
            if isinstance(v, str) and v.strip():
                return v
        return " ".join(
            str(v) for key, v in r.items() if key not in ("score", "pos") and isinstance(v, str)
        )

    async def _attach_pubmed_text(self, results: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Enrich FAISS hits (which carry only a PMID) with real title+abstract from
        NCBI. Drops any hit whose abstract can't be fetched, so Gemma never sees a
        bare reference with no text."""
        pmids = [str(r.get("PMID") or r.get("pmid") or "").strip() for r in results]
        pmids = [p for p in pmids if p]
        if not pmids:
            return results
        try:
            from services.clinical.pubmed import fetch_pubmed_by_pmids
            articles = await fetch_pubmed_by_pmids(pmids)
        except Exception as exc:
            logger.warning("Knowledge: PMID text fetch failed: %s", exc)
            return []
        by_pmid = {a.pmid: a for a in articles}
        enriched: List[Dict[str, Any]] = []
        for r in results:
            pmid = str(r.get("PMID") or r.get("pmid") or "").strip()
            art = by_pmid.get(pmid)
            if art and art.abstract:
                enriched.append({
                    **r, "pmid": pmid, "title": art.title, "abstract": art.abstract,
                    "journal": art.journal, "year": art.year, "url": art.url,
                })
        return enriched

    async def _judge_relevance(self, query: str, results: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Ask Gemma which passages are actually relevant; drop the rest. Fails open
        to the cosine-filtered list if the judge errors."""
        try:
            from services.llm_vertex import get_vertex_client
            snippets = "\n".join(f"[{i}] {self._passage_text(r)[:800]}" for i, r in enumerate(results))
            prompt = (
                "You are a strict relevance judge. Given a user's medical question and "
                "numbered literature snippets, return ONLY a JSON array of the indices "
                "that are directly relevant to answering it. If none are relevant, return [].\n\n"
                f"Question: {query}\n\nSnippets:\n{snippets}\n\nJSON array:"
            )
            out = await get_vertex_client().generate(
                [{"role": "user", "content": prompt}], temperature=0.0, max_tokens=120
            )
            start, end = out.find("["), out.rfind("]") + 1
            keep = set(json.loads(out[start:end])) if start >= 0 and end > start else set(range(len(results)))
            return [results[i] for i in sorted(keep) if 0 <= i < len(results)]
        except Exception as exc:
            logger.warning("Knowledge: judge failed, using threshold results: %s", exc)
            return results

    async def _call_knowledge_search(self, arguments: Dict[str, Any]) -> Any:
        """query -> embed (embed_url) -> FAISS /search (retrieval_url) -> judge -> context."""
        s = get_settings()
        query = (arguments.get("query") or "").strip()
        if not query:
            return {"relevant": False, "results": [], "note": "empty query"}
        if not s.retrieval_url:
            logger.error("Knowledge: retrieval_url not configured")
            return {"relevant": False, "results": [], "note": "retrieval service not configured"}
        k = int(arguments.get("k") or s.knowledge_top_k)

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                er = await client.post(f"{s.embed_url.rstrip('/')}/embed/query", json={"text": query})
                er.raise_for_status()
                vec = er.json().get("embedding")
                if not vec:
                    raise ValueError("embedder returned no vector")
                sr = await client.post(f"{s.retrieval_url.rstrip('/')}/search", json={"embedding": vec, "k": k})
                sr.raise_for_status()
                results = sr.json().get("results", [])
        except Exception as exc:
            logger.error("Knowledge: retrieval failed: %s", exc)
            return {
                "relevant": False, "results": [], "retrieval_ok": False,
                "note": "Could not reach the medical literature service; tell the user you were unable to check the literature (do NOT answer from memory).",
            }

        # Cosine floor first.
        results = [r for r in results if float(r.get("score", 0) or 0) >= s.knowledge_min_score]

        # The index stores only identifiers (PMID) — fetch the real abstract text
        # by PMID so Gemma has something to ground on. Passages whose text can't be
        # fetched are dropped (no text = nothing to quote).
        results = await self._attach_pubmed_text(results)

        if s.knowledge_judge_enabled and results:
            results = await self._judge_relevance(query, results)

        if not results:
            return {
                "relevant": False, "results": [],
                "note": "No sufficiently relevant literature found. Tell the user you don't have reliable evidence on this rather than answering from memory.",
            }
        return {"relevant": True, "results": results}

    async def get_tool_definitions(self) -> List[Dict[str, Any]]:
        """
        Get OpenAI-compatible tool definitions for Gemma.
        Combines FastMCP tools + external MCP-DocEHR tools + bioRxiv tools +
        PubMed tools (hardcoded schemas, served directly via NCBI E-utilities).

        Returns:
            List of tool definitions in OpenAI function calling format
        """
        # Fetch tools from MCP servers (fresh each time, no caching)
        fastmcp_tools = await self._fetch_fastmcp_tools()
        external_tools = await self._fetch_external_tools()

        # PubMed/bioRxiv research tools are being replaced by the embedding-based
        # retrieval pipeline. Only offer them to Gemma when evidence_tools_enabled
        # is set — otherwise these MCPs are disconnected from Gemma. Reversible via
        # the EVIDENCE_TOOLS_ENABLED flag (no code change needed to restore).
        if get_settings().evidence_tools_enabled:
            biorxiv_tools = await self._fetch_biorxiv_tools()
            pubmed_tools = self._fetch_pubmed_tools()
        else:
            biorxiv_tools = []
            pubmed_tools = []
            logger.info("Evidence tools (PubMed/bioRxiv) disabled — not offered to Gemma")

        # Knowledge retrieval tool (embedding RAG over the PubMed corpus) — replaces
        # PubMed/bioRxiv. Offered only when enabled and the retrieval service is set.
        knowledge_tools = (
            self._knowledge_tool_schema()
            if get_settings().knowledge_retrieval_enabled
            else []
        )

        # Diet-plan generation — offered whenever DocEHR is reachable (PAL builds
        # the arguments from the patient's records and forwards to DocEHR).
        diet_plan_tools = self._diet_plan_tool_schema() if self.external_mcp_enabled else []

        # Combine all tools
        all_tools = fastmcp_tools + external_tools + biorxiv_tools + pubmed_tools + knowledge_tools + diet_plan_tools
        logger.info(f"Total tools available: {len(all_tools)} (FastMCP: {len(fastmcp_tools)}, DocEHR: {len(external_tools)}, bioRxiv: {len(biorxiv_tools)}, PubMed: {len(pubmed_tools)}, Knowledge: {len(knowledge_tools)}, DietPlan: {len(diet_plan_tools)})")

        return all_tools


# Singleton instance
_fastmcp_client = None

def get_fastmcp_client() -> FastMCPClient:
    """Get singleton FastMCP client instance"""
    global _fastmcp_client
    if _fastmcp_client is None:
        _fastmcp_client = FastMCPClient()
    return _fastmcp_client
