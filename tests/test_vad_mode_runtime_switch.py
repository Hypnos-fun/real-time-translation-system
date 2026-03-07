import threading
import time
import unittest
from unittest.mock import Mock, patch

from config import VAD_MODE_DISABLED, VAD_MODE_STRICT
from pipeline import TranslationPipeline


class _FakeVad:
    def __init__(self, *args, **kwargs):
        self.reset_calls = 0
        self.min_silence = None
        self.max_segment = kwargs.get("max_segment_duration_ms")

    def reset(self):
        self.reset_calls += 1

    def set_min_silence_duration(self, ms):
        self.min_silence = ms

    def set_max_segment_duration(self, ms):
        self.max_segment = ms


class TestVadModeRuntimeSwitch(unittest.TestCase):
    def test_runtime_switch_from_disabled_initializes_vad_and_restarts(self):
        pipeline = TranslationPipeline()
        pipeline._vad_mode = VAD_MODE_DISABLED
        pipeline._vad = None
        pipeline._running = True
        pipeline._device_index = 123
        pipeline._is_loopback = True
        pipeline._transcriber = object()

        stop_called = threading.Event()
        start_called = threading.Event()
        start_args = {}

        def fake_stop():
            stop_called.set()
            pipeline._running = False

        def fake_start(device_index=None, is_loopback=False):
            start_args["device_index"] = device_index
            start_args["is_loopback"] = is_loopback
            start_called.set()

        pipeline.stop = fake_stop
        pipeline.start = fake_start

        with patch("pipeline.VoiceActivityDetector", _FakeVad):
            pipeline.change_vad_mode(VAD_MODE_STRICT)

        self.assertEqual(pipeline.vad_mode, VAD_MODE_STRICT)
        self.assertIsNotNone(pipeline._vad)
        self.assertTrue(stop_called.is_set())
        self.assertTrue(start_called.is_set())
        self.assertEqual(start_args["device_index"], 123)
        self.assertTrue(start_args["is_loopback"])
        self.assertIsNotNone(pipeline._vad.max_segment)


if __name__ == "__main__":
    unittest.main()
