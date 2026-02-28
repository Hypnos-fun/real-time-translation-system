"""
Async Pipeline Orchestrator
Connects Audio Capture → VAD → Whisper STT → Translation → UI Display.
Uses threading + Queue for producer-consumer pattern with Qt signals.
"""

import logging
import threading
import time
from queue import Queue, Empty
from typing import Optional

import numpy as np
from PySide6.QtCore import QObject, Signal

from audio.capture import AudioCapture
from audio.vad import VoiceActivityDetector
from engine.transcriber import WhisperTranscriber
from engine.translator import TextTranslator
from config import (
    AUDIO_SAMPLE_RATE,
    WHISPER_DEFAULT_MODEL,
    WHISPER_MAX_AUDIO_LENGTH_SEC,
    PIPELINE_AUDIO_QUEUE_MAXSIZE,
    TRANSLATE_DEFAULT_ENGINE,
    TARGET_LANG_DEFAULT,
    SOURCE_LANG_DEFAULT,
)

logger = logging.getLogger(__name__)


class TranslationPipeline(QObject):
    """
    Main pipeline orchestrator.
    
    Architecture:
    ┌─────────────┐    Queue    ┌──────────────┐    Queue    ┌──────────────┐
    │ AudioCapture │ ────────→ │ VAD+Whisper   │ ────────→ │ Translator   │
    │   Thread     │           │   Thread      │           │   Thread     │
    └─────────────┘            └──────────────┘            └──────────────┘
                                                                   │
                                                            Signal │
                                                                   ▼
                                                          subtitle_ready(str)
                                                          original_text(str)
                                                          status_changed(str)
    """

    # Qt Signals
    subtitle_ready = Signal(str)       # Chinese subtitle text
    original_text = Signal(str)        # English transcription
    status_changed = Signal(str)       # Pipeline status updates
    error_occurred = Signal(str)       # Error messages

    def __init__(self, parent=None):
        super().__init__(parent)

        # Pipeline components (lazy initialized)
        self._audio_capture: Optional[AudioCapture] = None
        self._vad: Optional[VoiceActivityDetector] = None
        self._transcriber: Optional[WhisperTranscriber] = None
        self._translator: Optional[TextTranslator] = None

        # Queues
        self._audio_queue: Queue = Queue(maxsize=PIPELINE_AUDIO_QUEUE_MAXSIZE)
        self._text_queue: Queue = Queue()

        # Worker threads
        self._vad_thread: Optional[threading.Thread] = None
        self._translate_thread: Optional[threading.Thread] = None

        # Control
        self._running = False
        self._model_size = WHISPER_DEFAULT_MODEL
        self._device_index: Optional[int] = None
        self._translate_engine = TRANSLATE_DEFAULT_ENGINE

    def initialize(
        self,
        model_size: str = WHISPER_DEFAULT_MODEL,
        device_index: Optional[int] = None,
        translate_engine: str = TRANSLATE_DEFAULT_ENGINE,
        source_lang: str = SOURCE_LANG_DEFAULT,
        target_lang: str = TARGET_LANG_DEFAULT,
    ):
        """
        Initialize all pipeline components.
        Call this before start() — heavy operation (model loading).
        """
        self._model_size = model_size
        self._device_index = device_index
        self._translate_engine = translate_engine

        self.status_changed.emit("Loading models...")

        try:
            # Initialize VAD
            self.status_changed.emit("Loading VAD model...")
            self._vad = VoiceActivityDetector(sample_rate=AUDIO_SAMPLE_RATE)

            # Initialize Whisper
            self.status_changed.emit(f"Loading Whisper ({model_size})...")
            self._transcriber = WhisperTranscriber(model_size=model_size, source_lang=source_lang)

            # Initialize Translator
            self.status_changed.emit(f"Loading translator ({translate_engine})...")
            self._translator = TextTranslator(engine=translate_engine, target_lang=target_lang)

            self.status_changed.emit("Ready")
            logger.info("Pipeline initialized successfully")

        except Exception as e:
            error_msg = f"Pipeline initialization failed: {e}"
            logger.error(error_msg)
            self.error_occurred.emit(error_msg)
            raise

    def start(self, device_index: Optional[int] = None, is_loopback: bool = False):
        """Start the pipeline — begin capturing and processing audio."""
        if self._running:
            logger.warning("Pipeline is already running")
            return

        if device_index is not None:
            self._device_index = device_index

        if self._transcriber is None:
            self.error_occurred.emit("Pipeline not initialized. Call initialize() first.")
            return

        self._running = True

        # Clear queues
        self._clear_queues()

        # Reset VAD state
        if self._vad:
            self._vad.reset()

        # Start audio capture
        self._audio_capture = AudioCapture(
            output_queue=self._audio_queue,
            device=self._device_index,
            sample_rate=AUDIO_SAMPLE_RATE,
            is_loopback=is_loopback,
        )
        self._audio_capture.start()

        # Start VAD + Whisper worker thread
        self._vad_thread = threading.Thread(
            target=self._vad_whisper_worker,
            name="VAD-Whisper-Worker",
            daemon=True,
        )
        self._vad_thread.start()

        # Start translation worker thread
        self._translate_thread = threading.Thread(
            target=self._translate_worker,
            name="Translate-Worker",
            daemon=True,
        )
        self._translate_thread.start()

        self.status_changed.emit("Listening...")
        logger.info("Pipeline started")

    def stop(self):
        """Stop the pipeline gracefully."""
        if not self._running:
            return

        self._running = False
        self.status_changed.emit("Stopping...")

        # Stop audio capture
        if self._audio_capture:
            self._audio_capture.stop()

        # Wait for worker threads
        if self._vad_thread and self._vad_thread.is_alive():
            self._vad_thread.join(timeout=3.0)
        if self._translate_thread and self._translate_thread.is_alive():
            self._translate_thread.join(timeout=3.0)

        self._clear_queues()
        self.status_changed.emit("Stopped")
        logger.info("Pipeline stopped")

    def _vad_whisper_worker(self):
        """
        Worker thread: accumulates audio chunks and sends to Whisper
        periodically. Uses simple energy-based speech detection instead
        of the Silero VAD model which has compatibility issues.
        
        Strategy:
        - Accumulate audio in a buffer
        - Every ~3 seconds of audio, check energy level
        - If energy > threshold (someone is talking), send to Whisper
        - If energy is low (silence), skip and clear buffer
        """
        audio_buffer: list[np.ndarray] = []
        buffer_samples = 0
        chunk_count = 0
        
        # Configuration
        min_buffer_sec = 2.0   # Minimum audio before processing
        max_buffer_sec = 8.0   # Force-process at this length
        energy_threshold = 0.001  # RMS threshold for "has audio"
        min_samples = int(min_buffer_sec * AUDIO_SAMPLE_RATE)
        max_samples = int(max_buffer_sec * AUDIO_SAMPLE_RATE)

        while self._running:
            try:
                audio_chunk = self._audio_queue.get(timeout=0.1)
            except Empty:
                # On timeout, if we have enough buffered audio, process it
                if buffer_samples >= min_samples and audio_buffer:
                    combined = np.concatenate(audio_buffer)
                    rms = np.sqrt(np.mean(combined ** 2))
                    if rms > energy_threshold:
                        logger.info(
                            f"Timeout flush: {buffer_samples/AUDIO_SAMPLE_RATE:.1f}s, rms={rms:.4f}"
                        )
                        self._process_audio(combined)
                    audio_buffer.clear()
                    buffer_samples = 0
                continue

            audio_buffer.append(audio_chunk)
            buffer_samples += len(audio_chunk)
            chunk_count += 1

            # Periodic diagnostic
            if chunk_count % 500 == 1:
                rms = np.sqrt(np.mean(audio_chunk ** 2))
                logger.info(
                    f"Pipeline: {chunk_count} chunks, "
                    f"buffer={buffer_samples/AUDIO_SAMPLE_RATE:.1f}s, "
                    f"chunk_rms={rms:.6f}"
                )

            # Check if buffer is long enough to process
            if buffer_samples >= max_samples:
                # Force process (buffer too long)
                combined = np.concatenate(audio_buffer)
                rms = np.sqrt(np.mean(combined ** 2))
                if rms > energy_threshold:
                    logger.info(
                        f"Max buffer: {buffer_samples/AUDIO_SAMPLE_RATE:.1f}s, rms={rms:.4f}"
                    )
                    self._process_audio(combined)
                else:
                    logger.debug(f"Silence skipped: rms={rms:.6f}")
                audio_buffer.clear()
                buffer_samples = 0

            elif buffer_samples >= min_samples:
                # Check if there's a natural pause (low energy in last chunk)
                last_rms = np.sqrt(np.mean(audio_chunk ** 2))
                if last_rms < energy_threshold * 0.5:
                    # Silence detected after accumulating enough audio
                    combined = np.concatenate(audio_buffer)
                    total_rms = np.sqrt(np.mean(combined ** 2))
                    if total_rms > energy_threshold:
                        logger.info(
                            f"Pause detected: {buffer_samples/AUDIO_SAMPLE_RATE:.1f}s, rms={total_rms:.4f}"
                        )
                        self._process_audio(combined)
                    audio_buffer.clear()
                    buffer_samples = 0

        # Flush remaining
        if audio_buffer:
            combined = np.concatenate(audio_buffer)
            rms = np.sqrt(np.mean(combined ** 2))
            if rms > energy_threshold and len(combined) > AUDIO_SAMPLE_RATE:
                self._process_audio(combined)

    def _process_audio(self, audio: np.ndarray):
        """Transcribe audio and push to translation queue."""
        self.status_changed.emit("Transcribing...")
        text = self._transcriber.transcribe(audio)
        if text:
            logger.info(f"Transcribed: '{text[:80]}'")
            self.original_text.emit(text)
            self._text_queue.put(text)
        self.status_changed.emit("Listening...")

    def _translate_worker(self):
        """
        Worker thread: reads English text → translates to Chinese → emits signal.
        """
        while self._running:
            try:
                text = self._text_queue.get(timeout=0.1)
            except Empty:
                continue

            self.status_changed.emit("Translating...")

            translated = self._translator.translate(text)
            if translated:
                self.subtitle_ready.emit(translated)
                logger.info(f"Subtitle: {translated}")

            self.status_changed.emit("Listening...")

        # Process remaining items
        while not self._text_queue.empty():
            try:
                text = self._text_queue.get_nowait()
                translated = self._translator.translate(text)
                if translated:
                    self.subtitle_ready.emit(translated)
            except Empty:
                break

    def _clear_queues(self):
        """Clear all queues."""
        while not self._audio_queue.empty():
            try:
                self._audio_queue.get_nowait()
            except Empty:
                break
        while not self._text_queue.empty():
            try:
                self._text_queue.get_nowait()
            except Empty:
                break

    @property
    def is_running(self) -> bool:
        return self._running

    def change_model(self, model_size: str):
        """Change Whisper model (requires restart)."""
        was_running = self._running
        if was_running:
            self.stop()

        self._model_size = model_size
        self.status_changed.emit(f"Loading Whisper ({model_size})...")
        self._transcriber.change_model(model_size)
        self.status_changed.emit("Ready")

        if was_running:
            self.start()

    def change_translate_engine(self, engine: str):
        """Switch translation engine at runtime."""
        self._translate_engine = engine
        if self._translator:
            self._translator.switch_engine(engine)

    def change_source_language(self, lang: Optional[str]):
        """Switch source language at runtime."""
        if self._transcriber:
            self._transcriber.change_source_language(lang)

    def change_target_language(self, lang_name: str):
        """Switch target language at runtime."""
        if self._translator:
            self._translator.change_target_language(lang_name)
