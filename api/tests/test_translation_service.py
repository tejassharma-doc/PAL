"""
Unit tests for the PAL translation service.

Run with:
    pytest api/tests/test_translation_service.py -v

These tests mock Sarvam AI so no network calls are made.
They cover:
  - Language code detection (English pass-through)
  - Sarvam code mapping (all 10 languages)
  - Text chunking for long inputs
  - Exponential backoff retry on Sarvam failure
  - Clinical field preservation (IDs, units, codes)
  - Source hash computation (stale detection)
  - Domain table routing (6 tables)
"""
from __future__ import annotations

import hashlib
import json
from unittest.mock import AsyncMock, patch, MagicMock

import pytest

# ── Helpers under test ────────────────────────────────────────────────────────
from services.translation.service import (
    _is_english,
    _sarvam_code,
    translate_text,
    TranslationService,
    _NO_TRANSLATE_FIELDS,
    _LANG_MAP,
)
from services.translation.repository import domain_table, source_hash


# ── Language detection ────────────────────────────────────────────────────────

class TestIsEnglish:
    def test_bare_en(self):        assert _is_english("en")
    def test_en_in(self):          assert _is_english("en-IN")
    def test_en_us(self):          assert _is_english("en-US")
    def test_empty(self):          assert _is_english("")
    def test_none_like(self):      assert _is_english(None)   # type: ignore[arg-type]
    def test_hindi_not_english(self):  assert not _is_english("hi")
    def test_hi_in_not_english(self):  assert not _is_english("hi-IN")
    def test_tamil(self):              assert not _is_english("ta-IN")
    def test_malayalam(self):          assert not _is_english("ml-IN")
    def test_nepali(self):             assert not _is_english("ne-IN")


# ── Language code mapping ─────────────────────────────────────────────────────

class TestSarvamCode:
    @pytest.mark.parametrize("short, expected", list(_LANG_MAP.items()))
    def test_short_codes(self, short, expected):
        assert _sarvam_code(short) == expected

    def test_already_bcp47(self):
        assert _sarvam_code("hi-IN") == "hi-IN"

    def test_unknown_code(self):
        # Unknown codes get -IN appended
        assert _sarvam_code("xx") == "xx-IN"

    def test_all_spec_languages(self):
        # Spec lists: Hindi, Marathi, Telugu, Tamil, Bengali, Gujarati, Kannada,
        # Malayalam, Punjabi(?), Nepali — ensure all are mapped.
        for code in ["hi", "mr", "te", "ta", "bn", "gu", "kn", "ml", "ne"]:
            assert _sarvam_code(code) != f"{code}-IN" or code in _LANG_MAP, \
                f"Language {code} should have an explicit mapping"


# ── Source hash ───────────────────────────────────────────────────────────────

class TestSourceHash:
    def test_deterministic(self):
        d = {"recipe_name": "Paratha", "instructions": "Mix dough"}
        assert source_hash(d) == source_hash(d)

    def test_order_independent(self):
        d1 = {"a": "1", "b": "2"}
        d2 = {"b": "2", "a": "1"}
        assert source_hash(d1) == source_hash(d2)

    def test_different_content_different_hash(self):
        d1 = {"recipe_name": "Paratha"}
        d2 = {"recipe_name": "Biryani"}
        assert source_hash(d1) != source_hash(d2)

    def test_hash_format(self):
        h = source_hash({"x": "y"})
        assert len(h) == 64   # SHA-256 hex


# ── Domain table routing ──────────────────────────────────────────────────────

class TestDomainTable:
    def test_prescriptions(self):
        assert domain_table("prescriptions") == "prescription_translations"

    def test_nutrition_menu_items(self):
        assert domain_table("nutrition_menu_items") == "dietary_data_translations"

    def test_consultations(self):
        assert domain_table("consultations") == "consultation_translations"

    def test_lab_tests(self):
        assert domain_table("lab_tests") == "medical_history_translations"

    def test_medication_schedules(self):
        assert domain_table("medication_schedules") == "general_content_translations"

    def test_unknown_falls_back(self):
        assert domain_table("some_unknown_table") == "general_content_translations"


# ── translate_text ────────────────────────────────────────────────────────────

