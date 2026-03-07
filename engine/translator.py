"""
Translation engine module.

Supports online (Google/OpenAI) and offline (Argos) backends with
fallback chaining and light subtitle-oriented readability polishing.
"""

import logging
import os
import re
import threading
import time
from collections import deque
from typing import Optional

from config import (
    CONTEXT_WINDOW_SIZE,
    OPENAI_ENABLED,
    OPENAI_MAX_CONTEXT_CHARS,
    OPENAI_MODEL,
    OPENAI_TIMEOUT_SEC,
    TARGET_LANGUAGES,
    TARGET_LANG_DEFAULT,
    TRANSLATE_DEFAULT_ENGINE,
    TRANSLATE_ENGINE_ARGOS,
    TRANSLATE_ENGINE_GOOGLE,
    TRANSLATE_ENGINE_OPENAI,
)
from engine.types import TranslationOutcome

logger = logging.getLogger(__name__)

LEADING_FILLER_PATTERN = re.compile(
    r"^(?:(?:uh|um|ah|er|erm|well|okay|ok|you know|i mean)\b[\s,.-]*)+",
    re.IGNORECASE,
)

QUESTION_START_WORDS = {
    "who",
    "what",
    "when",
    "where",
    "why",
    "how",
    "do",
    "does",
    "did",
    "is",
    "are",
    "was",
    "were",
    "can",
    "could",
    "would",
    "will",
    "have",
    "has",
    "had",
}

CHINESE_FILLER_PREFIXES = (
    "\u55ef\uff0c",
    "\u55ef",
    "\u5443\uff0c",
    "\u5443",
    "\u90a3\u4e2a\uff0c",
    "\u90a3\u4e2a",
    "\u4f60\u77e5\u9053\uff0c",
    "\u6211\u662f\u8bf4\uff0c",
    "\u597d\u5427\uff0c",
    "\u597d\u5427",
)


def _normalize_argos_code(code: Optional[str]) -> str:
    """Normalize language code for Argos package matching."""
    if not code:
        return "en"
    return code.split("-")[0].lower()


