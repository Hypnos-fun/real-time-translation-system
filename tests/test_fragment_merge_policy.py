import threading
import time
import unittest

import numpy as np

from pipeline import TranslationPipeline


class _StubTranscriber:
    def __init__(self, responses):
        self._responses = list(responses)
        self.call_lengths = []

    def transcribe(self, audio, **kwargs):
        self.call_lengths.append(len(audio))
        if not self._responses:
            return None
        return self._responses.pop(0)


class TestFragmentMergePolicy(unittest.TestCase):
    def test_short_fragment_is_merged_with_next_segment(self):
        pipeline = TranslationPipeline()
        pipeline._running = True
        pipeline._transcriber = _StubTranscriber(
            ["tiny fragment", "this is the merged full sentence."]
        )

        emitted = []

        def capture_emit(**kwargs):
            emitted.append(kwargs)

        pipeline._emit_final_stt_event = capture_emit

        worker = threading.Thread(target=pipeline._stt_worker, daemon=True)
        worker.start()

        pipeline._stt_queue.put({"audio": np.ones(16000, dtype=np.float32), "now_ms": 100})

        deadline = time.time() + 1.5
        while time.time() < deadline and pipeline._pending_fragment is None:
            time.sleep(0.02)

        self.assertIsNotNone(pipeline._pending_fragment)

        pipeline._stt_queue.put({"audio": np.ones(16000, dtype=np.float32), "now_ms": 1200})

        deadline = time.time() + 1.5
        while time.time() < deadline and not emitted:
            time.sleep(0.02)

        pipeline._running = False
        worker.join(timeout=2.0)

        self.assertEqual(len(emitted), 1)
        self.assertTrue(emitted[0]["merged_fragment"])
        self.assertGreaterEqual(len(pipeline._transcriber.call_lengths), 2)
        self.assertGreater(pipeline._transcriber.call_lengths[1], pipeline._transcriber.call_lengths[0])

    def test_pending_fragment_flushes_on_worker_shutdown(self):
        pipeline = TranslationPipeline()
        pipeline._running = True
        pipeline._transcriber = _StubTranscriber(["tiny fragment"])

        emitted = []

        def capture_emit(**kwargs):
            emitted.append(kwargs)

        pipeline._emit_final_stt_event = capture_emit

        worker = threading.Thread(target=pipeline._stt_worker, daemon=True)
        worker.start()

        pipeline._stt_queue.put({"audio": np.ones(16000, dtype=np.float32), "now_ms": 200})

        deadline = time.time() + 1.5
        while time.time() < deadline and pipeline._pending_fragment is None:
            time.sleep(0.02)

        self.assertIsNotNone(pipeline._pending_fragment)

        pipeline._running = False
        worker.join(timeout=2.0)

        self.assertEqual(len(emitted), 1)
        self.assertFalse(emitted[0]["merged_fragment"])


if __name__ == "__main__":
    unittest.main()
