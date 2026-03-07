"""
Whisper Speech-to-Text Transcriber Module
Uses faster-whisper (CTranslate2) for efficient local speech recognition.
Auto-detects GPU for optimal performance.
"""

import logging
import os
import site
import sys
import time
from pathlib import Path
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
    - Auto-detect GPU (CUDA) and prefer float16 for speed
    - Fallback to CPU with int8 quantization for acceptable latency
    - Language pinned to reduce detection overhead when user selected one
    """

    _CUDA_DLL_DIRS_REGISTERED = False
    _CUDA_DLL_DIR_HANDLES = []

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

        self._register_windows_cuda_runtime_dirs()
        self._resolve_device()
        self._load_model()

    @classmethod
    def _register_windows_cuda_runtime_dirs(cls) -> list[str]:
        """Register NVIDIA wheel DLL directories for Windows CUDA inference."""
        if os.name != "nt":
            return []
        if cls._CUDA_DLL_DIRS_REGISTERED:
            return []

        site_roots: list[Path] = []
        try:
            site_roots.extend(Path(path) for path in site.getsitepackages())
        except Exception:
            pass
        try:
            user_site = site.getusersitepackages()
            if user_site:
                site_roots.append(Path(user_site))
        except Exception:
            pass

        # Cover venvs even when site helpers omit the active prefix.
        site_roots.append(Path(sys.prefix) / "Lib" / "site-packages")

        dll_dirs: list[str] = []
        seen: set[str] = set()
        for root in site_roots:
            nvidia_root = root / "nvidia"
            if not nvidia_root.is_dir():
                continue
            for candidate in nvidia_root.glob("*/bin"):
                if not candidate.is_dir():
                    continue
                resolved = str(candidate.resolve())
                if resolved in seen:
                    continue
                seen.add(resolved)
                dll_dirs.append(resolved)

        for dll_dir in dll_dirs:
            try:
                if hasattr(os, "add_dll_directory"):
                    handle = os.add_dll_directory(dll_dir)
                    cls._CUDA_DLL_DIR_HANDLES.append(handle)
            except Exception as exc:
                logger.debug("Failed to register DLL directory %s: %s", dll_dir, exc)
            os.environ["PATH"] = dll_dir + os.pathsep + os.environ.get("PATH", "")

        if dll_dirs:
            logger.info("Registered CUDA runtime DLL directories: %s", ", ".join(dll_dirs))

        cls._CUDA_DLL_DIRS_REGISTERED = True
        return dll_dirs

    def _resolve_device(self):
        """Auto-detect GPU availability and set optimal compute type."""
        if self._device == "auto":
            try:
                import ctranslate2

                cuda_compute_types = ctranslate2.get_supported_compute_types("cuda")
                if cuda_compute_types:
                    self._device = "cuda"
                    if self._compute_type == "auto":
                        if "float16" in cuda_compute_types:
                            self._compute_type = "float16"
                        elif "int8_float16" in cuda_compute_types:
                            self._compute_type = "int8_float16"
                        elif "int8" in cuda_compute_types:
                            self._compute_type = "int8"
                        else:
                            self._compute_type = "float32"
                    logger.info(
                        "GPU (CUDA) detected -> using Whisper on cuda "
                        f"(compute={self._compute_type})"
                    )
                else:
                    raise RuntimeError("No CUDA compute types available")
            except Exception as exc:
                self._device = "cpu"
                if self._compute_type == "auto":
                    self._compute_type = "int8"
                logger.info(
                    "Falling back to CPU -> using int8 quantization "
                    f"(reason: {exc})"
                )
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

    @staticmethod
    def _is_gpu_runtime_error(error: Exception) -> bool:
        message = str(error).lower()
        return any(
            token in message
            for token in (
                "cublas",
                "cudnn",
                "cuda",
                "cupti",
                "curand",
                "cufft",
            )
        )

    def _reload_on_cpu(self, reason: Exception) -> bool:
        if self._device == "cpu":
            return False

        logger.warning(
            "Whisper CUDA runtime failed (%s). Reloading model on CPU int8.",
            reason,
        )
        self._device = "cpu"
        self._compute_type = "int8"
        self._load_model()
        return True

    def _transcribe_once(
        self,
        audio: np.ndarray,
        beam_size: Optional[int],
        condition_on_previous_text: bool,
        initial_prompt: Optional[str],
        chunk_length: Optional[int],
    ) -> Optional[str]:
        start = time.time()

        segments, info = self._model.transcribe(
            audio,
            language=self._source_lang,
            beam_size=beam_size if beam_size is not None else WHISPER_BEAM_SIZE,
            vad_filter=False,
            without_timestamps=True,
            condition_on_previous_text=condition_on_previous_text,
            initial_prompt=initial_prompt,
            chunk_length=chunk_length,
        )

        texts = []
        for segment in segments:
            text = segment.text.strip()
            if text:
                texts.append(text)

        result = " ".join(texts) if texts else None

        elapsed = time.time() - start
        audio_duration = len(audio) / AUDIO_SAMPLE_RATE

        if result and audio_duration > 0:
            logger.debug(
                f"Transcribed {audio_duration:.1f}s audio in {elapsed:.2f}s "
                f"(RTF={elapsed/audio_duration:.2f}): '{result[:80]}...'"
            )

        return result

    def transcribe(
        self,
        audio: np.ndarray,
        beam_size: Optional[int] = None,
        condition_on_previous_text: bool = True,
        initial_prompt: Optional[str] = None,
        chunk_length: Optional[int] = None,
    ) -> Optional[str]:
        """
        Transcribe audio to text.

        Args:
            audio: float32 numpy array of audio samples at 16kHz

        Returns:
            Transcribed text, or None if nothing recognized.
        """
        if audio is None or len(audio) == 0:
            return None

        if audio.dtype != np.float32:
            audio = audio.astype(np.float32)

        try:
            return self._transcribe_once(
                audio,
                beam_size=beam_size,
                condition_on_previous_text=condition_on_previous_text,
                initial_prompt=initial_prompt,
                chunk_length=chunk_length,
            )
        except Exception as e:
            if self._is_gpu_runtime_error(e):
                try:
                    if self._reload_on_cpu(e):
                        return self._transcribe_once(
                            audio,
                            beam_size=beam_size,
                            condition_on_previous_text=condition_on_previous_text,
                            initial_prompt=initial_prompt,
                            chunk_length=chunk_length,
                        )
                except Exception as retry_error:
                    logger.error(f"Transcription retry on CPU failed: {retry_error}")
                    return None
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
