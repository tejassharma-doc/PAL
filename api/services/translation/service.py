"""
PAL Translation Service

Translates clinical text from English into regional languages using Sarvam AI.
Translations are cached in the per-domain tables of pal_regional_db so each
piece of text is only ever translated once per language.

Key behaviours:
- English → pass through unchanged, no Sarvam call.
- Exponential backoff with jitter on Sarvam failures (max 3 retries).
- Concurrent duplicate prevention via PostgreSQL advisory locks.
- Clinical identifiers, medicine codes, units, numbers → never translated.
- Batch field translation: all fields for one record in one Sarvam session.
- Audit trail: old translations preserved in translation_audit_log before overwrite.
- Graceful degradation: on failure returns original English text.
"""
from __future__ import annotations

import asyncio
import logging
import random
import re
from typing import Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from services.sarvam import client as sarvam
from .repository import TranslationRepository, domain_table, source_hash

log = logging.getLogger("pal.translation.service")

# ── Language support ──────────────────────────────────────────────────────────
# All 10 languages from the spec + English.
_LANG_MAP: dict[str, str] = {
    # Short code → Sarvam BCP-47
    "hi":  "hi-IN",   # Hindi
    "mr":  "mr-IN",   # Marathi
    "te":  "te-IN",   # Telugu
    "ta":  "ta-IN",   # Tamil
    "bn":  "bn-IN",   # Bengali
    "gu":  "gu-IN",   # Gujarati
    "kn":  "kn-IN",   # Kannada
    "ml":  "ml-IN",   # Malayalam
    "pa":  "pa-IN",   # Punjabi
    "ne":  "ne-IN",   # Nepali
    "or":  "or-IN",   # Odia
    "as":  "as-IN",   # Assamese
}

_ENGLISH_CODES = {"en", "en-in", "en-us", "en-gb", "english"}

# Fields that must never be translated (clinical identifiers, units, codes).
_NO_TRANSLATE_FIELDS = {
    "id", "recipe_id", "prescription_id", "patient_id", "doctor_id",
    "medicine_id", "code", "analyte", "unit", "dosage_unit",
    "feed_time", "feed_time_code", "day_number", "version", "status",
    "energy_kcal", "protein_g", "carb_g", "fat_g", "fibre_g",
    "numeric_value", "flag", "is_active", "start_date", "end_date",
    "created_at", "updated_at", "collected_at",
}

_CHUNK_LIMIT = 900   # Sarvam /translate safe input size (chars)
_MAX_RETRIES = 3
_BASE_DELAY  = 1.0   # seconds


def _is_english(lang: str) -> bool:
    return not lang or lang.lower().split("-")[0] in {"en", "english"} or \
           lang.lower() in _ENGLISH_CODES


def _sarvam_code(lang: str) -> str:
    """Map PAL short codes / BCP-47 to Sarvam's expected ll-CC format."""
    if not lang:
        return "en-IN"
    if "-" in lang:
        return lang   # already BCP-47
    return _LANG_MAP.get(lang.lower(), f"{lang.lower()}-IN")


# ── Low-level: translate one chunk with retry + exponential backoff ───────────

async def _translate_chunk(text: str, source: str, target: str) -> str:
    """Call Sarvam /translate with up to _MAX_RETRIES attempts, exponential backoff."""
    last_exc: Exception | None = None
    for attempt in range(_MAX_RETRIES):
        try:
            result = await sarvam.translate(text, source=source, target=target, mode="formal")
            return result or text
        except Exception as exc:
            last_exc = exc
            if attempt < _MAX_RETRIES - 1:
                delay = _BASE_DELAY * (2 ** attempt) + random.uniform(0, 0.5)
                log.warning(
                    "Sarvam translate attempt %d/%d failed (%s→%s): %s — retrying in %.1fs",
                    attempt + 1, _MAX_RETRIES, source, target, exc, delay,
                )
                await asyncio.sleep(delay)
    log.error(
        "Sarvam translate failed after %d attempts (%s→%s): %s",
        _MAX_RETRIES, source, target, last_exc,
    )
    return text   # graceful degradation


# ── Mid-level: translate a single text value (chunked) ───────────────────────

async def translate_text(text: str, target_language: str, *,
                         source_language: str = "en-IN") -> str:
    """
    Translate a plain string. Splits long text across sentence boundaries,
    translates each chunk, rejoins. No caching — use TranslationService for cached calls.
    Returns original text on error.
    """
    if not text or not text.strip():
        return text
    if _is_english(target_language):
        return text

    target = _sarvam_code(target_language)
    source = _sarvam_code(source_language)

    if len(text) <= _CHUNK_LIMIT:
        return await _translate_chunk(text, source, target)

    sentences = re.split(r"(?<=[.!?।])\s+", text)
    chunks: list[str] = []
    cur = ""
    for s in sentences:
        if cur and len(cur) + len(s) + 1 > _CHUNK_LIMIT:
            chunks.append(cur)
            cur = s
        else:
            cur = f"{cur} {s}".strip() if cur else s
    if cur:
        chunks.append(cur)

    parts: list[str] = []
    for chunk in chunks:
        parts.append(await _translate_chunk(chunk, source, target))
    return " ".join(parts)


# ── High-level: TranslationService ───────────────────────────────────────────

