"""
Translation Repository — read/write for the 6 domain-specific translation tables
in pal_regional_db.

Each domain table stores one row per (original_record_id, target_language).
translated_content is JSONB holding all translated fields:
  {"recipe_name": "...", "instructions": "..."}

Concurrent duplicate prevention uses PostgreSQL advisory locks so two simultaneous
requests for the same record × language never both call Sarvam AI.

Audit history: before overwriting a done translation, the old content is copied
to translation_audit_log so it can be audited / rolled back.
"""
from __future__ import annotations

import hashlib
import json
import logging
from typing import Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

log = logging.getLogger("pal.translation.repo")

# ── Domain table routing ──────────────────────────────────────────────────────
# Maps the original PAL source table name to the spec-named translation table.

_DOMAIN_MAP: dict[str, str] = {
    # Prescriptions
    "prescriptions":               "prescription_translations",
    "prescription_items":          "prescription_translations",
    # Ingredients / nutrition items (ingredient field)
    "nutrition_menu_items_ing":    "ingredient_translations",   # virtual key for ing field
    # Consultations
    "consultations":               "consultation_translations",
    "appointments":                "consultation_translations",
    # Medical history
    "lab_tests":                   "medical_history_translations",
    "health_facts":                "medical_history_translations",
    "health_records":              "medical_history_translations",
    # Dietary data
    "nutrition_menu_items":        "dietary_data_translations",
    "nutrition_prescriptions":     "dietary_data_translations",
    # General (medications + misc)
    "medication_schedules":        "general_content_translations",
    "medications":                 "general_content_translations",
}

_ALL_DOMAIN_TABLES = {
    "prescription_translations",
    "ingredient_translations",
    "consultation_translations",
    "medical_history_translations",
    "dietary_data_translations",
    "general_content_translations",
}


def domain_table(source_table: str) -> str:
    """Return the spec-named translation table for a given source table."""
    return _DOMAIN_MAP.get(source_table, "general_content_translations")


