"""Unit tests for reading AMI transcripts (scripts/ami_check.py)."""
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("ami_check", ROOT / "scripts" / "ami_check.py")
ami_check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ami_check)

HEAD = '<nite:root xmlns:nite="http://nite.sourceforge.net/">'


def words(speaker, items):
    rows = "".join(f'<w nite:id="M1.{speaker}.words{i}" starttime="{t}" endtime="{t}" {extra}>{text}</w>'
                   for i, (t, text, extra) in enumerate(items))
    return f"{HEAD}{rows}</nite:root>"


def segments(speaker, *ranges):
    rows = "".join(f'<segment><nite:child href="M1.{speaker}.words.xml#id(M1.{speaker}.words{a})..'
                   f'id(M1.{speaker}.words{b})"/></segment>' for a, b in ranges)
    return f"{HEAD}{rows}</nite:root>"


class ReferenceTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        manual = Path(folder.name) / "manual"
        (manual / "words").mkdir(parents=True)
        (manual / "segments").mkdir()
        punc = 'punc="true"'
        files = {
            "A": (words("A", [(1, "Shall", ""), (2, "we", ""), (4, "start", ""), (4, "?", punc), (9, "Thanks", "")]),
                  segments("A", (0, 3), (4, 4))),
            "B": (words("B", [(3, "Yes", ""), (3, ".", punc)]), segments("B", (0, 1))),
        }
        for speaker, (w, s) in files.items():
            (manual / "words" / f"M1.{speaker}.words.xml").write_text(w, encoding="utf-8")
            (manual / "segments" / f"M1.{speaker}.segments.xml").write_text(s, encoding="utf-8")
        patch = mock.patch.object(ami_check, "AMI", Path(folder.name))
        patch.start()
        self.addCleanup(patch.stop)

    def test_turns_of_all_speakers_in_order(self):
        self.assertEqual(ami_check.reference("M1", 0, 100),
                         [(1.0, "A", "Shall we start?"), (3.0, "B", "Yes."), (9.0, "A", "Thanks")])

    def test_only_words_in_the_time_range(self):
        self.assertEqual(ami_check.reference("M1", 2, 9), [(2.0, "A", "we start?"), (3.0, "B", "Yes.")])

    def test_fillers_and_spelled_letters(self):
        self.assertEqual(ami_check.spoken_words("Um, the T_V_ remote-control, uh."), ["the", "tv", "remote", "control"])

    def test_spelling_differences_do_not_count(self):
        self.assertEqual(ami_check.spoken_words("Okay, I'm gonna go."), ami_check.spoken_words("OK, I'm going to go."))


if __name__ == "__main__":
    unittest.main()
