"""Quick smoke test for the hallucination filter."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pipeline import TranslationPipeline as P

# Should be detected as hallucination
assert P._is_hallucination("I") == True
assert P._is_hallucination("A") == True
assert P._is_hallucination("..") == True
assert P._is_hallucination("...") == True
assert P._is_hallucination("Thank you.") == True
assert P._is_hallucination("the the the") == True
assert P._is_hallucination("you") == True
assert P._is_hallucination("  ") == True
assert P._is_hallucination("♪") == True
assert P._is_hallucination("[Music]") == True
assert P._is_hallucination("Thanks for watching.") == True

# Should NOT be detected as hallucination
assert P._is_hallucination("on NQ Is this kind of subjective") == False
assert P._is_hallucination("Hello world this is a test") == False
assert P._is_hallucination("The market is going up") == False
assert P._is_hallucination("What do you think about this") == False

# Similarity test
assert P._text_similarity("hello world", "hello world") == 1.0
assert P._text_similarity("hello world", "hello there") > 0.3
assert P._text_similarity("completely different", "nothing alike") == 0.0

print("All hallucination filter tests PASSED!")