def is_openai_available() -> bool:
    """Whether the OpenAI translator can be enabled right now."""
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
    - google: deep-translator (GoogleTranslator), requires internet
    - argos: argostranslate, fully offline
    - openai: OpenAI API (optional)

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
                source="auto",
                target=self._google_target,
            )
            self._translator = self._google_translator
            self._engine_name = TRANSLATE_ENGINE_GOOGLE
            logger.info("Google Translate initialized: auto -> %s", self._google_target)
        except ImportError:
            logger.error("deep-translator not installed. Run: pip install deep-translator")
            raise

    def _resolve_argos_translation(self):
        """Resolve (and install if needed) Argos package for the current language pair."""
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

        logger.info("Installing Argos package: %s -> %s", source_code, target_code)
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
                f"Argos Translate package not found for {source_code} -> {target_code}"
            )

        download_path = package_to_install.download()
        argostranslate.package.install_from_path(download_path)

        translation = _find_translation()
        if translation is None:
            raise RuntimeError(
                f"Failed to initialize Argos package {source_code} -> {target_code} after install"
            )
        return translation

    def _init_argos(self):
        """Initialize Argos Translate backend."""
        try:
            self._argos_source = _normalize_argos_code(self._source_lang_code)
            self._argos_translation = self._resolve_argos_translation()
            self._translator = self._argos_translation
            self._engine_name = TRANSLATE_ENGINE_ARGOS
            logger.info(
                "Argos Translate initialized: %s -> %s",
                self._argos_source,
                _normalize_argos_code(self._argos_target),
            )
        except ImportError:
            logger.error("argostranslate not installed. Run: pip install argostranslate")
            raise

    def _init_openai(self):
        """Initialize OpenAI backend if enabled and configured."""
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
        logger.info("OpenAI Translate initialized (model=%s)", OPENAI_MODEL)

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

    def _is_chinese_target(self) -> bool:
        return self._google_target.lower().startswith("zh") or _normalize_argos_code(self._argos_target) == "zh"

    @staticmethod
    def _normalize_source_text(text: str) -> str:
        normalized = " ".join(text.strip().split())
        normalized = LEADING_FILLER_PATTERN.sub("", normalized)
        return normalized.strip(" ,.-")

    @staticmethod
    def _source_looks_question(text: str) -> bool:
        stripped = text.strip()
        if not stripped:
            return False
        if stripped.endswith("?"):
            return True
        first_word_match = re.search(r"[A-Za-z']+", stripped.lower())
        first_word = first_word_match.group(0) if first_word_match else ""
        return first_word in QUESTION_START_WORDS

    def _polish_translation(self, source_text: str, translated: str, is_final: bool) -> str:
        polished = " ".join(translated.strip().split())
        if not polished:
            return polished

        if not self._is_chinese_target():
            return polished

        punctuation_map = str.maketrans(
            {
                ",": "\uff0c",
                ".": "\u3002",
                "?": "\uff1f",
                "!": "\uff01",
                ";": "\uff1b",
                ":": "\uff1a",
            }
        )
        polished = polished.translate(punctuation_map)
        polished = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", polished)
        polished = re.sub(r"\s+([\u3001\uff0c\u3002\uff01\uff1f\uff1b\uff1a])", r"\1", polished)
        polished = re.sub(r"([\uff08\u3010\u201c\u2018])\s+", r"\1", polished)
        polished = re.sub(r"\s+([\uff09\u3011\u201d\u2019])", r"\1", polished)
        polished = re.sub(
            r"(\d+)\s*\u5206\u949f\s*(\d+)\s*\u79d2",
            lambda m: f"{m.group(1)}\u5206{m.group(2)}\u79d2",
            polished,
        )
        polished = re.sub(
            r"(\d+)\s*\u5206\s*(\d+)\s*\u79d2",
            lambda m: f"{m.group(1)}\u5206{m.group(2)}\u79d2",
            polished,
        )
        polished = re.sub(
            r"(\d+)\s*\u5206\u949f",
            lambda m: f"{m.group(1)}\u5206\u949f",
            polished,
        )
        polished = re.sub(
            r"(\d+)\s*\u79d2",
            lambda m: f"{m.group(1)}\u79d2",
            polished,
        )
        polished = re.sub(r"([\uff0c\u3002\uff01\uff1f\uff1b\uff1a]){2,}", lambda m: m.group(0)[-1], polished)

        normalized_source = self._normalize_source_text(source_text)
        if normalized_source != source_text.strip():
            for prefix in CHINESE_FILLER_PREFIXES:
                if polished.startswith(prefix):
                    polished = polished[len(prefix):].lstrip()
                    break

        if is_final and polished and polished[-1] not in "\u3002\uff01\uff1f\u2026":
            polished += "\uff1f" if self._source_looks_question(normalized_source) else "\u3002"

        return polished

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
        """Translate text with fallback chain support."""
        if not text or not text.strip():
            return TranslationOutcome(
                text="",
                engine_used=self._engine_name,
                attempted_engines=[self._engine_name],
            )

        text = text.strip()
        normalized_text = self._normalize_source_text(text) or text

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
                        translated = self._translate_google(normalized_text)
                    elif engine == TRANSLATE_ENGINE_ARGOS:
                        translated = self._translate_argos(normalized_text)
                    else:
                        translated = self._translate_openai(
                            normalized_text,
                            merged_context,
                            is_final=is_final,
                        )

                    translated = self._polish_translation(
                        normalized_text,
                        translated,
                        is_final=is_final,
                    )
                    if not translated:
                        raise RuntimeError("Empty translation result")

                    elapsed_ms = (time.time() - start) * 1000.0
                    fallback_used = engine != preferred_engine
                    if is_final:
                        self._context_window.append(normalized_text)

                    logger.debug(
                        "Translated [%s->%s] in %.1fms: '%s' -> '%s'",
                        preferred_engine,
                        engine,
                        elapsed_ms,
                        normalized_text[:50],
                        translated[:50],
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
                    logger.warning("Translation engine failed (%s)", error_text)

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
            logger.info("Switching translation engine: %s -> %s", self._engine_name, engine)
            self._init_engine(engine)

    def change_target_language(self, lang_name: str):
        """Change target language at runtime."""
        with self._lock:
            if lang_name == self._target_lang_name:
                return
            codes = TARGET_LANGUAGES.get(lang_name)
            if not codes:
                logger.error("Unknown target language: %s", lang_name)
                return
            self._target_lang_name = lang_name
            self._google_target = codes[0]
            self._argos_target = codes[1]
            logger.info("Target language changed to: %s (%s)", lang_name, codes[0])
            self._init_engine(self._engine_name)

    def change_source_language(self, source_lang: Optional[str]):
        """Change source language for language-pair specific engines."""
        with self._lock:
            self._source_lang_code = source_lang
            self._argos_source = _normalize_argos_code(source_lang)
            logger.info(
                "Source language changed to: %s",
                source_lang if source_lang else "auto",
            )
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
