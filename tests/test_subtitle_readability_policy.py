import unittest
from unittest.mock import patch

import numpy as np

from engine.translator import TextTranslator
from pipeline import TranslationPipeline


class TestSubtitleReadabilityPolicy(unittest.TestCase):
    def test_source_normalization_strips_leading_fillers(self):
        self.assertEqual(
            TextTranslator._normalize_source_text("Well, you know, how long did it take them"),
            "how long did it take them",
        )

    def test_partial_readability_filters_dangling_tail(self):
        self.assertFalse(TranslationPipeline._is_partial_readable("and then we need to"))
        self.assertTrue(TranslationPipeline._is_partial_readable("well how long did it take them"))

    def test_dangling_final_fragment_is_held_longer_for_merge(self):
        pipeline = TranslationPipeline()
        audio = np.ones(int(2.5 * 16000), dtype=np.float32)
        self.assertTrue(pipeline._should_hold_fragment("we need to", audio))

    def test_chinese_translation_polish_adds_readable_punctuation(self):
        with patch.object(TextTranslator, "_init_engine", lambda self, engine: setattr(self, "_engine_name", engine)):
            translator = TextTranslator(
                engine="google",
                target_lang="中文",
                source_lang="en",
            )

        polished = translator._polish_translation(
            "How long did it take them",
            "他们花了多长时间",
            is_final=True,
        )
        self.assertEqual(polished, "他们花了多长时间？")


if __name__ == "__main__":
    unittest.main()
