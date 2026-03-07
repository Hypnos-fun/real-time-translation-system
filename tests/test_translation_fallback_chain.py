import unittest
from unittest.mock import patch

from config import (
    TRANSLATE_ENGINE_GOOGLE,
    TRANSLATE_ENGINE_OPENAI,
)
from engine.translator import TextTranslator


class TestTranslationFallbackChain(unittest.TestCase):
    def test_openai_to_google_fallback(self):
        with patch.object(TextTranslator, "_init_engine", lambda self, engine: setattr(self, "_engine_name", engine)):
            translator = TextTranslator(
                engine=TRANSLATE_ENGINE_GOOGLE,
                target_lang="中文",
                source_lang="en",
            )

        with (
            patch.object(translator, "_ensure_engine_ready", return_value=None),
            patch.object(translator, "_translate_openai", side_effect=RuntimeError("openai fail")),
            patch.object(translator, "_translate_google", return_value="你好"),
        ):
            outcome = translator.translate(
                "hello",
                is_final=True,
                engine_preference=TRANSLATE_ENGINE_OPENAI,
            )

        self.assertEqual(outcome.text, "你好。")
        self.assertEqual(outcome.engine_used, TRANSLATE_ENGINE_GOOGLE)
        self.assertTrue(outcome.fallback_used)
        self.assertEqual(outcome.fallback_from, TRANSLATE_ENGINE_OPENAI)
        self.assertEqual(outcome.attempted_engines[:2], [TRANSLATE_ENGINE_OPENAI, TRANSLATE_ENGINE_GOOGLE])


if __name__ == "__main__":
    unittest.main()