class TestTranslateText:
    @pytest.mark.asyncio
    async def test_english_passthrough(self):
        """English text must never call Sarvam."""
        with patch("services.sarvam.client.translate") as mock_translate:
            result = await translate_text("Hello world", "en-IN")
        mock_translate.assert_not_called()
        assert result == "Hello world"

    @pytest.mark.asyncio
    async def test_empty_passthrough(self):
        result = await translate_text("", "hi-IN")
        assert result == ""

    @pytest.mark.asyncio
    async def test_calls_sarvam_for_hindi(self):
        with patch("services.sarvam.client.translate",
                   new_callable=AsyncMock, return_value="नमस्ते") as mock_t:
            result = await translate_text("Hello", "hi-IN")
        mock_t.assert_called_once()
        assert result == "नमस्ते"

    @pytest.mark.asyncio
    async def test_exponential_backoff_retry(self):
        """Verify retry: fails twice, succeeds on third attempt."""
        attempt_count = 0
        async def _flaky(*args, **kwargs):
            nonlocal attempt_count
            attempt_count += 1
            if attempt_count < 3:
                raise Exception("Sarvam temporarily unavailable")
            return "अनुवाद"

        with patch("services.sarvam.client.translate", side_effect=_flaky), \
             patch("asyncio.sleep", new_callable=AsyncMock):
            result = await translate_text("Hello", "hi-IN")

        assert attempt_count == 3
        assert result == "अनुवाद"

    @pytest.mark.asyncio
    async def test_all_retries_exhausted_returns_original(self):
        """After max retries, should return English original."""
        with patch("services.sarvam.client.translate",
                   side_effect=Exception("Sarvam down")), \
             patch("asyncio.sleep", new_callable=AsyncMock):
            result = await translate_text("Hello", "hi-IN")
        assert result == "Hello"

    @pytest.mark.asyncio
    async def test_long_text_chunked(self):
        """Text over 900 chars should be split and each chunk translated."""
        long_text = "This is a sentence. " * 60   # ~1200 chars
        chunk_calls = []

        async def _capture(*args, **kwargs):
            chunk_calls.append(args[0])
            return f"[translated:{len(args[0])}]"

        with patch("services.sarvam.client.translate", side_effect=_capture):
            result = await translate_text(long_text, "hi-IN")

        # Should have been called more than once (chunked)
        assert len(chunk_calls) > 1
        assert "[translated:" in result


# ── TranslationService ────────────────────────────────────────────────────────

class TestTranslationService:
    def _make_service(self, mock_rdb, lang="hi-IN"):
        return TranslationService(mock_rdb, lang)

    @pytest.mark.asyncio
    async def test_english_returns_original(self):
        mock_rdb = MagicMock()
        svc = self._make_service(mock_rdb, lang="en")
        record = {"id": "1", "recipe_name": "Paratha", "instructions": "Mix dough"}
        result = await svc.translate_record(record, "nutrition_menu_items", "1",
                                            ["recipe_name", "instructions"])
        assert result == record   # unchanged

    @pytest.mark.asyncio
    async def test_cache_hit_skips_sarvam(self):
        """If the repo returns cached translations, Sarvam must not be called."""
        mock_rdb = MagicMock()
        mock_repo = AsyncMock()
        mock_repo.get.return_value = {"recipe_name": "परांठा", "instructions": "आटा गूंधें"}
        mock_repo.try_lock.return_value = True

        with patch("services.translation.service.TranslationRepository",
                   return_value=mock_repo), \
             patch("services.sarvam.client.translate") as mock_sarvam:
            svc = self._make_service(mock_rdb)
            record = {"id": "1", "recipe_name": "Paratha", "instructions": "Mix dough"}
            result = await svc.translate_record(record, "nutrition_menu_items", "1",
                                                ["recipe_name", "instructions"])

        mock_sarvam.assert_not_called()
        assert result["recipe_name"] == "परांठा"

    @pytest.mark.asyncio
    async def test_no_translate_fields_preserved(self):
        """Clinical identifiers must pass through unchanged."""
        mock_rdb = MagicMock()
        mock_repo = AsyncMock()
        mock_repo.get.return_value = None
        mock_repo.try_lock.return_value = True
        mock_repo.upsert = AsyncMock()

        async def _translate(text, lang):
            return f"[{text}]"

        with patch("services.translation.service.TranslationRepository",
                   return_value=mock_repo), \
             patch("services.translation.service.translate_text", side_effect=_translate):
            svc = self._make_service(mock_rdb)
            record = {
                "id": "abc-123",           # must NOT be translated
                "recipe_name": "Paratha",  # should be translated
                "energy_kcal": 300,        # must NOT be translated (not a string)
            }
            result = await svc.translate_record(
                record, "nutrition_menu_items", "abc-123", ["id", "recipe_name", "energy_kcal"]
            )

        assert result["id"] == "abc-123"       # preserved
        assert result["energy_kcal"] == 300    # preserved
        assert result["recipe_name"] == "[Paratha]"   # translated

    @pytest.mark.asyncio
    async def test_advisory_lock_busy_returns_english(self):
        """When lock is busy, return English without calling Sarvam."""
        mock_rdb = MagicMock()
        mock_repo = AsyncMock()
        mock_repo.get.return_value = None
        mock_repo.try_lock.return_value = False   # lock busy

        with patch("services.translation.service.TranslationRepository",
                   return_value=mock_repo), \
             patch("services.sarvam.client.translate") as mock_sarvam:
            svc = self._make_service(mock_rdb)
            record = {"id": "1", "recipe_name": "Paratha"}
            result = await svc.translate_record(record, "nutrition_menu_items", "1",
                                                ["recipe_name"])

        mock_sarvam.assert_not_called()
        assert result["recipe_name"] == "Paratha"   # original English

    @pytest.mark.asyncio
    async def test_translate_list(self):
        """translate_list should call translate_record for each item."""
        mock_rdb = MagicMock()
        call_count = 0
        original = [{"id": str(i), "recipe_name": f"Dish {i}"} for i in range(3)]

        async def _mock_translate(record, *args, **kwargs):
            nonlocal call_count
            call_count += 1
            return {**record, "recipe_name": f"[{record['recipe_name']}]"}

        with patch.object(TranslationService, "translate_record",
                          side_effect=_mock_translate):
            svc = self._make_service(mock_rdb)
            result = await svc.translate_list(original, "nutrition_menu_items", "id", ["recipe_name"])

        assert call_count == 3
        assert all("[Dish" in r["recipe_name"] for r in result)
