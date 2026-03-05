import unittest

from pipeline import TranslationPipeline


class TestNoVadBoundaryHeuristics(unittest.TestCase):
    def test_connector_boundary_detected(self):
        text = (
            "I think this approach is workable for the demo and then we can continue "
            "with the rollout plan for next week"
        )
        self.assertTrue(TranslationPipeline._should_cut_on_connector(text))

    def test_short_text_not_cut(self):
        text = "so we go"
        self.assertFalse(TranslationPipeline._should_cut_on_connector(text))

    def test_punctuation_boundary_detected(self):
        text = (
            "this gives us enough context for a stable and natural translation output "
            "across long conversations with cleaner subtitle segmentation."
        )
        self.assertTrue(TranslationPipeline._should_cut_on_connector(text))


if __name__ == "__main__":
    unittest.main()
