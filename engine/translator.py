"""
Translation Engine Module
Supports online (Google/OpenAI) and offline (Argos) backends with
fallback chaining and context-aware translation.
"""

import logging
import os
import threading
import time
from collections import deque
from typing import Optional

from config import (
    TRANSLATE_ENGINE_GOOGLE,
    TRANSLATE_ENGINE_ARGOS,
    TRANSLATE_ENGINE_OPENAI,
    TRANSLATE_DEFAULT_ENGINE,
    TARGET_LANGUAGES,
    TARGET_LANG_DEFAULT,
    CONTEXT_WINDOW_SIZE,
    OPENAI_ENABLED,
    OPENAI_MODEL,
    OPENAI_TIMEOUT_SEC,
    OPENAI_MAX_CONTEXT_CHARS,
)
from engine.types import TranslationOutcome

logger = logging.getLogger(__name__)


def _normalize_argos_code(code: Optional[str]) -> str:
    """Normalize language code for Argos package matching."""
    if not code:
        return "en"
    return code.split("-")[0].lower()


def is_openai_available() -> bool:
    """Whether OpenAI translator can be enabled right now."""
    if not OPENAI_ENABLED:
        return False
    if not os.getenv("OPENAI_API_KEY"):
        return False
    try:
        from openai import OpenAI  # noqa: F401
    except Exception:
        return False
    return True


