import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from ui.control_panel import ControlPanel


class _FakePipeline(QObject):
    subtitle_ready = Signal(str)
    original_text = Signal(str)
    subtitle_partial = Signal(object)
    original_partial = Signal(object)
    segment_finalized = Signal(object)
    subtitle_finalized = Signal(object)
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


class TestControlPanelLogPairing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._app = QApplication.instance() or QApplication([])

    def test_log_groups_final_original_and_translation_together(self):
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
        ):
            win = ControlPanel()
            win._on_original_text("How long did it take them?")
            self.assertNotIn("How long did it take them?", win._log_text.toPlainText())

            win._on_original_partial(SimpleNamespace(text="How long did"))
            win._on_subtitle_partial(SimpleNamespace(text="他们花了"))
            self.assertNotIn("他们花了", win._log_text.toPlainText())

            win._on_segment_finalized(
                SimpleNamespace(segment_id=1, text="How long did it take them?")
            )
            win._on_subtitle_finalized(
                SimpleNamespace(segment_id=1, text="他们花了多长时间？")
            )
            plain_text = win._log_text.toPlainText()
            self.assertIn("How long did it take them?", plain_text)
            self.assertIn("他们花了多长时间？", plain_text)
            win.close()

    def test_structured_final_pairing_uses_segment_id(self):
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
        ):
            win = ControlPanel()
            win._on_segment_finalized(SimpleNamespace(segment_id=2, text="Second sentence."))
            win._on_segment_finalized(SimpleNamespace(segment_id=1, text="First sentence."))

            win._on_subtitle_finalized(SimpleNamespace(segment_id=1, text="第一句。"))
            plain_text = win._log_text.toPlainText()
            self.assertIn("First sentence.", plain_text)
            self.assertIn("第一句。", plain_text)
            self.assertNotIn("Second sentence.", plain_text)

            win._on_subtitle_finalized(SimpleNamespace(segment_id=2, text="第二句。"))
            plain_text = win._log_text.toPlainText()
            self.assertIn("Second sentence.", plain_text)
            self.assertIn("第二句。", plain_text)
            win.close()


if __name__ == "__main__":
    unittest.main()
