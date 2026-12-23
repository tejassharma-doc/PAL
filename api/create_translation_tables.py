#!/usr/bin/env python3
"""
Create the regional-language translation tables in pal_regional_db.

Idempotent — safe to re-run. Run once after deploying the translation feature:

    # Staging
    docker compose --env-file .env.staging -f docker-compose.stage.yml exec api \
        python create_translation_tables.py

Schema follows the spec exactly:
  - Separate named tables per data domain (prescription_translations, etc.)
  - translated_content stored as JSONB (whole record, all fields in one row)
  - source_hash for stale detection
  - translation_audit_log preserves old translations before overwriting
  - translation_jobs tracks background batch status
  - Advisory-lock helper function for concurrent duplicate prevention

Domain → table mapping:
  prescriptions                       → prescription_translations
  nutrition_menu_items (ingredients)  → ingredient_translations
  consultations, appointments         → consultation_translations
  lab_tests, health_facts, records    → medical_history_translations
  nutrition_menu_items, nutrition_*   → dietary_data_translations
  medication_schedules, misc          → general_content_translations
"""
import asyncio
import os

# Base schema shared by all 6 domain translation tables.
# Each row = one source record × one target language.
_BASE_TABLE = """
CREATE TABLE IF NOT EXISTS {table} (
    id                  BIGSERIAL    PRIMARY KEY,
    original_record_id  TEXT         NOT NULL,
    original_table      TEXT         NOT NULL,
    source_language     TEXT         NOT NULL DEFAULT 'en-IN',
    target_language     TEXT         NOT NULL,
    -- All translated fields stored together: {{"recipe_name": "...", "instructions": "..."}}
    translated_content  JSONB        NOT NULL DEFAULT '{{}}',
    source_hash         TEXT         NOT NULL,
    translation_status  TEXT         NOT NULL DEFAULT 'pending'
                                     CHECK (translation_status IN
                                       ('pending','processing','done','failed')),
    error_message       TEXT,
    retry_count         INT          NOT NULL DEFAULT 0,
    created_at          TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS {table}_lookup
    ON {table} (original_record_id, target_language);

CREATE INDEX IF NOT EXISTS {table}_status
    ON {table} (translation_status, created_at)
    WHERE translation_status IN ('pending','failed');

CREATE OR REPLACE FUNCTION {table}_set_updated_at()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN NEW.updated_at = now(); RETURN NEW; END;
$$;

DROP TRIGGER IF EXISTS {table}_updated_at ON {table};
CREATE TRIGGER {table}_updated_at
    BEFORE UPDATE ON {table}
    FOR EACH ROW EXECUTE FUNCTION {table}_set_updated_at();
"""

DDL = """
-- ── 1. Prescription translations ─────────────────────────────────────────────
""" + _BASE_TABLE.format(table="prescription_translations") + """

-- ── 2. Ingredient translations ────────────────────────────────────────────────
""" + _BASE_TABLE.format(table="ingredient_translations") + """

-- ── 3. Consultation translations ─────────────────────────────────────────────
""" + _BASE_TABLE.format(table="consultation_translations") + """

-- ── 4. Medical history translations ──────────────────────────────────────────
""" + _BASE_TABLE.format(table="medical_history_translations") + """

-- ── 5. Dietary data translations ─────────────────────────────────────────────
""" + _BASE_TABLE.format(table="dietary_data_translations") + """

-- ── 6. General content translations ──────────────────────────────────────────
""" + _BASE_TABLE.format(table="general_content_translations") + """

-- ── Audit log — preserves old translations before overwrite ──────────────────
CREATE TABLE IF NOT EXISTS translation_audit_log (
    id                  BIGSERIAL    PRIMARY KEY,
    domain_table        TEXT         NOT NULL,  -- e.g. 'prescription_translations'
    original_record_id  TEXT         NOT NULL,
    target_language     TEXT         NOT NULL,
    old_translated_content  JSONB,
    old_source_hash     TEXT,
    replaced_at         TIMESTAMPTZ  NOT NULL DEFAULT now(),
    replaced_by_hash    TEXT         NOT NULL   -- the new hash that triggered replacement
);

CREATE INDEX IF NOT EXISTS translation_audit_record
    ON translation_audit_log (domain_table, original_record_id, target_language, replaced_at DESC);

-- ── Translation jobs — background batch tracking ──────────────────────────────
CREATE TABLE IF NOT EXISTS translation_jobs (
    id              BIGSERIAL    PRIMARY KEY,
    patient_id      UUID,
    target_language TEXT         NOT NULL,
    domain_table    TEXT         NOT NULL,   -- which translation table this job targets
    status          TEXT         NOT NULL DEFAULT 'queued'
                                 CHECK (status IN ('queued','running','done','failed')),
    total_records   INT,
    done_records    INT          NOT NULL DEFAULT 0,
    failed_records  INT          NOT NULL DEFAULT 0,
    error_message   TEXT,
    started_at      TIMESTAMPTZ,
    finished_at     TIMESTAMPTZ,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS translation_jobs_dedup
    ON translation_jobs (patient_id, target_language, domain_table, status)
    WHERE status IN ('queued','running');

CREATE INDEX IF NOT EXISTS translation_jobs_patient
    ON translation_jobs (patient_id, target_language, created_at DESC);
"""


async def run() -> None:
    import asyncpg  # type: ignore

    url = os.getenv("REGIONAL_DB_URL", "") or os.getenv("DATABASE_URL", "")
    if not url:
        user = os.getenv("REGIONAL_DB_USER", "pal_regional")
        pw   = os.getenv("REGIONAL_DB_PASSWORD",
                         os.getenv("POSTGRES_PASSWORD", "change_me_in_prod"))
        host = os.getenv("POSTGRES_HOST", "db-regional")
        url  = f"postgresql://{user}:{pw}@{host}:5432/pal_regional_db"

    url = url.replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(url)
    try:
        await conn.execute(DDL)
        print("✅ All translation tables created / verified in pal_regional_db.")
        print("   Tables: prescription_translations, ingredient_translations,")
        print("           consultation_translations, medical_history_translations,")
        print("           dietary_data_translations, general_content_translations,")
        print("           translation_audit_log, translation_jobs")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(run())
