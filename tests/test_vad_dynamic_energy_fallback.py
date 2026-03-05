import unittest
from unittest.mock import patch

import numpy as np

from audio.vad import VoiceActivityDetector


class TestVadDynamicEnergyFallback(unittest.TestCase):
    def test_low_amplitude_fallback_can_trigger_speech(self):
        with patch.object(VoiceActivityDetector, "_load_model", lambda self: None):
            vad = VoiceActivityDetector(
                sample_rate=16000,
                threshold=0.9,
                prob_floor=0.1,
                energy_fallback_rms=0.008,
                min_speech_duration_ms=32,   # one window
                min_silence_duration_ms=32,  # one window
            )

        probs = iter([0.15, 0.15, 0.05, 0.05])
        vad._predict = lambda _window: next(probs)

        weak_speech = np.full(1024, 0.003, dtype=np.float32)
        result = vad.process(weak_speech)
        self.assertIsNone(result)
        self.assertTrue(vad.is_speaking)
        self.assertTrue(vad.last_used_energy_fallback)
        self.assertGreater(vad.last_energy_threshold, 0.0)

        silence = np.zeros(1024, dtype=np.float32)
        result = vad.process(silence)
        self.assertIsNotNone(result)
        self.assertFalse(vad.is_speaking)


if __name__ == "__main__":
    unittest.main()

