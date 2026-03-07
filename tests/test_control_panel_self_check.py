import os
import threading
import time
import unittest
from unittest.mock import patch

import numpy as np
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from ui.control_panel import ControlPanel


class _FakePipeline(QObject):
    subtitle_ready = Signal(str)
    original_text = Signal(str)
    subtitle_partial = Signal(object)
    original_partial = Signal(object)
    engine_fallback = Signal(object)
    metrics_updated = Signal(object)
    status_changed = Signal(str)
    error_occurred = Signal(str)

    def __init__(self):
        super().__init__()
        self.is_running = False


class _FakeOverlay:
    def show(self):
        return None

    def close(self):
        return None

    def update_subtitle(self, *args, **kwargs):
        return None

    def update_original(self, *args, **kwargs):
        return None

    def retranslate_ui(self):
        return None


class _DelayedCapture:
    def __init__(self, output_queue, device=None, sample_rate=None, is_loopback=False):
        self._output_queue = output_queue
        self._thread = None

    def start(self):
        def _emit():
            time.sleep(0.03)
            for _ in range(5):
                self._output_queue.put(np.full(160, 0.02, dtype=np.float32))
                time.sleep(0.01)

        self._thread = threading.Thread(target=_emit, daemon=True)
        self._thread.start()

    def stop(self):
        if self._thread is not None:
            self._thread.join(timeout=0.2)


class TestControlPanelSelfCheck(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._app = QApplication.instance() or QApplication([])

    def test_loopback_self_check_waits_for_delayed_first_frame(self):
        fake_devices = [
            {
                "index": 40,
                "name": "Loopback Speaker",
                "max_input_channels": 2,
                "default_samplerate": 48000,
                "is_loopback": True,
                "is_default": True,
            }
        ]

        with (
            patch("ui.control_panel.TranslationPipeline", _FakePipeline),
            patch("ui.control_panel.SubtitleOverlay", _FakeOverlay),
            patch("ui.control_panel.get_audio_devices", return_value=fake_devices),
            patch("ui.control_panel.AudioCapture", _DelayedCapture),
        ):
            win = ControlPanel()
            win.SELF_CHECK_LOOPBACK_STARTUP_SEC = 0.10
            win.SELF_CHECK_SAMPLE_WINDOW_SEC = 0.05
            win.SELF_CHECK_QUEUE_TIMEOUT_SEC = 0.01

            result = win._run_self_check_capture()

            self.assertTrue(result["ok"])
            self.assertEqual(win._device_combo.currentData(), (40, True))
            win.close()


if __name__ == "__main__":
    unittest.main()
