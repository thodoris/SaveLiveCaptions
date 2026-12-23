"""Unit tests for sentence comparison (function.dedup)."""
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from function.dedup import Deduplicator  # noqa: E402


class IsSimilarTest(unittest.TestCase):
    def test_same_decision_as_similarity_ratio(self):
        d = Deduplicator()
        rng = random.Random(3)
        words = "we hired twenty two engineers, and too designers. in March 2026".split()
        sentences = ["", "a", "Listen.", "Silent."]
        sentences += [" ".join(rng.choices(words, k=rng.randint(1, 12))) for _ in range(60)]
        for a in sentences:
            for b in sentences:
                for threshold in (0.85, 0.92, 0.95):
                    self.assertEqual(d.is_similar(a, b, threshold),
                                     d.similarity_ratio(a, b) >= threshold, (a, b, threshold))


if __name__ == "__main__":
    unittest.main()
