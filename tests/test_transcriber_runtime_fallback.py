import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from engine.transcriber import WhisperTranscriber


class _FakeSegment:
    def __init__(self, text: str):
        self.text = text


class _FakeModel:
    def __init__(self, transcriber: WhisperTranscriber):
        self._transcriber = transcriber

    def transcribe(self, *args, **kwargs):
        if self._transcriber.device == "cuda":
            raise RuntimeError("Library cublas64_12.dll is not found or cannot be loaded")
        return [ _FakeSegment("hello world") ], SimpleNamespace()


class TestTranscriberRuntimeFallback(unittest.TestCase):
    def test_gpu_runtime_failure_reloads_model_on_cpu_and_retries(self):
        load_targets = []

        def _fake_load_model(transcriber: WhisperTranscriber):
            load_targets.append((transcriber.device, transcriber.compute_type))
            transcriber._model = _FakeModel(transcriber)

        with patch.object(WhisperTranscriber, "_load_model", _fake_load_model):
            transcriber = WhisperTranscriber(
                model_size="tiny.en",
                device="cuda",
                compute_type="float16",
                source_lang="en",
            )
            result = transcriber.transcribe(np.ones(1600, dtype=np.float32))

        self.assertEqual(result, "hello world")
        self.assertEqual(transcriber.device, "cpu")
        self.assertEqual(transcriber.compute_type, "int8")
        self.assertEqual(load_targets, [("cuda", "float16"), ("cpu", "int8")])


if __name__ == "__main__":
    unittest.main()
