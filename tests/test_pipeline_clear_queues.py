import unittest

from pipeline import TranslationPipeline


class TestPipelineClearQueues(unittest.TestCase):
    def test_clear_queues_drains_all_internal_queues(self):
        pipeline = TranslationPipeline()
        pipeline._audio_queue.put("audio")
        pipeline._text_queue.put("text")
        pipeline._stt_queue.put("stt")

        pipeline._clear_queues()

        self.assertEqual(pipeline._audio_queue.qsize(), 0)
        self.assertEqual(pipeline._text_queue.qsize(), 0)
        self.assertEqual(pipeline._stt_queue.qsize(), 0)


if __name__ == "__main__":
    unittest.main()
