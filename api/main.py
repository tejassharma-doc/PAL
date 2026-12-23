"""PAL API — main FastAPI application."""
import logging
import os
from contextlib import asynccontextmanager

# Surface application INFO logs (tool calls, retrieval, etc.) — without this the
# app's loggers default to WARNING and only uvicorn access logs show.
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from config import get_settings
from database import init_db
from routers import auth, auth_v2, auth_new, records, search, conversations, admin, follow_up, upload, appointment, analytics, credits, medical_doc, user_profile, patients, visits, lab_tests, prescriptions, hermes_chat
from routers import phone_auth


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()

    # Vectorize.io Hindsight — start embedded server when enabled
    s = get_settings()
    _hindsight_started = False
    if s.hindsight_enabled:
        from services.hindsight.vectorize_hindsight import start as hindsight_start
        _hindsight_started = hindsight_start(
            llm_provider=s.hindsight_llm_provider,
            llm_model=s.hindsight_llm_model,
            llm_api_key=s.effective_hindsight_key(),
            llm_api_base=s.hindsight_api_base,
        )

    # ── Realtime chat: start the WS ConnectionManager ────────────────────────
    # ADDITIVE. manager.startup() already swallows Redis failures and falls
    # back to single-pod mode; the extra try/except here guarantees a chat
    # problem can never stop the API from booting.
    _chat_started = False
    if s.chat_enabled:
        try:
            from services.chat.manager import manager as chat_manager
            await chat_manager.startup()
            _chat_started = True
        except Exception as exc:  # noqa: BLE001
            import logging
            logging.getLogger(__name__).error("chat: startup failed, continuing: %s", exc)

    yield

    if _chat_started:
        try:
            from services.chat.manager import manager as chat_manager
            await chat_manager.shutdown()
        except Exception:  # noqa: BLE001
            pass

    if _hindsight_started:
        from services.hindsight.vectorize_hindsight import stop as hindsight_stop
        hindsight_stop()


settings = get_settings()

# --- Silence uvicorn access logs for health-check probes (/health, /healthz) ---
class _HealthLogFilter(logging.Filter):
    """Drop uvicorn access-log lines for container/LB health checks."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if args and len(args) >= 3:
            path = str(args[2]).split("?", 1)[0].rstrip("/")
            return not (path.endswith("/health") or path.endswith("/healthz"))
        return "/health" not in record.getMessage()


logging.getLogger("uvicorn.access").addFilter(_HealthLogFilter())
# -----------------------------------------------------------------------------

app = FastAPI(
    title="PAL API",
    description="Patient-owned health record + Universal Health Search",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:3003"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)  # Legacy auth endpoints
app.include_router(auth_v2.router, prefix="/v2")  # Auth with sessions (old signup removed)
app.include_router(auth_new.router, prefix="/v3")  # New signup/login with users+patients
app.include_router(phone_auth.router)  # Phone OTP login (/phone/auth/request, /phone/auth/verify)
from routers import subscription as subscription_router
app.include_router(subscription_router.router)  # /subscription/status, /create, /webhook
app.include_router(user_profile.router)  # User profile and credits
app.include_router(patients.router)  # Patient CRUD
app.include_router(records.router)
app.include_router(visits.router)  # Visits with clinical outputs
from routers import nutrition as nutrition_router
app.include_router(nutrition_router.router)  # /nutrition/patient/{id} — iNutriMon plan
from routers import translations as translations_router
app.include_router(translations_router.router)  # /translations/* — regional language content
app.include_router(lab_tests.router)  # Lab tests and results
app.include_router(prescriptions.router)  # Prescriptions with SOAP notes
app.include_router(hermes_chat.router)  # Hermes AI chat with MCP + Vertex AI
app.include_router(upload.router)
app.include_router(search.router)
app.include_router(conversations.router)
app.include_router(admin.router)
app.include_router(follow_up.router)
app.include_router(appointment.router)
app.include_router(analytics.router)
app.include_router(credits.router)
app.include_router(medical_doc.router)

# ── Voice chat: appointment-booking agent (ADDITIVE) ─────────────────────────
# Separate from the Hermes "ask" chat above. Importing this router pulls in the
# Sarvam STT/TTS client, so the mount is guarded: any import/config problem there
# must never stop the API from booting. The web client reaches it at
# /api/voice-chat/* and nginx strips /api → the router's /voice-chat prefix.
try:
    from routers import voice_chat
    app.include_router(voice_chat.router)  # /voice-chat/sessions, /voice-chat/ws/{id}
except Exception as exc:  # noqa: BLE001
    import logging
    logging.getLogger(__name__).error("voice-chat: mount failed, continuing: %s", exc)

# ── Realtime chat + Family Plan (ADDITIVE) ───────────────────────────────────
# Mounted last so they can never shadow an existing route, and imported inside
# the flag check so that with CHAT_ENABLED=false / FAMILY_PLAN_ENABLED=false the
# modules are not even loaded. Verified free prefixes: /ws, /chat,
# /notifications, /family.
if settings.chat_enabled:
    from routers import chat as chat_rest, chat_ws, notifications as notifications_rest
    from routers import chat_realtime, chat_sse
    from services.chat.manager import effective_transport as _chat_transport

    # The native socket stays mounted so CHAT_TRANSPORT=native is a working
    # rollback with no code change. Under Centrifugo nothing connects to it.
    app.include_router(chat_ws.router)             # WS  /ws/chat
    app.include_router(chat_rest.router)           # REST /chat/*
    app.include_router(chat_realtime.router)       # REST /chat/realtime/*
    # SSE /chat/stream — realtime over plain HTTP, so it survives the proxies
    # and uvicorn builds where a WebSocket upgrade silently 404s. See
    # routers/chat_sse.py for why that failure mode is the one that matters.
    #
    # Gated on the SAME flag that keeps the Redis bus alive. Mounting the route
    # while the bus is off would be worse than not mounting it: the stream
    # would connect, look healthy, and deliver only the messages that happened
    # to be sent by the same pod — intermittent, load-balancer-dependent loss
    # with nothing in any log. Off means off; the client then falls cleanly
    # through to polling.
    if settings.chat_sse_enabled:
        app.include_router(chat_sse.router)        # SSE  /chat/stream
    app.include_router(notifications_rest.router)  # REST /notifications/*

if settings.family_plan_enabled:
    from routers import family as family_router

    app.include_router(family_router.router)       # REST /family/*

# ── Medication reminders (Celery + Flower) (ADDITIVE) ─────────────────────────
# Guarded import + flag: with MEDICATION_REMINDER_ENABLED=false the routes are not
# mounted, and any import problem here must never stop the API from booting. The
# Celery worker/beat/flower run as separate services (see docker-compose.prod.yml).
if settings.medication_reminder_enabled:
    try:
        from routers import medications as medications_router
        app.include_router(medications_router.router)   # REST /medications/*
    except Exception as exc:  # noqa: BLE001
        import logging
        logging.getLogger(__name__).error("medications: mount failed, continuing: %s", exc)


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "app": settings.app_name,
        "flags": {
            "deployment_mode": settings.deployment_mode,
            "multi_user": settings.multi_user,
            "universal_search": settings.universal_search,
            "admin_dashboard": settings.admin_dashboard,
            "chat": settings.chat_enabled,
            "chat_transport": _chat_transport() if settings.chat_enabled else None,
            "family_plan": settings.family_plan_enabled,
            "medication_reminder": settings.medication_reminder_enabled,
        },
    }
