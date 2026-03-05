"""
Whisper Speech-to-Text Transcriber Module
Uses faster-whisper (CTranslate2) for efficient local speech recognition.
Auto-detects GPU for optimal performance.
"""

import logging
import time
from typing import Optional

import numpy as np

from config import (
    AUDIO_SAMPLE_RATE,
    WHISPER_DEFAULT_MODEL,
    WHISPER_LANGUAGE,
    WHISPER_BEAM_SIZE,
    WHISPER_MODEL_SIZES,
)

logger = logging.getLogger(__name__)


class WhisperTranscriber:
    """
    faster-whisper based speech-to-text engine.
    
    Key design decisions:
    - Auto-detect GPU (CUDA) → use float16 for speed
    - Fallback to CPU with int8 quantization for acceptable latency
    - Language pinned to English to skip language detection overhead
    """

    def __init__(
        self,
        model_size: str = WHISPER_DEFAULT_MODEL,
        device: str = "auto",
        compute_type: str = "auto",
        source_lang: Optional[str] = WHISPER_LANGUAGE,
    ):
        if model_size not in WHISPER_MODEL_SIZES:
            raise ValueError(
                f"Invalid model size '{model_size}'. Choose from: {WHISPER_MODEL_SIZES}"
            )

        self.model_size = model_size
        self._source_lang = source_lang
        self._model = None
        self._device = device
        self._compute_type = compute_type

        self._resolve_device()
        self._load_model()

    def _resolve_device(self):
        """Auto-detect GPU availability and set optimal compute type."""
        if self._device == "auto":
            try:
                import ctranslate2
                if "cuda" in ctranslate2.get_supported_compute_types("cuda"):
                    self._device = "cuda"
                    if self._compute_type == "auto":
                        self._compute_type = "float16"
                    logger.info("GPU (CUDA) detected → using float16 for Whisper")
                else:
                    raise RuntimeError("CUDA not supported")
            except Exception:
                self._device = "cpu"
                if self._compute_type == "auto":
                    self._compute_type = "int8"
                logger.info("No GPU detected → using CPU with int8 quantization")
        elif self._compute_type == "auto":
            self._compute_type = "float16" if self._device == "cuda" else "int8"

    def _load_model(self):
        """Load the faster-whisper model."""
        from faster_whisper import WhisperModel

        logger.info(
            f"Loading Whisper model '{self.model_size}' "
            f"(device={self._device}, compute={self._compute_type})..."
        )
        start = time.time()

        self._model = WhisperModel(
            self.model_size,
            device=self._device,
            compute_type=self._compute_type,
        )

        elapsed = time.time() - start
        logger.info(f"Whisper model loaded in {elapsed:.1f}s")

    def transcribe(
        self,
        audio: np.ndarray,
        beam_size: Optional[int] = None,
        condition_on_previous_text: bool = True,
        initial_prompt: Optional[str] = None,
        chunk_length: Optional[int] = None,
    ) -> Optional[str]:
        """
        Transcribe audio to English text.
        
        Args:
            audio: float32 numpy array of audio samples at 16kHz
            
        Returns:
            Transcribed text, or None if nothing recognized.
        """
        if audio is None or len(audio) == 0:
            return None

        # Ensure correct dtype
        if audio.dtype != np.float32:
            audio = audio.astype(np.float32)

        try:
            start = time.time()

            segments, info = self._model.transcribe(
                audio,
                language=self._source_lang,
                beam_size=beam_size if beam_size is not None else WHISPER_BEAM_SIZE,
                vad_filter=False,  # We already do VAD upstream
                without_timestamps=True,
                condition_on_previous_text=condition_on_previous_text,
                initial_prompt=initial_prompt,
                chunk_length=chunk_length,
            )

            # Collect all segment texts
            texts = []
            for segment in segments:
                text = segment.text.strip()
                if text:
                    texts.append(text)

            result = " ".join(texts) if texts else None

            elapsed = time.time() - start
            audio_duration = len(audio) / AUDIO_SAMPLE_RATE

            if result:
                logger.debug(
                    f"Transcribed {audio_duration:.1f}s audio in {elapsed:.2f}s "
                    f"(RTF={elapsed/audio_duration:.2f}): '{result[:80]}...'"
                )

            return result

        except Exception as e:
            logger.error(f"Transcription error: {e}")
            return None

    @property
    def device(self) -> str:
        return self._device

    @property
    def compute_type(self) -> str:
        return self._compute_type

    def change_model(self, model_size: str):
        """Hot-swap to a different model size."""
        if model_size == self.model_size:
            return
        if model_size not in WHISPER_MODEL_SIZES:
            raise ValueError(f"Invalid model size: {model_size}")
        self.model_size = model_size
        self._load_model()

    def change_source_language(self, lang: Optional[str]):
        """Change source language at runtime."""
        self._source_lang = lang
        logger.info(f"Whisper source language changed to: {lang if lang else 'auto'}")
