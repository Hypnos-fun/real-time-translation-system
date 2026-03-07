"""
Voice Activity Detection (VAD) Module
Uses Silero VAD (ONNX) to detect speech segments in audio streams.
Filters out silence to reduce unnecessary STT processing.
"""

import logging
import urllib.request
from pathlib import Path
from typing import Optional

import numpy as np

from config import (
    AUDIO_SAMPLE_RATE,
    VAD_DYNAMIC_ENERGY_MAX,
    VAD_DYNAMIC_ENERGY_MIN,
    VAD_DYNAMIC_ENERGY_RATIO,
    VAD_ENERGY_FALLBACK_RMS,
    VAD_ENERGY_EMA_ALPHA,
    VAD_FALLBACK_NOISE_MULTIPLIER,
    VAD_MAX_SEGMENT_MS,
    VAD_MIN_SILENCE_DURATION_MS,
    VAD_MIN_SPEECH_DURATION_MS,
    VAD_NOISE_EMA_ALPHA,
    VAD_PROB_FLOOR,
    VAD_THRESHOLD,
    VAD_WINDOW_SIZE_SAMPLES,
)

logger = logging.getLogger(__name__)

# Silero VAD ONNX model URL and local cache path
SILERO_VAD_URL = "https://github.com/snakers4/silero-vad/raw/master/src/silero_vad/data/silero_vad.onnx"
SILERO_VAD_CACHE_DIR = Path.home() / ".cache" / "silero-vad"
SILERO_VAD_MODEL_PATH = SILERO_VAD_CACHE_DIR / "silero_vad.onnx"


def _download_silero_vad_model():
    """Download the Silero VAD ONNX model if not cached."""
    if SILERO_VAD_MODEL_PATH.exists():
        logger.info(f"Silero VAD model already cached at {SILERO_VAD_MODEL_PATH}")
        return

    logger.info(f"Downloading Silero VAD model to {SILERO_VAD_MODEL_PATH}...")
    SILERO_VAD_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    try:
        urllib.request.urlretrieve(SILERO_VAD_URL, str(SILERO_VAD_MODEL_PATH))
        logger.info("Silero VAD model downloaded successfully")
    except Exception as e:
        logger.error(f"Failed to download Silero VAD model: {e}")
        raise


