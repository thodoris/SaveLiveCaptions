"""Unit tests for sentence splitting and completeness checks (function.tracker)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from function.tracker import is_incomplete_sentence, split_into_sentences  # noqa: E402


class SplitIntoSentencesTest(unittest.TestCase):
    def test_splits_on_sentence_punctuation(self):
        text = "We add a new symbol entry to our table. We ensure that the symbols already exist."
        self.assertEqual(
            list(split_into_sentences(text)),
            ["We add a new symbol entry to our table.", "We ensure that the symbols already exist."],
        )

    def test_does_not_split_decimals_or_urls(self):
        text = "The value is 3.14 today. Visit https://example.com/page for details."
        self.assertEqual(
            list(split_into_sentences(text)),
            ["The value is 3.14 today.", "Visit https://example.com/page for details."],
        )

    def test_keeps_trailing_unfinished_text(self):
        sentences = split_into_sentences("This one is finished. And this one is still being spoken")
        self.assertEqual(sentences[-1], "And this one is still being spoken")

    def test_chinese_commas_end_a_sentence(self):
        self.assertEqual(list(split_into_sentences("今天天气很好，我们开会。Then we left, all of us.")),
                         ["今天天气很好，", "我们开会。", "Then we left, all of us."])

    def test_punctuation_before_digits(self):
        self.assertEqual(list(split_into_sentences("Version 2023.09.01 costs 1,000... 3 people paid!")),
                         ["Version 2023.09.01 costs 1,000...", "3 people paid!"])

    def test_short_answers_and_abbreviations(self):
        self.assertEqual(list(split_into_sentences("OK. No. In the U.S. it is different.")),
                         ["OK.", "No.", "In the U.S.", "it is different."])

    def test_unfinished_text_keeps_its_address(self):
        self.assertEqual(list(split_into_sentences("Write to info@example.com or see www.example.com")),
                         ["Write to info@example.com or see www.example.com"])

    def test_empty_input(self):
        self.assertEqual(list(split_into_sentences("")), [])


class IncompleteSentenceTest(unittest.TestCase):
    def test_english(self):
        self.assertFalse(is_incomplete_sentence("This is complete."))
        self.assertTrue(is_incomplete_sentence("This is still going"))
        self.assertTrue(is_incomplete_sentence("   "))

    def test_chinese(self):
        self.assertFalse(is_incomplete_sentence("我们开会。"))
        self.assertTrue(is_incomplete_sentence("我们开会"))


if __name__ == "__main__":
    unittest.main()
