import unittest

import numpy as np

from pipeline import TranslationPipeline


class TestNoVadSentencePolicy(unittest.TestCase):
    def test_no_vad_does_not_finalize_before_min_segment(self):
        pipeline = TranslationPipeline()
        finalized = []

        def _capture(audio, now_ms):
            finalized.append((len(audio), now_ms))

        pipeline._process_final_segment = _capture

        speech_chunk = np.full(1600, 0.05, dtype=np.float32)  # 0.1s
        silence_chunk = np.zeros(1600, dtype=np.float32)      # 0.1s

        now_ms = 0

        # 1.4s speech
        for _ in range(14):
            now_ms += 100
            pipeline._consume_no_vad_chunk(speech_chunk, now_ms)

        # +0.6s silence => total 2.0s (< 2.2s min), should NOT finalize
        for _ in range(6):
            now_ms += 100
            pipeline._consume_no_vad_chunk(silence_chunk, now_ms)

        self.assertEqual(len(finalized), 0)

        # Add enough speech to exceed min segment length
        for _ in range(4):
            now_ms += 100
            pipeline._consume_no_vad_chunk(speech_chunk, now_ms)

        # Another pause should now finalize
        for _ in range(6):
            now_ms += 100
            pipeline._consume_no_vad_chunk(silence_chunk, now_ms)

        self.assertEqual(len(finalized), 1)


if __name__ == "__main__":
    unittest.main()