class VoiceActivityDetector:
    """
    Silero VAD wrapper using ONNX Runtime.
    
    Accumulates audio chunks and detects speech segments.
    Returns speech audio when a segment ends (silence detected after speech).
    """

    def __init__(
        self,
        threshold: float = VAD_THRESHOLD,
        sample_rate: int = AUDIO_SAMPLE_RATE,
        min_speech_duration_ms: int = VAD_MIN_SPEECH_DURATION_MS,
        min_silence_duration_ms: int = VAD_MIN_SILENCE_DURATION_MS,
        max_segment_duration_ms: int = VAD_MAX_SEGMENT_MS,
        energy_fallback_rms: float = VAD_ENERGY_FALLBACK_RMS,
        prob_floor: float = VAD_PROB_FLOOR,
    ):
        self.threshold = threshold
        self.sample_rate = sample_rate
        self.min_speech_duration_ms = min_speech_duration_ms
        self.min_silence_duration_ms = min_silence_duration_ms
        self.max_segment_duration_ms = max_segment_duration_ms
        self.window_size = VAD_WINDOW_SIZE_SAMPLES
        self.energy_fallback_rms = energy_fallback_rms
        self.prob_floor = prob_floor

        # State
        self._speech_buffer: list[np.ndarray] = []
        self._is_speaking = False
        self._silence_samples = 0
        self._speech_samples = 0
        self._min_speech_samples = int(sample_rate * min_speech_duration_ms / 1000)
        self._min_silence_samples = int(sample_rate * min_silence_duration_ms / 1000)
        self._max_segment_samples = int(sample_rate * max_segment_duration_ms / 1000)

        # Internal buffer for incomplete windows
        self._pending_audio = np.array([], dtype=np.float32)

        # ONNX session and state
        self._session = None
        self._h = None
        self._c = None
        self._state = np.zeros((2, 1, 128), dtype=np.float32)
        self._has_state_inputs = True
        self._last_speech_prob = 0.0
        self._last_window_rms = 0.0
        self._last_energy_threshold = self.energy_fallback_rms
        self._last_used_energy_fallback = False
        self._rms_ema = 0.0
        self._noise_rms_ema = 0.0

        self._load_model()

    def _load_model(self):
        """Load the Silero VAD ONNX model and inspect its input/output nodes."""
        import onnxruntime as ort

        _download_silero_vad_model()

        opts = ort.SessionOptions()
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 1

        self._session = ort.InferenceSession(
            str(SILERO_VAD_MODEL_PATH),
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )

        # Discover actual input/output names from the model
        input_names = [inp.name for inp in self._session.get_inputs()]
        output_names = [out.name for out in self._session.get_outputs()]
        logger.info(f"Silero VAD ONNX inputs: {input_names}, outputs: {output_names}")

        # Determine model version based on input names
        self._has_state_inputs = "h" in input_names and "c" in input_names
        self._input_names = input_names
        self._output_names = output_names

        self._reset_state()
        logger.info("Silero VAD model loaded (ONNX)")

    def _reset_state(self):
        """Reset ONNX model hidden states."""
        if self._session is None:
            self._h = np.zeros((2, 1, 64), dtype=np.float32)
            self._c = np.zeros((2, 1, 64), dtype=np.float32)
            self._state = np.zeros((2, 1, 128), dtype=np.float32)
            return

        if self._has_state_inputs:
            # Silero VAD v4: separate h and c
            self._h = np.zeros((2, 1, 64), dtype=np.float32)
            self._c = np.zeros((2, 1, 64), dtype=np.float32)
        else:
            # Silero VAD v5: single state tensor
            # Discover shape from model input spec
            for inp in self._session.get_inputs():
                if inp.name in ("state", "hn", "cn"):
                    shape = []
                    for dim in inp.shape:
                        shape.append(dim if isinstance(dim, int) else 1)
                    self._state = np.zeros(shape, dtype=np.float32)
                    break
            else:
                self._state = np.zeros((2, 1, 128), dtype=np.float32)

    def _predict(self, audio_window: np.ndarray) -> float:
        """
        Run VAD on a single window of audio.
        Returns speech probability (0.0 - 1.0).
        """
        try:
            input_data = audio_window.reshape(1, -1).astype(np.float32)
            sr = np.array(self.sample_rate, dtype=np.int64)

            if self._has_state_inputs:
                # Silero VAD v4 style: separate h and c states
                ort_inputs = {
                    "input": input_data,
                    "h": self._h,
                    "c": self._c,
                    "sr": sr,
                }
                ort_outputs = self._session.run(None, ort_inputs)
                speech_prob = ort_outputs[0].item()
                self._h = ort_outputs[1]
                self._c = ort_outputs[2]
            else:
                # Silero VAD v5 style: single state tensor
                ort_inputs = {
                    "input": input_data,
                    "sr": sr,
                }
                # Add state input with whatever name the model expects
                for inp in self._session.get_inputs():
                    if inp.name not in ("input", "sr"):
                        ort_inputs[inp.name] = self._state

                ort_outputs = self._session.run(None, ort_inputs)
                speech_prob = ort_outputs[0].item()
                # Update state from output (second output)
                if len(ort_outputs) > 1:
                    self._state = ort_outputs[1]

            return speech_prob

        except Exception as e:
            logger.warning(f"VAD prediction error: {e}")
            return 0.0  # Assume no speech on error

    def _compute_dynamic_energy_threshold(self, window_rms: float, speech_prob: float) -> float:
        """Adaptive RMS threshold used by hybrid energy fallback."""
        alpha = float(VAD_ENERGY_EMA_ALPHA)
        beta = float(VAD_NOISE_EMA_ALPHA)

        if self._rms_ema <= 0:
            self._rms_ema = window_rms
        else:
            self._rms_ema = (1.0 - alpha) * self._rms_ema + alpha * window_rms

        # Track background noise floor only when confidence is very low.
        if speech_prob < self.prob_floor:
            if self._noise_rms_ema <= 0:
                self._noise_rms_ema = window_rms
            else:
                self._noise_rms_ema = (1.0 - beta) * self._noise_rms_ema + beta * window_rms

        threshold = max(
            float(VAD_DYNAMIC_ENERGY_MIN),
            self.energy_fallback_rms * 0.35,
            self._rms_ema * float(VAD_DYNAMIC_ENERGY_RATIO),
            self._noise_rms_ema * float(VAD_FALLBACK_NOISE_MULTIPLIER),
        )
        threshold = min(float(VAD_DYNAMIC_ENERGY_MAX), threshold)
        self._last_energy_threshold = threshold
        return threshold

    def process(self, audio_chunk: np.ndarray) -> Optional[np.ndarray]:
        """
        Process an audio chunk through VAD.
        
        Args:
            audio_chunk: float32 audio samples at 16kHz
            
        Returns:
            np.ndarray of accumulated speech audio when a speech segment ends,
            or None if still accumulating / silence detected.
        """
        # Append to pending buffer
        self._pending_audio = np.concatenate([self._pending_audio, audio_chunk])

        result = None

        # Process complete windows
        while len(self._pending_audio) >= self.window_size:
            window = self._pending_audio[:self.window_size]
            self._pending_audio = self._pending_audio[self.window_size:]

            speech_prob = self._predict(window)
            window_rms = float(np.sqrt(np.mean(np.square(window.astype(np.float32)))))
            self._last_speech_prob = speech_prob
            self._last_window_rms = window_rms
            self._last_used_energy_fallback = False
            dynamic_energy_threshold = self._compute_dynamic_energy_threshold(window_rms, speech_prob)

            # Hybrid decision:
            # 1) primary Silero probability gate
            # 2) fallback energy gate for media audio where speech can be
            #    partially masked but still speech-like.
            is_speech = speech_prob >= self.threshold
            if not is_speech:
                fallback_allowed = (
                    speech_prob >= self.prob_floor
                    or window_rms >= (dynamic_energy_threshold * 1.7)
                )
                # If model confidence is low but the signal has persistent energy,
                # keep the stream alive to avoid loopback/media false negatives.
                if fallback_allowed and window_rms >= dynamic_energy_threshold:
                    is_speech = True
                    self._last_used_energy_fallback = True

            if is_speech:
                self._silence_samples = 0
                self._speech_samples += self.window_size
                self._speech_buffer.append(window)

                if not self._is_speaking and self._speech_samples >= self._min_speech_samples:
                    self._is_speaking = True
                    logger.debug("Speech started")

                if self._is_speaking and self._speech_samples >= self._max_segment_samples:
                    result = np.concatenate(self._speech_buffer)
                    logger.debug(
                        f"Speech segment forced by max duration: {len(result) / self.sample_rate:.2f}s"
                    )
                    self._reset_segment()
                    return result
            else:
                if self._is_speaking:
                    self._silence_samples += self.window_size
                    self._speech_buffer.append(window)  # Include trailing silence

                    if self._silence_samples >= self._min_silence_samples:
                        # Speech segment ended
                        if self._speech_samples >= self._min_speech_samples:
                            result = np.concatenate(self._speech_buffer)
                            logger.debug(
                                f"Speech segment: {len(result) / self.sample_rate:.2f}s"
                            )
                        self._reset_segment()
                else:
                    # No speech ongoing, reset
                    self._speech_samples = 0
                    self._speech_buffer.clear()

        return result

    def _reset_segment(self):
        """Reset segment tracking state and model hidden states.

        CRITICAL: We must also reset the ONNX hidden states here.
        If we don't, the Silero model retains stale context from
        the previous segment, which biases its predictions toward
        silence and prevents detection of new speech.
        """
        self._speech_buffer.clear()
        self._is_speaking = False
        self._silence_samples = 0
        self._speech_samples = 0
        # Reset model hidden states so next speech segment is detected fresh
        self._reset_state()
        # Clear pending audio to avoid contamination from previous segment
        self._pending_audio = np.array([], dtype=np.float32)

    def force_flush(self) -> Optional[np.ndarray]:
        """
        Force-flush any accumulated speech buffer.
        Used when stopping the pipeline to get remaining audio.
        """
        if self._speech_buffer and self._speech_samples >= self._min_speech_samples:
            result = np.concatenate(self._speech_buffer)
            self._reset_segment()
            return result
        self._reset_segment()
        return None

    def set_min_silence_duration(self, min_silence_duration_ms: int):
        """Update minimum silence duration used to finalize speech segments."""
        self.min_silence_duration_ms = min_silence_duration_ms
        self._min_silence_samples = int(self.sample_rate * min_silence_duration_ms / 1000)

    def set_max_segment_duration(self, max_segment_duration_ms: int):
        """Update maximum segment duration before forced flush."""
        self.max_segment_duration_ms = max_segment_duration_ms
        self._max_segment_samples = int(self.sample_rate * max_segment_duration_ms / 1000)

    def peek_current_speech(self, max_seconds: Optional[float] = None) -> Optional[np.ndarray]:
        """
        Peek currently buffered speech audio without resetting internal state.

        Args:
            max_seconds: Optional tail duration limit. If set, only return
                the latest portion of buffered speech.

        Returns:
            Buffered speech audio or None.
        """
        if not self._speech_buffer:
            return None

        audio = np.concatenate(self._speech_buffer)
        if max_seconds is not None and max_seconds > 0:
            max_samples = int(self.sample_rate * max_seconds)
            if len(audio) > max_samples:
                audio = audio[-max_samples:]
        return audio

    @property
    def is_speaking(self) -> bool:
        """Whether VAD is currently in speaking state."""
        return self._is_speaking

    @property
    def last_speech_prob(self) -> float:
        """Most recent Silero speech probability."""
        return self._last_speech_prob

    @property
    def last_window_rms(self) -> float:
        """Most recent VAD window RMS."""
        return self._last_window_rms

    @property
    def last_energy_threshold(self) -> float:
        """Current adaptive energy fallback threshold."""
        return self._last_energy_threshold

    @property
    def last_used_energy_fallback(self) -> bool:
        """Whether the latest speaking decision used energy fallback."""
        return self._last_used_energy_fallback

    def reset(self):
        """Full reset of VAD state."""
        self._reset_segment()
        self._reset_state()
        self._pending_audio = np.array([], dtype=np.float32)
        self._last_energy_threshold = self.energy_fallback_rms
        self._last_used_energy_fallback = False
        self._rms_ema = 0.0
        self._noise_rms_ema = 0.0
