"""
Translation Engine Module
Supports both online (Google Translate) and offline (Argos Translate) backends.
Translates English text to Chinese (Simplified).
"""

import logging
import threading
import time
from typing import Optional

from config import (
    TRANSLATE_ENGINE_GOOGLE,
    TRANSLATE_ENGINE_ARGOS,
    TRANSLATE_DEFAULT_ENGINE,
    TARGET_LANGUAGES,
    TARGET_LANG_DEFAULT,
)

logger = logging.getLogger(__name__)


class TextTranslator:
    """
    EN → CN text translator with dual backend support.
    
    Backends:
    - 'google': deep-translator (GoogleTranslator), requires internet
    - 'argos':  argostranslate, fully offline, ONNX-based
    
    The translator is thread-safe with a simple lock.
    """

    def __init__(self, engine: str = TRANSLATE_DEFAULT_ENGINE, target_lang: str = TARGET_LANG_DEFAULT):
        self._engine_name = engine
        self._lock = threading.Lock()
        self._translator = None
        self._argos_installed = False
        self._target_lang_name = target_lang
        # Resolve language codes
        codes = TARGET_LANGUAGES.get(target_lang, ("zh-CN", "zh"))
        self._google_target = codes[0]
        self._argos_target = codes[1]

        self._init_engine(engine)

    def _init_engine(self, engine: str):
        """Initialize the selected translation engine."""
        if engine == TRANSLATE_ENGINE_GOOGLE:
            self._init_google()
        elif engine == TRANSLATE_ENGINE_ARGOS:
            self._init_argos()
        else:
            raise ValueError(f"Unknown translation engine: {engine}. Use 'google' or 'argos'.")

    def _init_google(self):
        """Initialize Google Translate backend."""
        try:
            from deep_translator import GoogleTranslator
            self._translator = GoogleTranslator(
                source="auto",  # Google automatically detects any source language
                target=self._google_target,
            )
            self._engine_name = TRANSLATE_ENGINE_GOOGLE
            logger.info(f"Google Translate initialized: auto → {self._google_target}")
        except ImportError:
            logger.error("deep-translator not installed. Run: pip install deep-translator")
            raise

    def _init_argos(self):
        """Initialize Argos Translate backend (offline)."""
        try:
            import argostranslate.package
            import argostranslate.translate

            # Check if EN→ZH package is installed (Argos only supports EN->ZH right now in this app)
            installed_languages = argostranslate.translate.get_installed_languages()
            source_lang = None
            target_lang = None

            for lang in installed_languages:
                if lang.code == "en":
                    source_lang = lang
                elif lang.code == "zh":
                    target_lang = lang

            if source_lang and target_lang:
                translation = source_lang.get_translation(target_lang)
                if translation:
                    self._translator = translation
                    self._argos_installed = True
                    self._engine_name = TRANSLATE_ENGINE_ARGOS
                    logger.info("Argos Translate engine initialized (offline)")
                    return

            # Need to download the EN→ZH package
            logger.info("Downloading Argos Translate EN→ZH package...")
            argostranslate.package.update_package_index()
            available_packages = argostranslate.package.get_available_packages()

            package_to_install = None
            for pkg in available_packages:
                if (pkg.from_code == "en" and
                        pkg.to_code == "zh"):
                    package_to_install = pkg
                    break

            if package_to_install is None:
                raise RuntimeError("Argos Translate package for en→zh not found")

            download_path = package_to_install.download()
            argostranslate.package.install_from_path(download_path)

            # Re-initialize
            installed_languages = argostranslate.translate.get_installed_languages()
            for lang in installed_languages:
                if lang.code == "en":
                    source_lang = lang
                elif lang.code == "zh":
                    target_lang = lang

            if source_lang and target_lang:
                self._translator = source_lang.get_translation(target_lang)
                self._argos_installed = True
                self._engine_name = TRANSLATE_ENGINE_ARGOS
                logger.info("Argos Translate EN→ZH package installed and ready")
            else:
                raise RuntimeError("Failed to initialize Argos Translate after package install")

        except ImportError:
            logger.error("argostranslate not installed. Run: pip install argostranslate")
            raise

    def translate(self, text: str) -> Optional[str]:
        """
        Translate English text to Chinese.
        
        Args:
            text: English text to translate
            
        Returns:
            Chinese (Simplified) translation, or None on failure
        """
        if not text or not text.strip():
            return None

        text = text.strip()

        with self._lock:
            try:
                start = time.time()

                if self._engine_name == TRANSLATE_ENGINE_GOOGLE:
                    result = self._translator.translate(text)
                elif self._engine_name == TRANSLATE_ENGINE_ARGOS:
                    result = self._translator.translate(text)
                else:
                    return None

                elapsed = time.time() - start
                logger.debug(
                    f"Translated in {elapsed:.2f}s [{self._engine_name}]: "
                    f"'{text[:50]}' → '{result[:50] if result else ''}'"
                )
                return result

            except Exception as e:
                logger.error(f"Translation error ({self._engine_name}): {e}")
                # If Google fails, try to fallback to returning original
                return f"[Translation Error] {text}"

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

    @property
    def engine_name(self) -> str:
        return self._engine_name

    @property
    def target_lang_name(self) -> str:
        return self._target_lang_name

    @property
    def is_online(self) -> bool:
        return self._engine_name == TRANSLATE_ENGINE_GOOGLE
