import unittest
from unittest.mock import patch

from config import CONTEXT_WINDOW_SIZE, TRANSLATE_ENGINE_GOOGLE
from engine.translator import TextTranslator


class TestContextWindowRollover(unittest.TestCase):
    def test_context_window_fixed_size_fifo(self):
        with patch.object(TextTranslator, "_init_engine", lambda self, engine: setattr(self, "_engine_name", engine)):
            translator = TextTranslator(
                engine=TRANSLATE_ENGINE_GOOGLE,
                target_lang="中文",
                source_lang="en",
            )

        with (
            patch.object(translator, "_ensure_engine_ready", return_value=None),
            patch.object(translator, "_translate_google", side_effect=lambda text: f"译:{text}"),
        ):
            for i in range(CONTEXT_WINDOW_SIZE + 2):
                translator.translate(f"line-{i}", is_final=True)

        snapshot = translator.get_context_snapshot()
        self.assertEqual(len(snapshot), CONTEXT_WINDOW_SIZE)
        self.assertEqual(snapshot[0], "line-2")
        self.assertEqual(snapshot[-1], f"line-{CONTEXT_WINDOW_SIZE + 1}")


if __name__ == "__main__":
    unittest.main()