class TextTranslator:
    """
    Multi-engine text translator with fallback support.
    
    Backends:
    - 'google': deep-translator (GoogleTranslator), requires internet
    - 'argos': argostranslate, fully offline
    - 'openai': OpenAI API (optional)
    
    Thread-safe via a lock because it is used by a background worker thread.
    """

    def __init__(
        self,
        engine: str = TRANSLATE_DEFAULT_ENGINE,
        target_lang: str = TARGET_LANG_DEFAULT,
        source_lang: Optional[str] = "en",
    ):
        self._engine_name = engine
        self._lock = threading.Lock()
        self._translator = None
        self._target_lang_name = target_lang
        self._source_lang_code = source_lang
        self._context_window: deque[str] = deque(maxlen=CONTEXT_WINDOW_SIZE)

        self._google_translator = None
        self._argos_translation = None
        self._openai_client = None
        self._openai_ready = False

        # Resolve language codes
        codes = TARGET_LANGUAGES.get(target_lang, ("zh-CN", "zh"))
        self._google_target = codes[0]
        self._argos_target = codes[1]
        self._argos_source = _normalize_argos_code(source_lang)

        self._init_engine(engine)

    @staticmethod
    def get_available_engines() -> list[str]:
        engines = [TRANSLATE_ENGINE_GOOGLE, TRANSLATE_ENGINE_ARGOS]
        if is_openai_available():
            engines.append(TRANSLATE_ENGINE_OPENAI)
        return engines

    def _init_engine(self, engine: str):
        """Initialize the selected translation engine."""
        if engine == TRANSLATE_ENGINE_GOOGLE:
            self._init_google()
        elif engine == TRANSLATE_ENGINE_ARGOS:
            self._init_argos()
        elif engine == TRANSLATE_ENGINE_OPENAI:
            self._init_openai()
        else:
            raise ValueError(
                f"Unknown translation engine: {engine}. Use 'google', 'argos', or 'openai'."
            )

    def _init_google(self):
        """Initialize Google Translate backend."""
        try:
            from deep_translator import GoogleTranslator
            self._google_translator = GoogleTranslator(
                source="auto",  # Google automatically detects any source language
                target=self._google_target,
            )
            self._translator = self._google_translator
            self._engine_name = TRANSLATE_ENGINE_GOOGLE
            logger.info(f"Google Translate initialized: auto → {self._google_target}")
        except ImportError:
            logger.error("deep-translator not installed. Run: pip install deep-translator")
            raise

    def _resolve_argos_translation(self):
        """Resolve (and install if needed) Argos package for source→target language pair."""
        import argostranslate.package
        import argostranslate.translate

        source_code = _normalize_argos_code(self._source_lang_code)
        target_code = _normalize_argos_code(self._argos_target)

        def _find_translation():
            installed_languages = argostranslate.translate.get_installed_languages()
            source_lang = next((lang for lang in installed_languages if lang.code == source_code), None)
            target_lang = next((lang for lang in installed_languages if lang.code == target_code), None)
            if not source_lang or not target_lang:
                return None
            return source_lang.get_translation(target_lang)

        translation = _find_translation()
        if translation:
            return translation

        logger.info(f"Installing Argos package: {source_code} → {target_code}")
        argostranslate.package.update_package_index()
        available_packages = argostranslate.package.get_available_packages()
        package_to_install = next(
            (
                pkg
                for pkg in available_packages
                if pkg.from_code == source_code and pkg.to_code == target_code
            ),
            None,
        )
        if package_to_install is None:
            raise RuntimeError(
                f"Argos Translate package not found for {source_code} → {target_code}"
            )

        download_path = package_to_install.download()
        argostranslate.package.install_from_path(download_path)

        translation = _find_translation()
        if translation is None:
            raise RuntimeError(
                f"Failed to initialize Argos package {source_code} → {target_code} after install"
            )
        return translation

    def _init_argos(self):
        """Initialize Argos Translate backend (offline)."""
        try:
            self._argos_source = _normalize_argos_code(self._source_lang_code)
            self._argos_translation = self._resolve_argos_translation()
            self._translator = self._argos_translation
            self._engine_name = TRANSLATE_ENGINE_ARGOS
            logger.info(
                f"Argos Translate initialized: {self._argos_source} → {_normalize_argos_code(self._argos_target)}"
            )
        except ImportError:
            logger.error("argostranslate not installed. Run: pip install argostranslate")
            raise

    def _init_openai(self):
        """Initialize OpenAI backend if enabled + configured."""
        if not OPENAI_ENABLED:
            raise RuntimeError("OpenAI translator is disabled in config.py")
        if not os.getenv("OPENAI_API_KEY"):
            raise RuntimeError("OPENAI_API_KEY is not configured")

        try:
            from openai import OpenAI
        except ImportError as exc:
            raise RuntimeError("openai package not installed. Run: pip install openai") from exc

        self._openai_client = OpenAI()
        self._openai_ready = True
        self._translator = self._openai_client
        self._engine_name = TRANSLATE_ENGINE_OPENAI
        logger.info(f"OpenAI Translate initialized (model={OPENAI_MODEL})")

    def _ensure_engine_ready(self, engine: str):
        if engine == TRANSLATE_ENGINE_GOOGLE:
            if self._google_translator is None:
                self._init_google()
        elif engine == TRANSLATE_ENGINE_ARGOS:
            if self._argos_translation is None:
                self._init_argos()
        elif engine == TRANSLATE_ENGINE_OPENAI:
            if not self._openai_ready:
                self._init_openai()
        else:
            raise ValueError(f"Unsupported translator engine: {engine}")

    def _translate_google(self, text: str) -> str:
        return self._google_translator.translate(text)

    def _translate_argos(self, text: str) -> str:
        return self._argos_translation.translate(text)

    def _translate_openai(
        self,
        text: str,
        context_window: list[str],
        is_final: bool,
    ) -> str:
        if not self._openai_client:
            raise RuntimeError("OpenAI client is not initialized")

        context_text = "\n".join(context_window[-CONTEXT_WINDOW_SIZE:])
        if len(context_text) > OPENAI_MAX_CONTEXT_CHARS:
            context_text = context_text[-OPENAI_MAX_CONTEXT_CHARS:]

        source_lang = self._source_lang_code or "auto"
        target_lang = self._target_lang_name
        stage = "final" if is_final else "partial"

        system_prompt = (
            "You are a real-time subtitle translator. "
            "Translate faithfully and naturally. Keep punctuation clean and concise. "
            "Return translation text only, no explanations."
        )
        user_prompt = (
            f"Stage: {stage}\n"
            f"Source language: {source_lang}\n"
            f"Target language: {target_lang}\n\n"
            f"Context:\n{context_text if context_text else '(empty)'}\n\n"
            f"Current text:\n{text}\n"
        )

        response = self._openai_client.chat.completions.create(
            model=OPENAI_MODEL,
            temperature=0.2 if is_final else 0.0,
            timeout=OPENAI_TIMEOUT_SEC,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        content = response.choices[0].message.content if response.choices else ""
        return content.strip() if content else ""

    @staticmethod
    def _build_fallback_chain(preferred: str) -> list[str]:
        if preferred == TRANSLATE_ENGINE_OPENAI:
            return [
                TRANSLATE_ENGINE_OPENAI,
                TRANSLATE_ENGINE_GOOGLE,
                TRANSLATE_ENGINE_ARGOS,
            ]
        if preferred == TRANSLATE_ENGINE_GOOGLE:
            return [TRANSLATE_ENGINE_GOOGLE, TRANSLATE_ENGINE_ARGOS]
        if preferred == TRANSLATE_ENGINE_ARGOS:
            return [TRANSLATE_ENGINE_ARGOS]
        raise ValueError(f"Unsupported translation engine: {preferred}")

    def translate(
        self,
        text: str,
        *,
        context_window: Optional[list[str]] = None,
        is_final: bool = True,
        engine_preference: Optional[str] = None,
    ) -> TranslationOutcome:
        """
        Translate text with fallback chain support.
        
        Args:
            text: source text
            context_window: optional context override
            is_final: final segment or partial segment
            engine_preference: optional engine override for current call
            
        Returns:
            TranslationOutcome, always populated with text.
        """
        if not text or not text.strip():
            return TranslationOutcome(
                text="",
                engine_used=self._engine_name,
                attempted_engines=[self._engine_name],
            )

        text = text.strip()

        with self._lock:
            preferred_engine = engine_preference or self._engine_name
            chain = self._build_fallback_chain(preferred_engine)
            attempted: list[str] = []
            errors: list[str] = []
            start = time.time()
            merged_context = context_window if context_window is not None else list(self._context_window)

            for engine in chain:
                attempted.append(engine)
                try:
                    self._ensure_engine_ready(engine)

                    if engine == TRANSLATE_ENGINE_GOOGLE:
                        translated = self._translate_google(text)
                    elif engine == TRANSLATE_ENGINE_ARGOS:
                        translated = self._translate_argos(text)
                    else:
                        translated = self._translate_openai(text, merged_context, is_final=is_final)

                    if not translated:
                        raise RuntimeError("Empty translation result")

                    elapsed_ms = (time.time() - start) * 1000.0
                    fallback_used = engine != preferred_engine
                    if is_final:
                        self._context_window.append(text)

                    logger.debug(
                        f"Translated [{preferred_engine}->{engine}] in {elapsed_ms:.1f}ms: "
                        f"'{text[:50]}' → '{translated[:50]}'"
                    )
                    return TranslationOutcome(
                        text=translated,
                        engine_used=engine,
                        fallback_used=fallback_used,
                        fallback_from=preferred_engine if fallback_used else None,
                        elapsed_ms=elapsed_ms,
                        attempted_engines=attempted,
                    )
                except Exception as exc:
                    error_text = f"{engine}: {exc}"
                    errors.append(error_text)
                    logger.warning(f"Translation engine failed ({error_text})")

            elapsed_ms = (time.time() - start) * 1000.0
            return TranslationOutcome(
                text=text,
                engine_used=chain[-1] if chain else preferred_engine,
                fallback_used=False,
                error=" | ".join(errors) if errors else "Unknown translation error",
                elapsed_ms=elapsed_ms,
                attempted_engines=attempted,
            )

    def switch_engine(self, engine: str):
        """Switch translation engine at runtime."""
        with self._lock:
            if engine == self._engine_name:
                return
            logger.info(f"Switching translation engine: {self._engine_name} → {engine}")
            self._init_engine(engine)

    def change_target_language(self, lang_name: str):
        """Change target language at runtime."""
        with self._lock:
            if lang_name == self._target_lang_name:
                return
            codes = TARGET_LANGUAGES.get(lang_name)
            if not codes:
                logger.error(f"Unknown target language: {lang_name}")
                return
            self._target_lang_name = lang_name
            self._google_target = codes[0]
            self._argos_target = codes[1]
            logger.info(f"Target language changed to: {lang_name} ({codes[0]})")
            # Re-initialize current engine with new target
            self._init_engine(self._engine_name)

    def change_source_language(self, source_lang: Optional[str]):
        """Change source language for language-pair specific engines (Argos/OpenAI prompting)."""
        with self._lock:
            self._source_lang_code = source_lang
            self._argos_source = _normalize_argos_code(source_lang)
            logger.info(f"Source language changed to: {source_lang if source_lang else 'auto'}")
            if self._engine_name == TRANSLATE_ENGINE_ARGOS:
                self._init_argos()

    def get_context_snapshot(self) -> list[str]:
        """Read-only snapshot of rolling source context."""
        with self._lock:
            return list(self._context_window)

    @property
    def engine_name(self) -> str:
        return self._engine_name

    @property
    def target_lang_name(self) -> str:
        return self._target_lang_name

    @property
    def is_online(self) -> bool:
        return self._engine_name in (TRANSLATE_ENGINE_GOOGLE, TRANSLATE_ENGINE_OPENAI)
