"""Unit tests for caption snapshots and the replay harness."""
import importlib.util
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from fake_captions import MEETING, caption_stream  # noqa: E402
from function import snapshots  # noqa: E402

_spec = importlib.util.spec_from_file_location("replay", ROOT / "scripts" / "replay.py")
replay = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(replay)



def finals(sentences):
    return [s[1] if isinstance(s, tuple) else s for s in sentences]


def run_replay(polls):
    lines, stats = replay.replay(polls)
    return [replay.sentence_of(line) for line in lines], stats


class DiffTest(unittest.TestCase):
    def check(self, previous, new):
        d, k, a = snapshots.diff(previous, new)
        self.assertEqual(snapshots.patch(previous, d, k, a), new)
        return d, k, a

    def test_appended_words_store_only_the_new_part(self):
        self.assertEqual(self.check("Good morning", "Good morning everyone,"), (0, 12, " everyone,"))

    def test_revised_tail(self):
        self.assertEqual(self.check("percent last.", "percent last quarter."), (0, 12, " quarter."))

    def test_top_of_text_scrolled_away(self):
        previous = "First sentence that will scroll away. Second sentence stays here and"
        new = "Second sentence stays here and grows."
        d, k, a = self.check(previous, new)
        self.assertEqual((d, a), (len("First sentence that will scroll away. "), " grows."))

    def test_random_edits_round_trip(self):
        rng = random.Random(7)
        words = "the a revenue grew 3.5 percent last quarter, 你好 Berlin.".split()
        text = ""
        for _ in range(500):
            change = rng.random()
            if change < 0.5:
                text += " " + rng.choice(words)
            elif change < 0.8 and text:
                text = text[:rng.randrange(len(text))] + rng.choice(words)
            elif text:
                text = text[rng.randrange(len(text)):]
            previous = getattr(self, "_previous", "")
            self.check(previous, text)
            self._previous = text


class SnapshotFileTest(unittest.TestCase):
    def test_write_and_read_back(self):
        polls = caption_stream(MEETING, max_chars=150)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "snapshots", "x.snapshots.jsonl")
            writer = snapshots.SnapshotWriter(path, polls[0][0], stable_threshold=3)
            for t, text in polls:
                writer.record(t, text)
            writer.close()

            header, read_back = snapshots.read(path)
            read_back = list(read_back)
        self.assertEqual(header["stable_threshold"], 3)
        self.assertEqual([text for _, text in read_back], [text for _, text in polls])
        for (t1, _), (t2, _) in zip(read_back, polls):
            self.assertAlmostEqual(t1, t2, places=3)

    def test_rejects_other_files(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "notes.jsonl")
            with open(path, "w", encoding="utf-8") as f:
                f.write('{"hello": 1}\n')
            with self.assertRaises(ValueError):
                snapshots.read(path)


class ReplayTest(unittest.TestCase):
    def test_quick_revisions_give_a_clean_transcript(self):
        sentences, stats = run_replay(caption_stream(MEETING))
        self.assertEqual(sentences, finals(MEETING))
        self.assertGreater(stats["rewrites"], 0)
        self.assertEqual(stats["restarts"], 0)

    def test_late_revisions_replace_the_draft(self):
        # other sentences have followed by the time a revision arrives
        for delay in (2.5, 4.0, 8.0):
            sentences, _ = run_replay(caption_stream(MEETING, words_per_second=5, revise_after=delay,
                                                     silence_after=10))
            self.assertEqual(sentences, finals(MEETING), delay)

    def test_text_scrolling_away_loses_nothing(self):
        sentences, _ = run_replay(caption_stream(MEETING, max_chars=200))
        self.assertEqual(sentences, finals(MEETING))

    def test_unfinished_speech_is_saved_on_stop(self):
        sentences, _ = run_replay(caption_stream(MEETING, unfinished_tail="so the plan is"))
        self.assertEqual(sentences, finals(MEETING) + ["so the plan is"])

    def test_repeated_sentences_are_all_kept(self):
        spoken = ["Thank you.", "Next slide please.", "Thank you.", "Thank you.",
                  "Can everyone see my screen?", *MEETING, "Can everyone see my screen?", "Next slide please."]
        for max_chars in (150, 4000):
            sentences, _ = run_replay(caption_stream(spoken, max_chars=max_chars))
            self.assertEqual(sentences, finals(spoken), max_chars)

    def test_slow_polling_gives_the_same_transcript(self):
        polls = caption_stream(MEETING, max_chars=300)
        self.assertEqual(run_replay(replay.resample(polls, 1.5))[0], finals(MEETING))

    def test_resample_uses_latest_text(self):
        polls = [(0.0, "a"), (0.6, "b"), (1.0, "c")]
        self.assertEqual(list(replay.resample(polls, 0.5)), [(0.0, "a"), (0.5, "a"), (1.0, "c")])


class ScoringTest(unittest.TestCase):
    def test_word_errors(self):
        result = replay.word_errors("the cat sat on the mat".split(), "the cat sat on a mat too".split())
        self.assertEqual((result["substitutions"], result["deletions"], result["insertions"]), (1, 0, 1))
        self.assertAlmostEqual(result["wer"], 2 / 6, places=4)

    def test_numbers_and_case_are_normalised(self):
        self.assertEqual(replay.words("Twenty twenty six, in BERLIN."), replay.words("2026 in Berlin"))

    def test_suspected_duplicates(self):
        lines = ["[10:00:00] Revenue grew by three point five percent last.\n",
                 "[10:00:04] Revenue grew by three point five percent last quarter.\n",
                 "[10:00:08] Any questions before we move on?\n"]
        self.assertEqual(len(replay.suspected_duplicates(lines)), 1)


if __name__ == "__main__":
    unittest.main()
