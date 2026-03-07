import os
import unittest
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


class TestControlPanelModelSync(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._app = QApplication.instance() or QApplication([])

    def test_source_language_switch_keeps_model_family_in_sync(self):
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

            self.assertEqual(win._model_combo.currentText(), "base.en")

            win._on_source_lang_changed("中文")
            self.assertEqual(win._model_combo.currentText(), "base")

            win._model_combo.setCurrentText("small")
            win._on_source_lang_changed("English")
            self.assertEqual(win._model_combo.currentText(), "small.en")

            win.close()


if __name__ == "__main__":
    unittest.main()