def source_hash(original_fields: dict) -> str:
    """SHA-256 of sorted JSON of the original translatable fields."""
    canonical = json.dumps(original_fields, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _advisory_key(record_id: str, table: str, lang: str) -> str:
    """Deterministic string for the advisory lock."""
    return f"{table}:{record_id}:{lang}"


class TranslationRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    # ── Read ──────────────────────────────────────────────────────────────────

    async def get(
        self,
        source_table: str,
        record_id: str,
        target_language: str,
        original_fields: dict,
    ) -> Optional[dict]:
        """
        Return cached translated_content (dict) if the translation is 'done'
        AND the source hasn't changed (hash matches).
        Returns None when missing or stale.
        """
        tbl = domain_table(source_table)
        h   = source_hash(original_fields)

        row = (await self.db.execute(
            text(
                f"SELECT translated_content, source_hash, translation_status "  # noqa: S608
                f"FROM {tbl} "
                f"WHERE original_record_id = :rid AND target_language = :tl "
                f"LIMIT 1"
            ),
            {"rid": str(record_id), "tl": target_language},
        )).mappings().first()

        if not row:
            return None
        if row["translation_status"] == "done" and row["source_hash"] == h:
            content = row["translated_content"]
            if isinstance(content, str):
                try:
                    content = json.loads(content)
                except Exception:
                    pass
            return content if isinstance(content, dict) else None
        return None  # stale or failed

    # ── Concurrent lock ───────────────────────────────────────────────────────

    async def try_lock(self, record_id: str, source_table: str, lang: str) -> bool:
        """
        Acquire a PostgreSQL transaction-scoped advisory lock.
        Returns True if acquired (safe to translate), False if another session
        is already translating this record (skip to avoid duplicate Sarvam calls).
        """
        import hashlib as _hl
        key = int(
            _hl.sha256(_advisory_key(record_id, source_table, lang).encode()).hexdigest()[:15],
            16,
        ) % (2**63)   # fits in bigint
        row = (await self.db.execute(
            text("SELECT pg_try_advisory_xact_lock(:k)"), {"k": key}
        )).scalar()
        return bool(row)

    # ── Write ─────────────────────────────────────────────────────────────────

    async def upsert(
        self,
        source_table: str,
        record_id: str,
        original_table: str,
        target_language: str,
        original_fields: dict,
        translated_fields: dict,
    ) -> None:
        """
        Store a completed translation.
        Before overwriting an existing done translation, copies it to audit log.
        """
        tbl = domain_table(source_table)
        h   = source_hash(original_fields)
        content_json = json.dumps(translated_fields, ensure_ascii=False)

        # Preserve audit history if a done translation already exists.
        existing = (await self.db.execute(
            text(
                f"SELECT translated_content, source_hash, translation_status "  # noqa: S608
                f"FROM {tbl} "
                f"WHERE original_record_id = :rid AND target_language = :tl LIMIT 1"
            ),
            {"rid": str(record_id), "tl": target_language},
        )).mappings().first()

        if existing and existing["translation_status"] == "done":
            old_content = existing["translated_content"]
            if isinstance(old_content, dict):
                old_content = json.dumps(old_content, ensure_ascii=False)
            await self.db.execute(
                text(
                    "INSERT INTO translation_audit_log "
                    "  (domain_table, original_record_id, target_language, "
                    "   old_translated_content, old_source_hash, replaced_by_hash) "
                    "VALUES (:tbl, :rid, :tl, CAST(:old AS jsonb), :oldhash, :newhash)"
                ),
                {
                    "tbl": tbl, "rid": str(record_id), "tl": target_language,
                    "old": old_content, "oldhash": existing["source_hash"], "newhash": h,
                },
            )

        await self.db.execute(
            text(
                f"INSERT INTO {tbl} "  # noqa: S608
                f"  (original_record_id, original_table, source_language, target_language, "
                f"   translated_content, source_hash, translation_status) "
                f"VALUES (:rid, :ot, 'en-IN', :tl, CAST(:content AS jsonb), :hash, 'done') "
                f"ON CONFLICT (original_record_id, target_language) DO UPDATE SET "
                f"  original_table      = EXCLUDED.original_table, "
                f"  translated_content  = EXCLUDED.translated_content, "
                f"  source_hash         = EXCLUDED.source_hash, "
                f"  translation_status  = 'done', "
                f"  error_message       = NULL, "
                f"  retry_count         = 0, "
                f"  updated_at          = now()"
            ),
            {
                "rid": str(record_id), "ot": original_table,
                "tl": target_language, "content": content_json, "hash": h,
            },
        )

    async def mark_failed(
        self,
        source_table: str,
        record_id: str,
        original_table: str,
        target_language: str,
        original_fields: dict,
        error: str,
    ) -> None:
        tbl = domain_table(source_table)
        h   = source_hash(original_fields)
        await self.db.execute(
            text(
                f"INSERT INTO {tbl} "  # noqa: S608
                f"  (original_record_id, original_table, source_language, target_language, "
                f"   translated_content, source_hash, translation_status, error_message) "
                f"VALUES (:rid, :ot, 'en-IN', :tl, '{{}}', :hash, 'failed', :err) "
                f"ON CONFLICT (original_record_id, target_language) DO UPDATE SET "
                f"  source_hash        = EXCLUDED.source_hash, "
                f"  translation_status = 'failed', "
                f"  error_message      = EXCLUDED.error_message, "
                f"  retry_count        = {tbl}.retry_count + 1, "
                f"  updated_at         = now()"
            ),
            {
                "rid": str(record_id), "ot": original_table,
                "tl": target_language, "hash": h, "err": error[:500],
            },
        )

    # ── Job tracking ──────────────────────────────────────────────────────────

    async def create_job(
        self,
        patient_id: Optional[str],
        target_language: str,
        domain_tbl: str,
        total_records: int,
    ) -> int:
        """Create a translation job record and return its id."""
        row = (await self.db.execute(
            text(
                "INSERT INTO translation_jobs "
                "  (patient_id, target_language, domain_table, status, total_records) "
                "VALUES (CAST(:pid AS uuid), :tl, :tbl, 'queued', :total) "
                "ON CONFLICT (patient_id, target_language, domain_table, status) "
                "  WHERE status IN ('queued','running') "
                "DO UPDATE SET total_records = EXCLUDED.total_records "
                "RETURNING id"
            ),
            {"pid": patient_id, "tl": target_language,
             "tbl": domain_tbl, "total": total_records},
        )).mappings().first()
        return row["id"] if row else 0

    async def update_job(self, job_id: int, done: int, failed: int,
                         status: str, error: str = "") -> None:
        await self.db.execute(
            text(
                "UPDATE translation_jobs SET "
                "  status = :status, done_records = :done, failed_records = :failed, "
                "  error_message = :err, "
                "  started_at  = COALESCE(started_at, CASE WHEN :status = 'running' "
                "                         THEN now() END), "
                "  finished_at = CASE WHEN :status IN ('done','failed') THEN now() END "
                "WHERE id = :jid"
            ),
            {"status": status, "done": done, "failed": failed,
             "err": error[:500] if error else None, "jid": job_id},
        )
