import unittest
from unittest.mock import patch

import numpy as np

from audio.vad import VoiceActivityDetector


class TestVadStreamingEvents(unittest.TestCase):
    def test_process_partial_and_final_segment(self):
        with patch.object(VoiceActivityDetector, "_load_model", lambda self: None):
            vad = VoiceActivityDetector(
                sample_rate=16000,
                threshold=0.5,
                min_speech_duration_ms=32,   # one 512-sample window
                min_silence_duration_ms=32,  # one 512-sample window
            )

        probs = iter([0.9, 0.9, 0.1, 0.1])
        vad._predict = lambda _window: next(probs)

        speech = np.ones(1024, dtype=np.float32)
        result = vad.process(speech)
        self.assertIsNone(result)
        self.assertTrue(vad.is_speaking)
        self.assertIsNotNone(vad.peek_current_speech())

        silence = np.zeros(1024, dtype=np.float32)
        result = vad.process(silence)
        self.assertIsNotNone(result)
        self.assertFalse(vad.is_speaking)


if __name__ == "__main__":
    unittest.main()

