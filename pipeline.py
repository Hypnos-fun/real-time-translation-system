"""
Async Pipeline Orchestrator
Connects Audio Capture → Silero VAD → Whisper STT → Translation → UI Display.
Uses threading + Queue producer-consumer pattern with Qt signals.
"""

import logging
import re
import threading
import time
from queue import Empty, Full, Queue
from typing import Optional

import numpy as np
from PySide6.QtCore import QObject, Signal

from audio.capture import AudioCapture
from audio.vad import VoiceActivityDetector
from config import (
    AUDIO_SAMPLE_RATE,
    LATENCY_PROFILE_DEFAULT,
    LATENCY_PROFILES,
    PIPELINE_AUDIO_BACKLOG_HARD_LIMIT,
    PIPELINE_AUDIO_BACKLOG_RECOVER_TO,
    PIPELINE_AUDIO_QUEUE_MAXSIZE,
    PIPELINE_ENERGY_FALLBACK_MIN_SEC,
    PIPELINE_ENERGY_FALLBACK_RMS,
    PIPELINE_FRAGMENT_HOLD_MS,
    PIPELINE_FRAGMENT_DANGLING_MAX_DURATION_SEC,
    PIPELINE_FRAGMENT_MAX_DURATION_SEC,
    PIPELINE_FRAGMENT_MAX_WORDS,
    PIPELINE_FRAGMENT_MERGE_ENABLED,
    PIPELINE_NO_VAD_ENABLE_PARTIAL,
    PIPELINE_NO_VAD_ENABLE_CONNECTOR_CUT,
    PIPELINE_NO_VAD_CONNECTOR_COOLDOWN_MS,
    PIPELINE_NO_VAD_CONNECTOR_MIN_WORDS,
    PIPELINE_NO_VAD_FINAL_SEC,
    PIPELINE_NO_VAD_MIN_SEG_SEC,
    PIPELINE_NO_VAD_PAUSE_MS,
    PIPELINE_NO_VAD_SEMANTIC_PROBE_MS,
    PIPELINE_NO_VAD_SEMANTIC_TAIL_SEC,
    PIPELINE_NO_VAD_SILENCE_RMS_FLOOR,
    PIPELINE_NO_VAD_SILENCE_RMS_RATIO,
    PIPELINE_PARTIAL_MIN_AUDIO_SEC,
    PIPELINE_PARTIAL_SKIP_WHEN_AUDIO_QSIZE,
    PIPELINE_STT_QUEUE_MAXSIZE,
    PIPELINE_TEXT_QUEUE_MAXSIZE,
    SOURCE_LANG_DEFAULT,
    SOURCE_LANGUAGES,
    TARGET_LANG_DEFAULT,
    TRANSLATE_DEFAULT_ENGINE,
    VAD_MODE_DEFAULT,
    VAD_MODE_DISABLED,
    VAD_MODE_HYBRID,
    VAD_MODES,
    VAD_MAX_SEGMENT_MS,
    VAD_THRESHOLD,
    WHISPER_DEFAULT_MODEL,
    WHISPER_LANGUAGE,
)
from engine.transcriber import WhisperTranscriber
from engine.translator import TextTranslator
from engine.types import TranscriptEvent, TranslationEvent

logger = logging.getLogger(__name__)

# Known Whisper hallucination phrases that appear on short/silent audio.
# These are output by the model when it has insufficient speech signal.
WHISPER_HALLUCINATION_PHRASES = {
    "thank you", "thanks", "thank you.", "thanks.",
    "thanks for watching", "thanks for watching.",
    "thanks for watching!",
    "thank you for watching", "thank you for watching.",
    "thank you for watching!",
    "please subscribe", "please subscribe.",
    "like and subscribe", "like and subscribe.",
    "see you next time", "see you next time.",
    "bye", "bye.", "bye bye", "bye bye.",
    "you", "you.", "i", "the", "a", "an", "is", "it",
    "so", "and", "but", "or", "no", "yes",
    "hmm", "um", "uh", "ah", "oh",
    "...", "..", ".",
    "♪", "♪♪", "♪ ♪",
    "music", "music playing",
    "(music)", "[music]", "(Music)", "[Music]",
    "subtitle", "subtitles", "captions",
    "foreign", "(foreign)",
}

NO_VAD_CONNECTOR_PHRASES = (
    "so",
    "but",
    "and then",
    "however",
    "well",
    "you know",
    "i mean",
    "therefore",
)

LEADING_DISFLUENCY_PATTERN = re.compile(
    r"^(?:(?:uh|um|ah|er|erm|well|okay|ok)\b[\s,.-]*)+",
    re.IGNORECASE,
)

