"""
Audio Capture Module
Captures audio from microphone (sounddevice) or system audio (PyAudioWPatch WASAPI loopback).

WASAPI Loopback:
  On Windows, PyAudioWPatch provides native WASAPI loopback support,
  allowing capture of all system audio output (what you hear through speakers).
"""

import logging
import platform
import threading
from queue import Queue
from typing import Optional

import numpy as np
import sounddevice as sd

from config import (
    AUDIO_SAMPLE_RATE,
    AUDIO_CHANNELS,
    AUDIO_DTYPE,
    LOOPBACK_AGC_ATTACK,
    LOOPBACK_AGC_ENABLED,
    LOOPBACK_AGC_MAX_GAIN,
    LOOPBACK_AGC_MIN_GAIN,
    LOOPBACK_AGC_NOISE_FLOOR,
    LOOPBACK_AGC_TARGET_RMS,
)

logger = logging.getLogger(__name__)


def _get_loopback_devices() -> list[dict]:
    """
    Get WASAPI loopback devices using PyAudioWPatch.
    Returns output devices that can be used for loopback capture.
    """
    loopback_devices = []
    try:
        import pyaudiowpatch as pyaudio
        p = pyaudio.PyAudio()

        # Get WASAPI host API info
        wasapi_info = None
        for i in range(p.get_host_api_count()):
            api_info = p.get_host_api_info_by_index(i)
            if "WASAPI" in api_info.get("name", ""):
                wasapi_info = api_info
                break

        if wasapi_info is None:
            p.terminate()
            return []

        # Find loopback-capable output devices
        try:
            # Try to get default loopback device
            default_loopback = p.get_default_wasapi_loopback()
            if default_loopback:
                loopback_devices.append({
                    "index": default_loopback["index"],
                    "name": default_loopback["name"],
                    "max_input_channels": default_loopback["maxInputChannels"],
                    "default_samplerate": int(default_loopback["defaultSampleRate"]),
                    "is_loopback": True,
                    "is_default": True,
                })
        except Exception:
            pass

        # Also enumerate all WASAPI loopback devices
        for i in range(p.get_device_count()):
            try:
                dev_info = p.get_device_info_by_index(i)
                # Check if it's a loopback device
                if dev_info.get("isLoopbackDevice", False):
                    # Avoid duplicates with default
                    if not any(d["index"] == dev_info["index"] for d in loopback_devices):
                        loopback_devices.append({
                            "index": dev_info["index"],
                            "name": dev_info["name"],
                            "max_input_channels": dev_info["maxInputChannels"],
                            "default_samplerate": int(dev_info["defaultSampleRate"]),
                            "is_loopback": True,
                            "is_default": False,
                        })
            except Exception:
                continue

        p.terminate()
    except ImportError:
        logger.warning("PyAudioWPatch not installed — WASAPI loopback unavailable")
    except Exception as e:
        logger.warning(f"Failed to enumerate loopback devices: {e}")

    return loopback_devices


def get_audio_devices() -> list[dict]:
    """
    Get all available audio devices:
    - WASAPI loopback devices (system audio) via PyAudioWPatch
    - Regular input devices (microphones) via sounddevice
    """
    result = []

    # 1. Add WASAPI loopback devices (system audio capture)
    if platform.system() == "Windows":
        loopback_devs = _get_loopback_devices()
        result.extend(loopback_devs)

    # 2. Add regular input devices (microphones) via sounddevice
    devices = sd.query_devices()
    for i, dev in enumerate(devices):
        if dev["max_input_channels"] > 0:
            result.append({
                "index": i,
                "name": dev["name"],
                "max_input_channels": dev["max_input_channels"],
                "default_samplerate": int(dev["default_samplerate"]),
                "is_loopback": False,
            })

    return result


def get_default_input_device() -> Optional[int]:
    """Get the default input device index."""
    try:
        info = sd.query_devices(kind="input")
        return info["index"] if isinstance(info, dict) else None
    except Exception:
        return None


