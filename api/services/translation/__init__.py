"""PAL regional-language translation service."""
from .service import TranslationService, translate_text
from .repository import TranslationRepository

__all__ = ["TranslationService", "TranslationRepository", "translate_text"]