DANGLING_TAIL_WORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "because",
    "be",
    "been",
    "being",
    "but",
    "by",
    "can",
    "could",
    "did",
    "do",
    "does",
    "for",
    "from",
    "had",
    "has",
    "have",
    "if",
    "in",
    "into",
    "is",
    "kind",
    "of",
    "on",
    "or",
    "so",
    "sort",
    "than",
    "that",
    "the",
    "then",
    "this",
    "to",
    "was",
    "were",
    "which",
    "while",
    "with",
    "would",
}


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

    # Legacy Qt Signals (final results only)
    subtitle_ready = Signal(str)
    original_text = Signal(str)
    status_changed = Signal(str)
    error_occurred = Signal(str)

    # New structured event signals
    original_partial = Signal(object)    # TranscriptEvent
    subtitle_partial = Signal(object)    # TranslationEvent
    segment_finalized = Signal(object)   # TranscriptEvent (final)
    subtitle_finalized = Signal(object)  # TranslationEvent (final)
    metrics_updated = Signal(object)     # dict
    engine_fallback = Signal(object)     # dict

    def __init__(self, parent=None):
        super().__init__(parent)

        # Pipeline components (lazy initialized)
        self._audio_capture: Optional[AudioCapture] = None
        self._vad: Optional[VoiceActivityDetector] = None
        self._transcriber: Optional[WhisperTranscriber] = None
        self._translator: Optional[TextTranslator] = None

        # Queues
        self._audio_queue: Queue = Queue(maxsize=PIPELINE_AUDIO_QUEUE_MAXSIZE)
        self._text_queue: Queue = Queue(maxsize=PIPELINE_TEXT_QUEUE_MAXSIZE)
        self._stt_queue: Queue = Queue(maxsize=PIPELINE_STT_QUEUE_MAXSIZE)

        # Worker threads
        self._vad_thread: Optional[threading.Thread] = None
        self._stt_thread: Optional[threading.Thread] = None
        self._translate_thread: Optional[threading.Thread] = None

        # STT busy flag — tells VAD worker to skip redundant partial emissions
        self._stt_busy = False

        # Control
        self._running = False
        self._model_size = WHISPER_DEFAULT_MODEL
        self._device_index: Optional[int] = None
        self._is_loopback = False
        self._translate_engine = TRANSLATE_DEFAULT_ENGINE
        self._source_lang: Optional[str] = WHISPER_LANGUAGE
        self._target_lang: str = TARGET_LANG_DEFAULT
        self._latency_profile_name = LATENCY_PROFILE_DEFAULT
        self._latency_profile = LATENCY_PROFILES[self._latency_profile_name]
        self._vad_mode = VAD_MODE_DEFAULT

        # Segment state for partial/final event grouping
        self._segment_counter = 0
        self._active_segment_id: Optional[int] = None
        self._active_segment_start_ms = 0
        self._last_partial_emit_ms = 0
        self._last_partial_text = ""
        self._last_audio_metric_emit_ms = 0
        self._energy_fallback_chunks: list[np.ndarray] = []
        self._energy_fallback_samples = 0
        self._no_vad_chunks: list[np.ndarray] = []
        self._no_vad_samples = 0
        self._no_vad_silence_samples = 0
        self._no_vad_rms_ema = 0.0
        self._no_vad_last_probe_ms = 0
        self._no_vad_semantic_hint = ""
        self._no_vad_last_connector_cut_ms = 0
        self._no_vad_last_connector_cut_ms = 0
        self._last_partial_stt_ms = 0.0
        self._audio_backpressure_warned = False
        self._pending_fragment: Optional[dict] = None

    @staticmethod
    def _resolve_source_lang(source_lang: Optional[str]) -> Optional[str]:
        if source_lang in SOURCE_LANGUAGES:
            return SOURCE_LANGUAGES[source_lang]
        return source_lang

    def initialize(
        self,
        model_size: str = WHISPER_DEFAULT_MODEL,
        device_index: Optional[int] = None,
        translate_engine: str = TRANSLATE_DEFAULT_ENGINE,
        source_lang: Optional[str] = SOURCE_LANG_DEFAULT,
        target_lang: str = TARGET_LANG_DEFAULT,
        latency_profile: str = LATENCY_PROFILE_DEFAULT,
        vad_mode: str = VAD_MODE_DEFAULT,
    ):
        """
        Initialize all pipeline components.
        Call this before start() — heavy operation (model loading).
        """
        self._model_size = model_size
        self._device_index = device_index
        self._translate_engine = translate_engine
        self._source_lang = self._resolve_source_lang(source_lang)
        self._target_lang = target_lang
        self.change_latency_profile(latency_profile, reinitialize=False)
        self.change_vad_mode(vad_mode)

        self.status_changed.emit("Loading models...")

        try:
            # Initialize VAD only when VAD mode is enabled.
            if self._vad_mode == VAD_MODE_DISABLED:
                self._vad = None
            else:
                if self._vad is None:
                    self.status_changed.emit("Loading VAD model...")
                    self._vad = VoiceActivityDetector(
                        sample_rate=AUDIO_SAMPLE_RATE,
                        threshold=VAD_THRESHOLD,
                        min_silence_duration_ms=self._latency_profile["vad_min_silence_ms"],
                        max_segment_duration_ms=self._latency_profile.get(
                            "vad_max_segment_ms",
                            VAD_MAX_SEGMENT_MS,
                        ),
                    )
                else:
                    self._vad.reset()
                    self._vad.set_min_silence_duration(self._latency_profile["vad_min_silence_ms"])
                    self._vad.set_max_segment_duration(
                        self._latency_profile.get("vad_max_segment_ms", VAD_MAX_SEGMENT_MS)
                    )

            # Initialize Whisper
            self.status_changed.emit(f"Loading Whisper ({model_size})...")
            self._transcriber = WhisperTranscriber(
                model_size=model_size,
                source_lang=self._source_lang,
            )

            # Initialize Translator
            self.status_changed.emit(f"Loading translator ({translate_engine})...")
            self._translator = TextTranslator(
                engine=translate_engine,
                target_lang=target_lang,
                source_lang=self._source_lang,
            )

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
        self._is_loopback = is_loopback

        if self._transcriber is None or self._translator is None:
            self.error_occurred.emit("Pipeline not initialized. Call initialize() first.")
            return

        self._running = True
        self._reset_segment_state()

        # Clear queues
        self._clear_queues()

        # Reset VAD state
        if self._vad_mode != VAD_MODE_DISABLED and self._vad is None:
            self.status_changed.emit("Loading VAD model...")
            self._vad = VoiceActivityDetector(
                sample_rate=AUDIO_SAMPLE_RATE,
                threshold=VAD_THRESHOLD,
                min_silence_duration_ms=self._latency_profile["vad_min_silence_ms"],
                max_segment_duration_ms=self._latency_profile.get(
                    "vad_max_segment_ms",
                    VAD_MAX_SEGMENT_MS,
                ),
            )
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

        # Start audio + VAD consumer thread (NEVER blocks on Whisper)
        self._vad_thread = threading.Thread(
            target=self._audio_vad_worker,
            name="Audio-VAD-Worker",
            daemon=True,
        )
        self._vad_thread.start()

        # Start STT worker thread (runs Whisper independently)
        self._stt_thread = threading.Thread(
            target=self._stt_worker,
            name="STT-Worker",
            daemon=True,
        )
        self._stt_thread.start()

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

        # Stop audio capture first to stop enqueueing new chunks.
        if self._audio_capture:
            capture = self._audio_capture
            self._audio_capture = None
            done = threading.Event()

            def _safe_capture_stop():
                try:
                    capture.stop()
                finally:
                    done.set()

            threading.Thread(target=_safe_capture_stop, daemon=True).start()
            if not done.wait(timeout=1.8):
                logger.warning("Audio capture stop timed out; continuing pipeline shutdown")

        # Wait for worker threads.
        if self._vad_thread and self._vad_thread.is_alive():
            self._vad_thread.join(timeout=2.0)
        if self._stt_thread and self._stt_thread.is_alive():
            self._stt_thread.join(timeout=3.0)
        if self._translate_thread and self._translate_thread.is_alive():
            self._translate_thread.join(timeout=3.0)

        self._clear_queues()
        self._reset_segment_state()
        self.status_changed.emit("Stopped")
        logger.info("Pipeline stopped")

    def _reset_segment_state(self):
        self._active_segment_id = None
        self._active_segment_start_ms = 0
        self._last_partial_emit_ms = 0
        self._last_partial_text = ""
        self._last_partial_stt_ms = 0.0
        self._energy_fallback_chunks.clear()
        self._energy_fallback_samples = 0
        self._no_vad_chunks.clear()
        self._no_vad_samples = 0
        self._no_vad_silence_samples = 0
        self._no_vad_rms_ema = 0.0
        self._no_vad_last_probe_ms = 0
        self._no_vad_semantic_hint = ""

    def _drain_stale_audio(self):
        """Drain all stale audio from the queue after a blocking operation.

        When Whisper transcription blocks the worker for 1-3+ seconds,
        audio chunks keep accumulating in _audio_queue.  These chunks
        are OLD — they contain audio from before/during the previous
        segment.  If we process them, VAD will find "speech" in old
        audio and Whisper will produce the same text again, making the
        UI appear to loop on the first sentence.

        Solution: discard everything in the queue so the worker starts
        fresh with only new real-time audio.
        """
        drained = 0
        while not self._audio_queue.empty():
            try:
                self._audio_queue.get_nowait()
                drained += 1
            except Empty:
                break
        if drained > 0:
            logger.debug(f"Drained {drained} stale audio chunks from queue")
        # Also reset VAD state so it doesn't carry over
        if self._vad:
            self._vad.reset()
        self.status_changed.emit("Listening...")

    def _can_emit_partial(self) -> bool:
        """Gate partial STT to protect real-time throughput under load."""
        if self._stt_busy:
            return False
        if not self._stt_queue.empty():
            return False
        return self._audio_queue.qsize() < PIPELINE_PARTIAL_SKIP_WHEN_AUDIO_QSIZE

    def _stt_beam_size(self, *, is_partial: bool) -> int:
        if is_partial:
            return 1

        beam = max(1, int(self._latency_profile["beam_size"]))
        if (
            self._transcriber is not None
            and getattr(self._transcriber, "device", None) == "cpu"
        ):
            return min(beam, 2)
        return beam

    def _shed_audio_backlog_if_needed(self):
        """Drop stale buffered chunks when the consumer is far behind real-time."""
        qsize = self._audio_queue.qsize()
        if qsize < PIPELINE_AUDIO_BACKLOG_HARD_LIMIT:
            self._audio_backpressure_warned = False
            return

        dropped = 0
        while self._audio_queue.qsize() > PIPELINE_AUDIO_BACKLOG_RECOVER_TO:
            try:
                self._audio_queue.get_nowait()
                dropped += 1
            except Empty:
                break

        if dropped <= 0:
            return

        if not self._audio_backpressure_warned:
            logger.warning(
                "Audio backlog exceeded limit (qsize=%s). Dropped %s stale chunks to recover.",
                qsize,
                dropped,
            )
            self._audio_backpressure_warned = True

        # Reset segment state after dropping buffered audio to avoid mixing old/new chunks.
        self._reset_segment_state()
        if self._vad is not None:
            self._vad.reset()

    def _get_or_create_active_segment(self, now_ms: int) -> int:
        if self._active_segment_id is None:
            self._segment_counter += 1
            self._active_segment_id = self._segment_counter
            self._active_segment_start_ms = now_ms
            self._last_partial_emit_ms = 0
            self._last_partial_text = ""
        return self._active_segment_id

    def _enqueue_text_task(self, task: dict, force: bool = False):
        """
        Queue translation tasks.
        Partial tasks are dropped when queue is saturated to keep latency stable.
        Final tasks are always preserved.
        """
        if force:
            try:
                self._text_queue.put_nowait(task)
            except Full:
                try:
                    # Drop one oldest pending item to make room for final result.
                    self._text_queue.get_nowait()
                except Empty:
                    pass
                try:
                    self._text_queue.put_nowait(task)
                except Full:
                    logger.warning("Text queue is saturated; dropped one final translation task")
            return

        try:
            self._text_queue.put_nowait(task)
        except Full:
            logger.debug("Dropping stale partial translation task due to full queue")

    def _emit_partial_if_due(self, now_ms: int):
        if self._transcriber is None:
            return
        if not self._can_emit_partial():
            return

        emit_interval_ms = int(self._latency_profile["partial_emit_ms"])
        if self._last_partial_stt_ms > 0:
            # Keep partial cadence slower than measured decode latency.
            emit_interval_ms = max(emit_interval_ms, int(self._last_partial_stt_ms * 1.2))
        if (now_ms - self._last_partial_emit_ms) < emit_interval_ms:
            return

        partial_audio: Optional[np.ndarray] = None
        if self._vad_mode == VAD_MODE_DISABLED:
            if self._no_vad_samples <= 0:
                return
            max_samples = int(float(self._latency_profile["rolling_window_sec"]) * AUDIO_SAMPLE_RATE)
            partial_audio = self._concat_tail(self._no_vad_chunks, max_samples)
            if partial_audio is None:
                return
        else:
            if self._vad is None or not self._vad.is_speaking:
                return
            partial_audio = self._vad.peek_current_speech(
                max_seconds=float(self._latency_profile["rolling_window_sec"])
            )
            if partial_audio is None:
                return

        if len(partial_audio) < int(PIPELINE_PARTIAL_MIN_AUDIO_SEC * AUDIO_SAMPLE_RATE):
            return

        segment_id = self._get_or_create_active_segment(now_ms)
        self._emit_partial_from_audio(partial_audio, segment_id, now_ms)

    @staticmethod
    def _concat_tail(chunks: list[np.ndarray], max_samples: int) -> Optional[np.ndarray]:
        if not chunks:
            return None
        audio = np.concatenate(chunks)
        if max_samples > 0 and len(audio) > max_samples:
            audio = audio[-max_samples:]
        return audio

    @staticmethod
    def _is_hallucination(text: str) -> bool:
        """Detect Whisper hallucination output.

        Whisper tends to produce short, meaningless outputs when the audio
        is too short, silent, or contains only music/noise.  Filtering
        these early prevents the UI from getting stuck on a single letter.
        """
        if not text:
            return True

        stripped = text.strip()
        if not stripped:
            return True

        # Single character or very short outputs are almost always hallucinations
        if len(stripped) <= 2:
            return True

        # Pure punctuation / symbols
        import re
        if re.fullmatch(r'[\W_]+', stripped):
            return True

        # Known hallucination phrases (case-insensitive)
        if stripped.lower().rstrip('.!?,') in WHISPER_HALLUCINATION_PHRASES:
            return True
        if stripped.lower() in WHISPER_HALLUCINATION_PHRASES:
            return True

        # Repetitive single-word output (e.g. "the the the")
        words = stripped.split()
        if len(words) >= 2 and len(set(w.lower() for w in words)) == 1:
            return True

        return False

    @staticmethod
    def _text_similarity(a: str, b: str) -> float:
        """Simple word-overlap similarity ratio (0.0 - 1.0)."""
        if not a or not b:
            return 0.0
        words_a = set(a.lower().split())
        words_b = set(b.lower().split())
        if not words_a or not words_b:
            return 0.0
        intersection = words_a & words_b
        return len(intersection) / max(len(words_a), len(words_b))

    @staticmethod
    def _normalize_transcript_text(text: str) -> str:
        normalized = " ".join(text.strip().split())
        normalized = LEADING_DISFLUENCY_PATTERN.sub("", normalized)
        return normalized.strip(" ,.-")

    @staticmethod
    def _last_lexical_word(text: str) -> str:
        tokens = re.findall(r"[A-Za-z']+", text.lower())
        return tokens[-1] if tokens else ""

    @classmethod
    def _has_dangling_tail(cls, text: str) -> bool:
        last_word = cls._last_lexical_word(text)
        return last_word in DANGLING_TAIL_WORDS if last_word else False

    @classmethod
    def _is_partial_readable(cls, text: str) -> bool:
        if not text:
            return False

        normalized = cls._normalize_transcript_text(text)
        words = normalized.split()
        if len(words) < 3:
            return False
        if cls._has_dangling_tail(normalized):
            return False
        if normalized.endswith((".", "?", "!", ",")):
            return True
        return len(words) >= 5

    @staticmethod
    def _should_cut_on_connector(text: str) -> bool:
        """Whether text suggests a discourse boundary for smart no-VAD segmentation."""
        if not text:
            return False
        lowered = text.strip().lower()
        words = lowered.split()
        if len(words) < PIPELINE_NO_VAD_CONNECTOR_MIN_WORDS:
            return False

        if lowered.endswith((".", "?", "!", ",")):
            return True

        tail = " ".join(words[-12:])
        for phrase in NO_VAD_CONNECTOR_PHRASES:
            if phrase in tail:
                return True
        return False

    def _probe_no_vad_semantic(self, now_ms: int):
        """Low-frequency semantic probe used by no-VAD smart boundary logic."""
        if not PIPELINE_NO_VAD_ENABLE_CONNECTOR_CUT:
            return
        if self._transcriber is None or self._stt_busy or not self._stt_queue.empty():
            return
        if self._audio_queue.qsize() >= PIPELINE_PARTIAL_SKIP_WHEN_AUDIO_QSIZE:
            return
        if (now_ms - self._no_vad_last_probe_ms) < int(PIPELINE_NO_VAD_SEMANTIC_PROBE_MS):
            return
        if self._no_vad_samples < int(0.9 * AUDIO_SAMPLE_RATE):
            return

        semantic_audio = self._concat_tail(
            self._no_vad_chunks,
            int(float(PIPELINE_NO_VAD_SEMANTIC_TAIL_SEC) * AUDIO_SAMPLE_RATE),
        )
        if semantic_audio is None or len(semantic_audio) < int(0.6 * AUDIO_SAMPLE_RATE):
            return

        self._no_vad_last_probe_ms = now_ms
        try:
            hint = self._transcriber.transcribe(
                semantic_audio,
                beam_size=1,
                condition_on_previous_text=False,
            )
        except Exception as e:
            logger.debug(f"No-VAD semantic probe failed: {e}")
            return

        if not hint:
            return
        hint = hint.strip()
        if not hint or self._is_hallucination(hint):
            return
        self._no_vad_semantic_hint = hint

    def _emit_partial_from_audio(self, partial_audio: np.ndarray, segment_id: int, now_ms: int):
        if self._transcriber is None:
            return
        transcribe_start = time.time()
        text = self._transcriber.transcribe(
            partial_audio,
            beam_size=self._stt_beam_size(is_partial=True),
            condition_on_previous_text=False,
        )
        stt_elapsed_ms = (time.time() - transcribe_start) * 1000.0
        self._last_partial_stt_ms = stt_elapsed_ms
        self._last_partial_emit_ms = now_ms

        if not text:
            return
        text = self._normalize_transcript_text(text)
        if not text:
            return

        # Filter hallucinations
        if self._is_hallucination(text):
            logger.debug(f"Filtered hallucination partial: '{text}'")
            return
        if not self._is_partial_readable(text):
            return

        # Skip if too similar to last partial (avoids visual stutter)
        if text == self._last_partial_text:
            return
        if self._last_partial_text and self._text_similarity(text, self._last_partial_text) > 0.90:
            return

        if self._vad_mode == VAD_MODE_DISABLED:
            self._no_vad_semantic_hint = text

        self._last_partial_text = text
        event = TranscriptEvent(
            segment_id=segment_id,
            is_final=False,
            text=text,
            start_ms=self._active_segment_start_ms,
            end_ms=now_ms,
            latency_ms=stt_elapsed_ms,
        )
        self.original_partial.emit(event)
        self.metrics_updated.emit(
            {
                "type": "stt_partial",
                "segment_id": segment_id,
                "latency_ms": stt_elapsed_ms,
            }
        )
        self._enqueue_text_task({"event": event, "is_final": False})

    def _process_final_segment(self, audio: np.ndarray, now_ms: int):
        """Enqueue a completed speech segment for STT processing.

        This method does NOT call Whisper directly. It puts audio into
        _stt_queue for the separate _stt_worker thread so the audio/VAD
        worker stays responsive.
        """
        if self._transcriber is None:
            return

        task = {
            "audio": audio,
            "now_ms": now_ms,
        }
        try:
            self._stt_queue.put_nowait(task)
        except Full:
            merged = False
            try:
                oldest = self._stt_queue.get_nowait()
                old_audio = oldest.get("audio")
                old_now_ms = oldest.get("now_ms", now_ms)
                if isinstance(old_audio, np.ndarray) and len(old_audio) > 0:
                    merged_audio = np.concatenate([old_audio, audio]).astype(np.float32, copy=False)
                    max_merge_samples = AUDIO_SAMPLE_RATE * 12
                    if len(merged_audio) > max_merge_samples:
                        merged_audio = merged_audio[-max_merge_samples:]
                    self._stt_queue.put_nowait(
                        {
                            "audio": merged_audio,
                            "now_ms": old_now_ms,
                        }
                    )
                    merged = True
            except (Empty, Full, Exception):
                merged = False

            if merged:
                logger.warning("STT queue full; merged one pending segment to avoid hard drop")
            else:
                logger.warning("STT queue full; dropping one speech segment")

        self._reset_segment_state()

    @staticmethod
    def _count_words(text: str) -> int:
        return len([w for w in text.strip().split() if w])

    @staticmethod
    def _is_sentence_closed(text: str) -> bool:
        return text.rstrip().endswith((".", "!", "?", "。", "！", "？", "…"))

    def _should_hold_fragment(self, text: str, audio: np.ndarray) -> bool:
        """Whether a short final transcript should wait for merge with next segment."""
        if not PIPELINE_FRAGMENT_MERGE_ENABLED:
            return False
        normalized = self._normalize_transcript_text(text)
        if not normalized or self._is_sentence_closed(normalized):
            return False
        duration_sec = len(audio) / AUDIO_SAMPLE_RATE if isinstance(audio, np.ndarray) else 0.0
        if self._has_dangling_tail(normalized):
            return duration_sec <= float(PIPELINE_FRAGMENT_DANGLING_MAX_DURATION_SEC)
        if self._count_words(normalized) > int(PIPELINE_FRAGMENT_MAX_WORDS):
            return False
        return duration_sec <= float(PIPELINE_FRAGMENT_MAX_DURATION_SEC)

    def _emit_final_stt_event(
        self,
        *,
        text: str,
        audio: np.ndarray,
        now_ms: int,
        stt_elapsed_ms: float,
        merged_fragment: bool,
    ):
        """Emit final STT + quality metrics and enqueue translation."""
        segment_id = self._get_or_create_active_segment(now_ms)
        event = TranscriptEvent(
            segment_id=segment_id,
            is_final=True,
            text=text,
            start_ms=now_ms,
            end_ms=int(time.time() * 1000),
            latency_ms=stt_elapsed_ms,
        )
        self.original_text.emit(text)
        self.segment_finalized.emit(event)
        self.metrics_updated.emit(
            {
                "type": "stt_final",
                "segment_id": segment_id,
                "latency_ms": stt_elapsed_ms,
            }
        )
        words = self._count_words(text)
        duration_sec = len(audio) / AUDIO_SAMPLE_RATE if isinstance(audio, np.ndarray) else 0.0
        self.metrics_updated.emit(
            {
                "type": "segment_quality",
                "segment_id": segment_id,
                "words": words,
                "duration_sec": duration_sec,
                "merged_fragment": bool(merged_fragment),
                "mode": self._vad_mode,
            }
        )
        self._enqueue_text_task({"event": event, "is_final": True}, force=True)

    def _flush_pending_fragment_if_due(self, force: bool = False):
        if self._pending_fragment is None:
            return

        age_ms = int(time.time() * 1000) - int(self._pending_fragment["hold_since_ms"])
        if not force and age_ms < int(PIPELINE_FRAGMENT_HOLD_MS):
            return

        pending = self._pending_fragment
        self._pending_fragment = None
        self._emit_final_stt_event(
            text=pending["text"],
            audio=pending["audio"],
            now_ms=pending["now_ms"],
            stt_elapsed_ms=pending["stt_elapsed_ms"],
            merged_fragment=False,
        )

    def _stt_worker(self):
        """Worker thread: runs Whisper on speech segments from _stt_queue.

        This thread is completely independent of the audio/VAD worker.
        It can take as long as needed for Whisper inference without
        blocking audio consumption.
        """
        while self._running or not self._stt_queue.empty() or self._pending_fragment is not None:
            try:
                task = self._stt_queue.get(timeout=0.1)
            except Empty:
                self._flush_pending_fragment_if_due(
                    force=(not self._running and self._stt_queue.empty())
                )
                continue

            if self._transcriber is None:
                continue

            audio = task["audio"]
            now_ms = task["now_ms"]
            merged_fragment = False
            carried_elapsed_ms = 0.0

            # Merge with pending short fragment if still within hold window.
            if PIPELINE_FRAGMENT_MERGE_ENABLED and self._pending_fragment is not None:
                pending_age_ms = int(time.time() * 1000) - int(self._pending_fragment["hold_since_ms"])
                if pending_age_ms <= int(PIPELINE_FRAGMENT_HOLD_MS):
                    pending = self._pending_fragment
                    self._pending_fragment = None
                    try:
                        audio = np.concatenate([pending["audio"], audio]).astype(np.float32, copy=False)
                    except Exception:
                        audio = task["audio"]
                    now_ms = int(pending["now_ms"])
                    carried_elapsed_ms = float(pending["stt_elapsed_ms"])
                    merged_fragment = True
                else:
                    self._flush_pending_fragment_if_due(force=True)

            self._stt_busy = True
            self._get_or_create_active_segment(now_ms)
            self.status_changed.emit("Transcribing...")

            try:
                transcribe_start = time.time()
                text = self._transcriber.transcribe(
                    audio,
                    beam_size=self._stt_beam_size(is_partial=False),
                    condition_on_previous_text=True,
                )
                stt_elapsed_ms = (time.time() - transcribe_start) * 1000.0
                stt_elapsed_ms += carried_elapsed_ms

                if text:
                    text = self._normalize_transcript_text(text)

                    if self._is_hallucination(text):
                        logger.debug(f"Filtered hallucination final: '{text}'")
                        continue

                    should_hold = self._should_hold_fragment(text, audio) and (not merged_fragment)
                    if should_hold:
                        self._pending_fragment = {
                            "text": text,
                            "audio": audio,
                            "now_ms": now_ms,
                            "stt_elapsed_ms": stt_elapsed_ms,
                            "hold_since_ms": int(time.time() * 1000),
                        }
                    else:
                        self._emit_final_stt_event(
                            text=text,
                            audio=audio,
                            now_ms=now_ms,
                            stt_elapsed_ms=stt_elapsed_ms,
                            merged_fragment=merged_fragment,
                        )
            except Exception as e:
                logger.error(f"STT worker error: {e}")
            finally:
                self._stt_busy = False
                self._reset_segment_state()
                self.status_changed.emit("Listening...")

    def _audio_vad_worker(self):
        """
        Worker thread: continuously consumes audio + runs VAD.
        NEVER calls Whisper directly — speech segments go to _stt_queue.
        This thread must never block for long operations.
        """
        while self._running:
            try:
                audio_chunk = self._audio_queue.get(timeout=0.05)
            except Empty:
                if self._can_emit_partial():
                    self._emit_partial_if_due(int(time.time() * 1000))
                continue

            try:
                if self._vad_mode != VAD_MODE_DISABLED:
                    self._shed_audio_backlog_if_needed()
                now_ms = int(time.time() * 1000)
                if self._vad_mode == VAD_MODE_DISABLED:
                    self._consume_no_vad_chunk(audio_chunk, now_ms)
                    continue

                if self._vad is None:
                    continue

                final_segment = self._vad.process(audio_chunk)
                chunk_rms = (
                    float(np.sqrt(np.mean(np.square(audio_chunk.astype(np.float32)))))
                    if len(audio_chunk) > 0
                    else 0.0
                )
                if len(audio_chunk) > 0 and (now_ms - self._last_audio_metric_emit_ms) >= 250:
                    self.metrics_updated.emit(
                        {
                            "type": "audio_level",
                            "rms": chunk_rms,
                            "vad_active": bool(self._vad.is_speaking),
                            "vad_prob": float(self._vad.last_speech_prob),
                            "vad_energy_threshold": float(self._vad.last_energy_threshold),
                            "vad_energy_fallback": bool(self._vad.last_used_energy_fallback),
                        }
                    )
                    self._last_audio_metric_emit_ms = now_ms

                # Hybrid mode keeps the energy fallback path.
                if self._vad_mode == VAD_MODE_HYBRID and (not self._vad.is_speaking) and final_segment is None:
                    adaptive_fallback_rms = max(
                        PIPELINE_ENERGY_FALLBACK_RMS * 0.60,
                        float(self._vad.last_energy_threshold) * 0.95,
                    )
                    if chunk_rms >= adaptive_fallback_rms:
                        self._energy_fallback_chunks.append(audio_chunk)
                        self._energy_fallback_samples += len(audio_chunk)
                        fallback_min_samples = int(PIPELINE_ENERGY_FALLBACK_MIN_SEC * AUDIO_SAMPLE_RATE)
                        if self._energy_fallback_samples >= fallback_min_samples:
                            energy_segment = np.concatenate(self._energy_fallback_chunks)
                            logger.debug(
                                "Energy fallback segment triggered: "
                                f"{len(energy_segment)/AUDIO_SAMPLE_RATE:.2f}s "
                                f"rms={chunk_rms:.4f} thr={adaptive_fallback_rms:.4f}"
                            )
                            self._energy_fallback_chunks.clear()
                            self._energy_fallback_samples = 0
                            self._process_final_segment(energy_segment, now_ms)
                    elif self._energy_fallback_samples > 0:
                        self._energy_fallback_chunks.clear()
                        self._energy_fallback_samples = 0

                if self._can_emit_partial():
                    self._emit_partial_if_due(now_ms)

                if final_segment is not None:
                    self._energy_fallback_chunks.clear()
                    self._energy_fallback_samples = 0
                    self._process_final_segment(final_segment, now_ms)
            except Exception as e:
                logger.error(f"Audio/VAD worker iteration error: {e}")
                time.sleep(0.02)

        # Flush remaining buffered speech on shutdown.
        if self._vad_mode == VAD_MODE_DISABLED:
            now_ms = int(time.time() * 1000)
            if self._no_vad_samples > AUDIO_SAMPLE_RATE // 2 and self._no_vad_chunks:
                self._process_final_segment(np.concatenate(self._no_vad_chunks), now_ms)
            self._no_vad_chunks.clear()
            self._no_vad_samples = 0
        elif self._vad is not None:
            now_ms = int(time.time() * 1000)
            remaining = self._vad.force_flush()
            if remaining is not None and len(remaining) > AUDIO_SAMPLE_RATE // 2:
                self._process_final_segment(remaining, now_ms)

    def _consume_no_vad_chunk(self, audio_chunk: np.ndarray, now_ms: int):
        if len(audio_chunk) == 0:
            return
        chunk = audio_chunk.astype(np.float32)
        chunk_rms = float(np.sqrt(np.mean(np.square(chunk))))
        self._no_vad_chunks.append(chunk)
        self._no_vad_samples += len(chunk)
        if self._no_vad_rms_ema <= 0:
            self._no_vad_rms_ema = chunk_rms
        else:
            self._no_vad_rms_ema = (0.92 * self._no_vad_rms_ema) + (0.08 * chunk_rms)

        silence_rms_threshold = max(
            float(PIPELINE_NO_VAD_SILENCE_RMS_FLOOR),
            self._no_vad_rms_ema * float(PIPELINE_NO_VAD_SILENCE_RMS_RATIO),
        )
        if chunk_rms <= silence_rms_threshold:
            self._no_vad_silence_samples += len(chunk)
        else:
            self._no_vad_silence_samples = 0

        if (now_ms - self._last_audio_metric_emit_ms) >= 250:
            self.metrics_updated.emit(
                {
                    "type": "audio_level",
                    "rms": chunk_rms,
                    "vad_active": False,
                    "vad_prob": 0.0,
                    "no_vad_silence_threshold": silence_rms_threshold,
                }
            )
            self._last_audio_metric_emit_ms = now_ms

        if PIPELINE_NO_VAD_ENABLE_PARTIAL and self._can_emit_partial():
            self._emit_partial_if_due(now_ms)
        elif PIPELINE_NO_VAD_ENABLE_CONNECTOR_CUT:
            self._probe_no_vad_semantic(now_ms)

        min_samples = int(PIPELINE_NO_VAD_MIN_SEG_SEC * AUDIO_SAMPLE_RATE)
        pause_samples = int(PIPELINE_NO_VAD_PAUSE_MS * AUDIO_SAMPLE_RATE / 1000)
        final_samples = int(PIPELINE_NO_VAD_FINAL_SEC * AUDIO_SAMPLE_RATE)
        should_finalize = False
        reason = "max_duration"

        if self._no_vad_samples >= final_samples:
            should_finalize = True
            reason = "max_duration"
        elif self._no_vad_samples >= min_samples and self._no_vad_silence_samples >= pause_samples:
            should_finalize = True
            reason = "pause"

        if (
            not should_finalize
            and PIPELINE_NO_VAD_ENABLE_CONNECTOR_CUT
            and self._no_vad_samples >= min_samples
            and self._no_vad_silence_samples >= int(0.08 * AUDIO_SAMPLE_RATE)
            and self._should_cut_on_connector(self._no_vad_semantic_hint)
            and (now_ms - self._no_vad_last_connector_cut_ms) >= PIPELINE_NO_VAD_CONNECTOR_COOLDOWN_MS
        ):
            should_finalize = True
            reason = "semantic_connector"

        if should_finalize:
            segment = np.concatenate(self._no_vad_chunks)
            self._no_vad_chunks.clear()
            self._no_vad_samples = 0
            self._no_vad_silence_samples = 0
            if reason == "semantic_connector":
                self._no_vad_last_connector_cut_ms = now_ms
            if self._no_vad_semantic_hint:
                logger.debug(
                    "No-VAD segment finalized (%s), hint='%s'",
                    reason,
                    self._no_vad_semantic_hint[-80:],
                )
            self._no_vad_semantic_hint = ""
            self._process_final_segment(segment, now_ms)

    def _translate_worker(self):
        """
        Worker thread:
        reads transcript events -> translates -> emits partial/final outputs.
        """
        while self._running or not self._text_queue.empty():
            try:
                task = self._text_queue.get(timeout=0.1)
            except Empty:
                continue

            if self._translator is None:
                continue

            event: TranscriptEvent = task["event"]
            is_final: bool = task.get("is_final", False)

            if is_final:
                self.status_changed.emit("Translating...")

            try:
                outcome = self._translator.translate(
                    event.text,
                    context_window=self._translator.get_context_snapshot(),
                    is_final=is_final,
                    engine_preference=self._translate_engine,
                )
            except Exception as e:
                logger.error(f"Translate worker error: {e}")
                self.error_occurred.emit(f"Translation error: {e}")
                if is_final:
                    self.status_changed.emit("Listening...")
                continue
            now_ms = int(time.time() * 1000)

            translation_event = TranslationEvent(
                segment_id=event.segment_id,
                is_final=is_final,
                text=outcome.text,
                engine=outcome.engine_used,
                fallback_used=outcome.fallback_used,
                start_ms=event.start_ms,
                end_ms=now_ms,
                latency_ms=outcome.elapsed_ms,
            )

            if is_final:
                self.subtitle_finalized.emit(translation_event)
                self.subtitle_ready.emit(outcome.text)  # legacy final output
            else:
                self.subtitle_partial.emit(translation_event)

            self.metrics_updated.emit(
                {
                    "type": "translate_final" if is_final else "translate_partial",
                    "segment_id": event.segment_id,
                    "latency_ms": outcome.elapsed_ms,
                    "engine": outcome.engine_used,
                }
            )

            if outcome.fallback_used:
                self.engine_fallback.emit(
                    {
                        "segment_id": event.segment_id,
                        "from_engine": outcome.fallback_from,
                        "to_engine": outcome.engine_used,
                        "attempted_engines": outcome.attempted_engines,
                    }
                )

            if outcome.error:
                self.error_occurred.emit(f"Translation warning: {outcome.error}")

            if is_final:
                self.status_changed.emit("Listening...")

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
        while not self._stt_queue.empty():
            try:
                self._stt_queue.get_nowait()
            except Empty:
                break

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def latency_profile_name(self) -> str:
        return self._latency_profile_name

    @property
    def vad_mode(self) -> str:
        return self._vad_mode

    def change_model(self, model_size: str):
        """Change Whisper model (requires restart)."""
        if self._transcriber is None:
            return

        was_running = self._running
        if was_running:
            self.stop()

        self._model_size = model_size
        self.status_changed.emit(f"Loading Whisper ({model_size})...")
        self._transcriber.change_model(model_size)
        self.status_changed.emit("Ready")

        if was_running:
            self.start(device_index=self._device_index, is_loopback=self._is_loopback)

    def change_translate_engine(self, engine: str):
        """Switch translation engine at runtime."""
        self._translate_engine = engine
        if self._translator:
            self._translator.switch_engine(engine)

    def change_source_language(self, lang: Optional[str]):
        """Switch source language at runtime."""
        self._source_lang = self._resolve_source_lang(lang)
        if self._transcriber:
            self._transcriber.change_source_language(self._source_lang)
        if self._translator:
            self._translator.change_source_language(self._source_lang)

    def change_target_language(self, lang_name: str):
        """Switch target language at runtime."""
        self._target_lang = lang_name
        if self._translator:
            self._translator.change_target_language(lang_name)

    def change_latency_profile(self, profile_name: str, reinitialize: bool = True):
        """Switch latency profile and refresh VAD segmentation parameters."""
        if profile_name not in LATENCY_PROFILES:
            raise ValueError(f"Unknown latency profile: {profile_name}")

        was_running = self._running
        if was_running:
            self.stop()

        self._latency_profile_name = profile_name
        self._latency_profile = LATENCY_PROFILES[profile_name]

        if reinitialize and self._vad is not None and self._vad_mode != VAD_MODE_DISABLED:
            self._vad.set_min_silence_duration(self._latency_profile["vad_min_silence_ms"])
            self._vad.set_max_segment_duration(
                self._latency_profile.get("vad_max_segment_ms", VAD_MAX_SEGMENT_MS)
            )

        logger.info(f"Latency profile set to: {profile_name}")

        if was_running:
            self.start(device_index=self._device_index, is_loopback=self._is_loopback)

    def change_vad_mode(self, mode: str):
        """Switch VAD processing mode at runtime."""
        if mode not in VAD_MODES:
            raise ValueError(f"Unknown VAD mode: {mode}")

        was_running = self._running
        prev_device_index = self._device_index
        prev_is_loopback = self._is_loopback

        if was_running:
            self.stop()

        self._vad_mode = mode
        self._reset_segment_state()
        self._pending_fragment = None

        if self._vad_mode == VAD_MODE_DISABLED:
            self._vad = None
        else:
            if self._vad is None and self._transcriber is not None:
                self.status_changed.emit("Loading VAD model...")
                self._vad = VoiceActivityDetector(
                    sample_rate=AUDIO_SAMPLE_RATE,
                    threshold=VAD_THRESHOLD,
                    min_silence_duration_ms=self._latency_profile["vad_min_silence_ms"],
                    max_segment_duration_ms=self._latency_profile.get(
                        "vad_max_segment_ms",
                        VAD_MAX_SEGMENT_MS,
                    ),
                )
            elif self._vad is not None:
                self._vad.reset()
                self._vad.set_min_silence_duration(self._latency_profile["vad_min_silence_ms"])
                self._vad.set_max_segment_duration(
                    self._latency_profile.get("vad_max_segment_ms", VAD_MAX_SEGMENT_MS)
                )

        logger.info(f"VAD mode set to: {mode}")

        if was_running:
            self.start(device_index=prev_device_index, is_loopback=prev_is_loopback)

