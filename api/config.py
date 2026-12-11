from functools import lru_cache
from pydantic_settings import BaseSettings
from typing import Literal


def _swap_redis_db(base: str, db: int) -> str:
    """Return `base` with its trailing /<db> replaced by /<db>. Mirrors the chat
    manager's `_chat_redis_url` so Celery reuses the same Redis on its own DB."""
    base = base or "redis://localhost:6379/0"
    head, sep, tail = base.rpartition("/")
    if sep and tail.isdigit():
        return f"{head}/{db}"
    return f"{base.rstrip('/')}/{db}"


class Settings(BaseSettings):
    # Database
    
    database_url: str = "postgresql+asyncpg://pal:pal_secret@localhost:5432/pal"
    redis_url: str = "redis://localhost:6379/0"

    # Feature flags — defaults reproduce single-user OwnChart behavior exactly
    deployment_mode: Literal["self_hosted", "institutional"] = "self_hosted"
    ai_key_mode: Literal["byo", "operator"] = "byo"
    multi_user: bool = False
    family_relationships: bool = False
    admin_dashboard: bool = False
    universal_search: bool = False

    # AI provider (BYO — never logged)
    anthropic_api_key: str = ""

    # Operator AI key (institutional — write-only, never returned or logged)
    operator_anthropic_api_key: str = ""
    operator_ai_provider: Literal["anthropic", "bedrock"] = "anthropic"
    operator_bedrock_region: str = "ap-south-1"

    # Security
    # No baked default — must be supplied via the env file. When REQUIRE_ENV is on
    # (staging/prod), a blank value fails fast at startup (see validate_required()).
    secret_key: str = ""
    access_token_expire_minutes: int = 60
    refresh_token_expire_days: int = 30
    algorithm: str = "HS256"

    # ── PAL MCP (FastMCP) service auth ─────────────────────────────────────────
    # The FastMCP tool server holds PHI and must never be called
    # unauthenticated. On a PAL-MCP-related call the API mints a short-lived JWT,
    # scoped to the caller's OWN patient ids, and the MCP verifies signature +
    # expiry + patient scope before running any tool. Signed with `secret_key`
    # (the MCP is given the same secret via env), so no new key to manage.
    mcp_jwt_ttl: int = 120           # seconds — a chat turn's tool calls finish well inside this
    mcp_jwt_aud: str = "pal-mcp"     # audience the MCP requires
    mcp_jwt_typ: str = "mcp-access"  # token type the MCP requires
    mcp_auth_required: bool = True   # set false ONLY for a temporary rollback

    # App
    app_name: str = "PAL"
    environment: Literal["development", "production"] = "development"
    debug: bool = True

    # ── Strict env enforcement (parity: prod = replica of staging) ─────────────
    # When true, secrets / connection strings / environment-specific endpoints MUST
    # come from the env file — a blank value fails fast at startup instead of
    # silently using a dev fallback. Set REQUIRE_ENV=true in BOTH .env.staging and
    # .env.production; leave it false (default) for local dev. See validate_required().
    require_env: bool = False

    # Semantic cache — embedding model for query similarity lookup
    # all-MiniLM-L6-v2 (22 MB, English); paraphrase-multilingual-MiniLM-L12-v2 (470 MB, 100+ langs)
    semantic_cache_model: str = "paraphrase-multilingual-MiniLM-L12-v2"

    # Vectorize.io Hindsight — optional enhanced memory (semantic+BM25+graph+temporal)
    hindsight_enabled: bool = False
    hindsight_llm_provider: str = "anthropic"
    hindsight_llm_model: str = "claude-haiku-4-5-20251001"
    hindsight_llm_api_key: str = ""  # falls back to anthropic_api_key when empty
    hindsight_api_base: str = ""  # for OpenAI-compatible endpoints (e.g. LiteLLM)

    # DocEHR integration
    # Priority: docehr_mcp_url (A2A via MCP) > docehr_url (REST) > stub
    # Defaults baked to the vaide staging MCP so booking works on a plain push;
    # override any of these via .env.production if the endpoint/creds change.
    docehr_enabled: bool = True
    docehr_url: str = ""       # e.g. http://docehr.internal  (REST)
    docehr_mcp_url: str = ""   # MCP base; serves /tools/list, /tools/call — set per env (stage vs mcp-prod.vaide.health)
    # DocEHR MCP requires OAuth2 client-credentials: we fetch a bearer token
    # once and send it on every MCP call. Leave the secret blank to disable auth
    # (calls go out unauthenticated, as before).
    docehr_mcp_client_id: str = "pal"
    docehr_mcp_client_secret: str = ""   # no baked secret — supply via env file
    # Blank => derive "{scheme}://{host}/oauth/token" from docehr_mcp_url (works for stage).
    docehr_mcp_token_url: str = ""

    # ── Research-evidence tools (PubMed + bioRxiv) ─────────────────────────────
    # Being replaced by the embedding-based retrieval pipeline. When False, the
    # PubMed/bioRxiv tools are NOT offered to Gemma and the evidence agent is
    # skipped — i.e. these MCPs are disconnected from Gemma. Set True
    # (EVIDENCE_TOOLS_ENABLED=true) to restore the previous PubMed/bioRxiv flow.
    evidence_tools_enabled: bool = False

    # ── Knowledge retrieval (embedding RAG over the 8.6M PubMed corpus) ─────────
    # Replaces PubMed/bioRxiv. When enabled, Gemma gets a `search_medical_literature`
    # tool: query -> embed (embed_url) -> FAISS search (retrieval_url) -> relevance
    # judge -> grounded context. Off by default until both services are reachable.
    knowledge_retrieval_enabled: bool = False
    embed_url: str = "http://pal-embed:8080"   # embeddinggemma-300m query embedder (APP07)
    retrieval_url: str = ""                      # APP05 FAISS service, e.g. http://10.0.0.5:8090
    knowledge_top_k: int = 8
    knowledge_min_score: float = 0.35            # cosine floor before the judge
    knowledge_judge_enabled: bool = True         # LLM relevance judge on the hits

    # ── Subscriptions (Razorpay recurring) ─────────────────────────────────────
    # When subscription_enabled is false, login is NOT gated (has_subscription is
    # reported true) so the app behaves as before — flip it on once Razorpay is set.
    subscription_enabled: bool = False
    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_plan_id: str = ""            # default/fallback Razorpay plan id
    razorpay_plan_individual: str = ""    # Individual tier plan id
    razorpay_plan_family: str = ""        # Family tier plan id
    razorpay_webhook_secret: str = ""
    razorpay_api_base: str = "https://api.razorpay.com/v1"
    # Where the app redirects an unsubscribed user after OTP.
    pricing_url: str = "https://palcare.life/pricing"

    # ── SMS OTP delivery (Exotel, DLT-registered) ──────────────────────────────
    # When enabled and configured, login OTPs are sent over SMS via Exotel. In
    # development+debug the OTP is still returned as dev_otp and SMS is skipped.
    # SMS creds carry no baked defaults — supply all of them via the env file.
    # With REQUIRE_ENV on, if exotel_enabled is true these must be non-blank.
    exotel_enabled: bool = True
    exotel_sid: str = ""
    exotel_api_key: str = ""
    exotel_api_token: str = ""
    exotel_api_base: str = "https://api.exotel.com"   # Singapore cluster (universal; not a secret)
    exotel_sms_sender: str = ""                        # DLT-approved header / sender id
    exotel_dlt_entity_id: str = ""
    exotel_dlt_template_id: str = ""

    # ── OTP dev/test bypass ─────────────────────────────────────────────────────
    # For development/testing: use a fixed code (and skip SMS) so you can log into
    # dummy accounts. `otp_test_numbers` is a comma-separated list of 10-digit
    # numbers that get the fixed code — real numbers still get real SMS (safe on a
    # shared server). `otp_test_mode=true` applies the fixed code to ALL numbers —
    # dev only; NEVER enable on a public deployment.
    # otp_test_mode=True => EVERY number logs in with the fixed code (000000) and no
    # SMS is sent. Dev/testing only. Set False to go back to the real Exotel OTP.
    otp_test_mode: bool = True
    otp_test_code: str = "000000"
    otp_test_numbers: str = ""

    # Document upload
    upload_dir: str = "./uploads"

    # Analytics + attribution
    analytics_enabled: bool = True

    # LLM credit rate limiting
    llm_rate_limit_enabled: bool = False   # set True when ready to enforce
    llm_free_credits_per_day: int = 20
    llm_buy_credits_url: str = "https://pal.health/buy-credits"
    # Pilot voucher codes: comma-separated CODE:PACK pairs
    # e.g. "ABC123:starter,XYZ789:power"
    voucher_codes: str = ""

    # Medical Data Toolkit (MDT) — Google Health FHIR extraction
    # Run MDT via Docker: docker run -p 8080:8080 gcr.io/cloud-medical-data-toolkit/mdt:latest
    mdt_enabled: bool = False
    mdt_url: str = "http://localhost:8080"
    # Gemini API key for MDT extraction (uses Gemini Flash for better accuracy)
    gemini_api_key: str = ""
    mdt_model: str = "gemini-2.5-flash"

    # ── Realtime chat (from realtime-chat-kit) ───────────────────────────────
    # ADDITIVE ONLY. Every field has a default, so an existing .env keeps
    # working untouched. Set CHAT_ENABLED=false to unmount the chat routers
    # and restore the pre-integration route table exactly.
    chat_enabled: bool = True
    # Blank => reuse `redis_url` on logical DB 2, so chat pub/sub can never
    # collide with the credit cache or the semantic cache. No new infra.
    chat_redis_url: str = ""
    chat_max_message_length: int = 4000
    chat_ws_heartbeat: int = 25          # seconds; server times out at 2x
    chat_rate_limit_per_min: int = 60

    # ── Centrifugo (high-concurrency transport, 1M+ sockets) ─────────────────
    # 'centrifugo' | 'native'. 'centrifugo' only takes effect once the three
    # settings below are all populated; otherwise the app logs a warning and
    # keeps using the native /ws/chat socket, so flipping this on a host where
    # Centrifugo is not running yet cannot break chat.
    chat_transport: str = "centrifugo"
    # Server-Sent Events: the transport that works without any infrastructure.
    # Kept ON even when CHAT_TRANSPORT=centrifugo, because SSE is exactly what
    # the browser falls back to when it cannot reach Centrifugo — and a
    # fallback that silently delivers nothing is worse than no fallback. The
    # cost is one extra Redis PUBLISH per message; turn it off only once
    # Centrifugo is proven reachable for every client.
    chat_sse_enabled: bool = True
    # A stream is closed and the client reconnected after this long, even when
    # nothing is wrong: authorisation is resolved when a stream OPENS, so the
    # only honest way to keep a long-lived stream authorised is to stop it
    # being long-lived. Reconnecting re-runs auth and re-resolves the rooms.
    chat_sse_max_age: int = 600
    # Between reconnects, re-check the cheap things (account still active, room
    # set unchanged) on this cadence.
    chat_sse_revalidate: int = 60
    # Heartbeat interval. This is not only about keeping proxies from closing
    # an idle connection: it is the ONLY thing that lets the browser tell a
    # quiet stream from a dead one, because a stream that a proxy has silently
    # stopped forwarding looks exactly like a conversation where nobody has
    # spoken. The client waits ~2 beats before declaring it dead, so this value
    # sets how long a silently-broken stream goes unnoticed.
    chat_sse_heartbeat: int = 10
    # Browser/mobile-facing WebSocket endpoint.
    centrifugo_url: str = "ws://localhost:8100/connection/websocket"
    # Server-to-server HTTP API base (never exposed to clients).
    centrifugo_api_url: str = "http://localhost:8100/api"
    centrifugo_api_key: str = ""
    centrifugo_token_hmac_secret: str = ""
    centrifugo_token_ttl: int = 60 * 30      # seconds; clients auto-refresh
    centrifugo_api_timeout: float = 5.0

    # ── Family Plan ──────────────────────────────────────────────────────────
    # Set FAMILY_PLAN_ENABLED=false to 404 the whole /family surface.
    # NOTE: deliberately distinct from the pre-existing `family_relationships`
    # flag above, which gates the older consent/relationship code paths and is
    # left completely untouched by this integration.
    family_plan_enabled: bool = True
    family_max_members: int = 6
    # A person may hold a seat in at most this many family plans. Three covers
    # the real caregiving shape — your own nuclear family, your parents, your
    # in-laws — while capping abuse (a "family plan" resold as a group chat).
    family_max_plans_per_user: int = 3
    family_invite_ttl_minutes: int = 60 * 24 * 7   # 7 days
    family_default_currency: str = "INR"
    # Payment links are generated server-side as <base>/<payment_request_id>.
    family_payment_link_base: str = "https://pal.health/pay"

    # ── Medication reminders (Celery + Flower) ────────────────────────────────
    # ADDITIVE. With MEDICATION_REMINDER_ENABLED=false the /medications routes are
    # not mounted and the Celery services simply have nothing to scan. The broker
    # and result backend reuse PAL's Redis on fresh logical DBs (/3 and /4) so
    # they can never collide with general cache (/0) or chat pub/sub (/2).
    medication_reminder_enabled: bool = False
    celery_broker_url: str = ""        # blank => reuse redis_url on logical DB 3
    celery_result_backend: str = ""    # blank => reuse redis_url on logical DB 4
    celery_timezone: str = "Asia/Kolkata"
    # Delay between the "take your medicine" reminder and the "did you take it?"
    # acknowledgement prompt. 600s = 10 min in production; drop it (e.g. 60) to
    # exercise the full flow quickly in testing.
    medication_ack_delay_seconds: int = 600

    # ── Handwritten-document transcription (Gemini Flash → MDT) ────────────────
    # ADDITIVE, fallback-only. When MDT discards a document (e.g. a handwritten
    # prescription), and this flag is on, the original is transcribed by Gemini
    # Flash into clean text, rendered to a printed PDF, and re-fed to MDT for
    # structuring. If MDT still returns nothing, Flash's own structured medication
    # list is used so the user always gets editable fields. Handwritten results
    # ALWAYS require human review (and name editing) before they are saved.
    handwriting_transcription_enabled: bool = False
    handwriting_transcription_model: str = "gemini-2.5-flash"
    # Below this transcription confidence we do NOT pre-fill structured fields —
    # the user is asked to enter medicines manually against the original image.
    handwriting_min_confidence: float = 0.60
    gemini_api_base: str = "https://generativelanguage.googleapis.com/v1beta"

    def effective_hindsight_key(self) -> str:
        return self.hindsight_llm_api_key or self.anthropic_api_key

    def celery_broker(self) -> str:
        """Celery broker URL. Explicit setting wins; else reuse PAL's Redis on
        logical DB 3 (distinct from /0 cache and /2 chat)."""
        if self.celery_broker_url:
            return self.celery_broker_url
        return _swap_redis_db(self.redis_url, 3)

    def celery_backend(self) -> str:
        """Celery result backend URL — logical DB 4."""
        if self.celery_result_backend:
            return self.celery_result_backend
        return _swap_redis_db(self.redis_url, 4)

    def validate_required(self) -> None:
        """Fail fast when REQUIRE_ENV is on and a secret / connection / endpoint that
        MUST come from the env file is blank. Each check is conditioned on the feature
        flag that actually uses the value, so a disabled feature never forces its
        secret to be present. Raises one RuntimeError listing EVERY missing var so the
        operator can fix the env file in a single pass (not crash-by-crash).

        Set REQUIRE_ENV=true in .env.staging and .env.production; dev leaves it off."""
        if not self.require_env:
            return

        # SMS is only truly live when Exotel is enabled AND the OTP test bypass is
        # off. In test mode (e.g. staging) no SMS is sent, so the creds aren't needed.
        sms_live = self.exotel_enabled and not self.otp_test_mode

        # (field name, env var the operator sets, condition under which it's required)
        checks: list[tuple[str, str, bool]] = [
            ("database_url", "DATABASE_URL", True),
            ("secret_key", "SECRET_KEY", True),
            ("docehr_mcp_url", "DOCEHR_MCP_URL", self.docehr_enabled),
            ("docehr_mcp_client_secret", "DOCEHR_MCP_CLIENT_SECRET", self.docehr_enabled),
            ("embed_url", "EMBED_URL", self.knowledge_retrieval_enabled),
            ("retrieval_url", "RETRIEVAL_URL", self.knowledge_retrieval_enabled),
            ("exotel_sid", "EXOTEL_SID", sms_live),
            ("exotel_api_key", "EXOTEL_API_KEY", sms_live),
            ("exotel_api_token", "EXOTEL_API_TOKEN", sms_live),
            ("exotel_sms_sender", "EXOTEL_SMS_SENDER", sms_live),
            ("exotel_dlt_entity_id", "EXOTEL_DLT_ENTITY_ID", sms_live),
            ("exotel_dlt_template_id", "EXOTEL_DLT_TEMPLATE_ID", sms_live),
            ("razorpay_key_id", "RAZORPAY_KEY_ID", self.subscription_enabled),
            ("razorpay_key_secret", "RAZORPAY_KEY_SECRET", self.subscription_enabled),
            ("razorpay_webhook_secret", "RAZORPAY_WEBHOOK_SECRET", self.subscription_enabled),
            ("gemini_api_key", "GEMINI_API_KEY", self.mdt_enabled or self.handwriting_transcription_enabled),
        ]
        # Guard against a secret_key left at the old baked dev value.
        if self.secret_key == "dev_secret_change_in_prod":
            self.secret_key = ""

        missing = [env for field, env, required in checks if required and not getattr(self, field)]
        if missing:
            raise RuntimeError(
                "REQUIRE_ENV is on but these variables are missing/blank in the env file: "
                + ", ".join(sorted(missing))
                + ". Add them to .env.staging / .env.production (or disable the related feature flag)."
            )

    class Config:
        env_file = ".env"
        case_sensitive = False


@lru_cache()
def get_settings() -> Settings:
    settings = Settings()
    settings.validate_required()
    return settings