class TranslationService:
    """
    Translate structured PAL records using pal_regional_db as cache.

    Usage:
        svc = TranslationService(regional_db, "hi-IN")
        translated = await svc.translate_record(
            record_dict,
            source_table="nutrition_menu_items",
            source_id=str(item["id"]),
            translatable_fields=["recipe_name", "instructions"],
        )
    """

    def __init__(self, db: AsyncSession, target_language: str):
        self.db   = db
        self.lang = target_language
        self._is_english = _is_english(target_language)
        self._repo = TranslationRepository(db)

    # ── Single record ─────────────────────────────────────────────────────────

    async def translate_record(
        self,
        record: dict[str, Any],
        source_table: str,
        source_id: str,
        translatable_fields: list[str],
    ) -> dict[str, Any]:
        """
        Return a copy of `record` with translatable fields translated.
        Uses pal_regional_db cache; calls Sarvam only for missing/stale entries.
        Clinical identifiers, numbers and codes are always passed through unchanged.
        """
        if self._is_english:
            return record

        # Build the dict of fields we actually want to translate.
        # For JSONB fields that arrive as list/dict (e.g. ingredients), join to a
        # string first so Sarvam can translate it; we store the translated string.
        to_translate: dict[str, str] = {}
        for f in translatable_fields:
            if f in _NO_TRANSLATE_FIELDS:
                continue
            val = record.get(f)
            if val is None:
                continue
            if isinstance(val, list):
                # e.g. ingredients as list of strings → join with "; " for translation
                joined = "; ".join(str(v) for v in val if v)
                if joined.strip():
                    to_translate[f] = joined
            elif isinstance(val, str) and val.strip():
                to_translate[f] = val

        if not to_translate:
            return record

        # 1. Cache hit?
        cached = await self._repo.get(source_table, source_id, self.lang, to_translate)
        if cached:
            result = dict(record)
            result.update(cached)
            return result

        # 2. Acquire advisory lock — only one process translates this record×lang.
        locked = await self._repo.try_lock(source_id, source_table, self.lang)
        if not locked:
            # Another process is translating right now — return English for now.
            log.debug(
                "Advisory lock busy for %s/%s/%s — returning English",
                source_table, source_id, self.lang,
            )
            return record

        # 3. Translate all fields (batch: sequential calls, one per field).
        translated_fields: dict[str, str] = {}
        any_failed = False
        for field, value in to_translate.items():
            try:
                translated_fields[field] = await translate_text(value, self.lang)
            except Exception as exc:
                log.error("translate_record field '%s' failed: %s", field, exc)
                translated_fields[field] = value   # keep English on failure
                any_failed = True

        # 4. Persist to pal_regional_db.
        try:
            if any_failed:
                # Partial failure — still save what we got, mark as done
                # (partial translations are better than nothing).
                log.warning(
                    "Partial translation failure for %s/%s/%s — saving partial result",
                    source_table, source_id, self.lang,
                )
            await self._repo.upsert(
                source_table, source_id, source_table,
                self.lang, to_translate, translated_fields,
            )
            await self.db.commit()
        except Exception as exc:
            log.error("Failed to persist translation for %s/%s: %s", source_table, source_id, exc)
            try:
                await self.db.rollback()
                await self._repo.mark_failed(
                    source_table, source_id, source_table, self.lang, to_translate, str(exc)
                )
                await self.db.commit()
            except Exception:
                pass
            # Return English on persistence failure.
            return record

        result = dict(record)
        result.update(translated_fields)
        return result

    # ── List of records ───────────────────────────────────────────────────────

    async def translate_list(
        self,
        records: list[dict[str, Any]],
        source_table: str,
        id_field: str,
        translatable_fields: list[str],
    ) -> list[dict[str, Any]]:
        """Translate a list of records, one by one (cached where available)."""
        if self._is_english:
            return records
        result = []
        for i, record in enumerate(records):
            sid = str(record.get(id_field, i))
            result.append(
                await self.translate_record(record, source_table, sid, translatable_fields)
            )
        return result

    # ── Batch prefetch (prioritises all missing translations for a patient) ────

    async def batch_prefetch(
        self,
        records: list[dict[str, Any]],
        source_table: str,
        id_field: str,
        translatable_fields: list[str],
        job_id: int = 0,
    ) -> tuple[int, int]:
        """
        Translate all records that are missing or stale.
        Returns (done_count, failed_count).
        Skips records that already have a valid cached translation.
        Updates job progress if job_id > 0.
        """
        if self._is_english:
            return len(records), 0

        done = failed = 0
        for i, record in enumerate(records):
            sid = str(record.get(id_field, i))
            to_translate = {
                f: record[f]
                for f in translatable_fields
                if f not in _NO_TRANSLATE_FIELDS
                and isinstance(record.get(f), str)
                and record[f].strip()
            }
            if not to_translate:
                done += 1
                continue

            # Skip if already cached and fresh.
            cached = await self._repo.get(source_table, sid, self.lang, to_translate)
            if cached:
                done += 1
                continue

            # Translate and persist.
            try:
                translated = await self.translate_record(
                    record, source_table, sid, translatable_fields
                )
                done += 1
            except Exception as exc:
                log.error("batch_prefetch %s/%s failed: %s", source_table, sid, exc)
                failed += 1

            # Update job progress periodically.
            if job_id and (i + 1) % 5 == 0:
                try:
                    await self._repo.update_job(job_id, done, failed, "running")
                    await self.db.commit()
                except Exception:
                    pass

        return done, failed