class AudioCapture:
    """
    Captures audio from a specified device and pushes chunks to a queue.

    Two capture backends:
    1. sounddevice — for regular microphone input
    2. PyAudioWPatch — for WASAPI loopback (system audio)
    """

    def __init__(
        self,
        output_queue: Queue,
        device: Optional[int] = None,
        sample_rate: int = AUDIO_SAMPLE_RATE,
        channels: int = AUDIO_CHANNELS,
        blocksize: int = 1024,
        is_loopback: bool = False,
    ):
        self.output_queue = output_queue
        self.device = device
        self.sample_rate = sample_rate
        self.channels = channels
        self.blocksize = blocksize
        self.is_loopback = is_loopback
        self._stream = None
        self._pyaudio = None
        self._running = False
        self._lock = threading.Lock()
        self._native_rate: Optional[int] = None
        self._loopback_channels: Optional[int] = None
        # Loopback diagnostics
        self._loopback_chunk_count = 0
        self._loopback_silence_streak = 0
        self._loopback_silence_warned = False
        self._loopback_agc_gain = 1.0

    def _audio_callback(self, indata: np.ndarray, frames: int, time_info, status):
        """sounddevice callback for microphone capture."""
        if status:
            logger.warning(f"Audio callback status: {status}")
        if self._running:
            if indata.ndim > 1:
                audio_chunk = np.mean(indata, axis=1).astype(np.float32)
            else:
                audio_chunk = indata.copy().flatten().astype(np.float32)
            try:
                self.output_queue.put_nowait(audio_chunk)
            except Exception:
                pass  # Drop chunk rather than blocking the audio callback

    @staticmethod
    def _resample(audio: np.ndarray, from_rate: int, to_rate: int) -> np.ndarray:
        """Resample audio with proper anti-aliasing filter.

        CRITICAL: Simple linear interpolation (np.interp) must NOT be used for
        downsampling audio.  Without an anti-aliasing low-pass filter,
        frequencies above the new Nyquist (to_rate / 2) fold back into the
        audible range as noise, completely destroying the speech signal.

        We use scipy.signal.resample_poly which applies a polyphase FIR
        anti-aliasing filter automatically.
        """
        if from_rate == to_rate:
            return audio
        if len(audio) == 0:
            return audio

        from math import gcd
        from scipy.signal import resample_poly

        # resample_poly(x, up, down) — e.g. 48000→16000 = up=1, down=3
        g = gcd(from_rate, to_rate)
        up = to_rate // g
        down = from_rate // g

        resampled = resample_poly(audio.astype(np.float32), up, down)
        return resampled.astype(np.float32)

    def start(self):
        """Start capturing audio."""
        with self._lock:
            if self._running:
                logger.warning("AudioCapture is already running")
                return
            try:
                # CRITICAL: set _running BEFORE starting threads
                # Otherwise the loopback read thread exits immediately
                self._running = True
                if self.is_loopback:
                    self._start_loopback()
                else:
                    self._start_microphone()
                logger.info(
                    f"AudioCapture started: device={self.device}, "
                    f"loopback={self.is_loopback}"
                )
            except Exception as e:
                self._running = False
                logger.error(f"Failed to start audio capture: {e}")
                raise

    def _start_microphone(self):
        """Start regular microphone capture via sounddevice."""
        self._stream = sd.InputStream(
            device=self.device,
            samplerate=self.sample_rate,
            channels=self.channels,
            dtype=AUDIO_DTYPE,
            blocksize=self.blocksize,
            callback=self._audio_callback,
        )
        self._stream.start()

    def _start_loopback(self):
        """
        Start WASAPI loopback capture via PyAudioWPatch.
        Captures system audio output (what plays through speakers).
        """
        import pyaudiowpatch as pyaudio

        self._pyaudio = pyaudio.PyAudio()
        self._loopback_agc_gain = 1.0

        # Get device info
        dev_info = self._pyaudio.get_device_info_by_index(self.device)
        self._native_rate = int(dev_info["defaultSampleRate"])
        raw_channels = dev_info["maxInputChannels"]

        # Cap channels to 2 (stereo) — some loopback devices report absurd values
        native_channels = min(raw_channels, 2) if raw_channels > 0 else 2
        self._loopback_channels = native_channels

        logger.info(
            f"WASAPI Loopback: '{dev_info['name']}', "
            f"rate={self._native_rate}Hz, channels={native_channels} (raw={raw_channels})"
        )

        def _callback(in_data, frame_count, time_info, status):
            if not self._running:
                import pyaudiowpatch as pa
                return (None, pa.paComplete)

            try:
                # Convert bytes to float32 numpy array
                audio = np.frombuffer(in_data, dtype=np.float32)

                # Mix multi-channel to mono
                native_channels = getattr(self, '_loopback_channels', 2)
                if native_channels > 1:
                    audio = audio.reshape(-1, native_channels)
                    audio = np.mean(audio, axis=1).astype(np.float32)

                # Resample if needed
                if getattr(self, '_native_rate', None) and self._native_rate != AUDIO_SAMPLE_RATE:
                    audio = self._resample(audio, self._native_rate, AUDIO_SAMPLE_RATE)

                raw_rms = float(np.sqrt(np.mean(np.square(audio)))) if len(audio) > 0 else 0.0
                raw_peak = float(np.max(np.abs(audio))) if len(audio) > 0 else 0.0

                if LOOPBACK_AGC_ENABLED and len(audio) > 0:
                    if raw_rms >= LOOPBACK_AGC_NOISE_FLOOR:
                        desired_gain = LOOPBACK_AGC_TARGET_RMS / max(raw_rms, 1e-8)
                    else:
                        # Keep gain stable on near-silent input to avoid pumping noise.
                        desired_gain = self._loopback_agc_gain
                    desired_gain = float(np.clip(desired_gain, LOOPBACK_AGC_MIN_GAIN, LOOPBACK_AGC_MAX_GAIN))
                    self._loopback_agc_gain += float(LOOPBACK_AGC_ATTACK) * (desired_gain - self._loopback_agc_gain)
                    audio = np.clip(audio * self._loopback_agc_gain, -1.0, 1.0).astype(np.float32, copy=False)

                chunk_rms = float(np.sqrt(np.mean(np.square(audio)))) if len(audio) > 0 else 0.0
                chunk_peak = float(np.max(np.abs(audio))) if len(audio) > 0 else 0.0

                # ── Startup diagnostics ──
                self._loopback_chunk_count += 1

                if self._loopback_chunk_count <= 15:
                    logger.info(
                        f"Loopback diag chunk #{self._loopback_chunk_count}: "
                        f"samples={len(audio)}, rms={chunk_rms:.6f}, "
                        f"max={chunk_peak:.6f}, raw_rms={raw_rms:.6f}, raw_peak={raw_peak:.6f}, "
                        f"agc_gain={self._loopback_agc_gain:.2f}"
                    )

                # Silence streak detection
                if chunk_rms < 0.0005:
                    self._loopback_silence_streak += 1
                    if self._loopback_silence_streak >= 50 and not self._loopback_silence_warned:
                        self._loopback_silence_warned = True
                        logger.warning(
                            "WASAPI loopback: 50+ consecutive near-silent chunks detected. "
                            "Check that system audio is playing and the correct device is selected."
                        )
                else:
                    self._loopback_silence_streak = 0
                    if self._loopback_silence_warned:
                        self._loopback_silence_warned = False
                        logger.info("WASAPI loopback: audio signal recovered.")

                try:
                    self.output_queue.put_nowait(audio)
                except Exception:
                    pass  # Drop chunk rather than blocking the audio callback
            except Exception as e:
                logger.warning(f"Loopback callback error: {e}")

            import pyaudiowpatch as pa
            return (None, pa.paContinue)

        logger.info(f"Opening loopback stream on device index {self.device}")
        
        self._stream = self._pyaudio.open(
            format=self._pyaudio.get_format_from_width(4),  # float32 usually 4 bytes
            channels=self._loopback_channels,
            rate=self._native_rate,
            input=True,
            input_device_index=self.device,
            frames_per_buffer=self.blocksize,
            stream_callback=_callback,
        )
        self._stream.start_stream()

    def stop(self):
        """Stop capturing audio (non-blocking safe)."""
        with self._lock:
            if not self._running:
                return
            self._running = False

            if self.is_loopback:
                stream = self._stream
                self._stream = None
                if stream is not None:
                    try:
                        if stream.is_active():
                            stream.stop_stream()
                        stream.close()
                    except Exception as e:
                        logger.error(f"Error stopping loopback stream: {e}")

                if self._pyaudio is not None:
                    try:
                        self._pyaudio.terminate()
                    except Exception:
                        pass
                    self._pyaudio = None
            else:
                # Stop sounddevice stream
                if self._stream is not None:
                    try:
                        self._stream.stop()
                        self._stream.close()
                    except Exception as e:
                        logger.error(f"Error stopping audio stream: {e}")
                    finally:
                        self._stream = None

            logger.info("AudioCapture stopped")

    @property
    def is_running(self) -> bool:
        return self._running
