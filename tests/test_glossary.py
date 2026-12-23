"""Unit tests for the glossary of names and acronyms (function.glossary)."""
import contextlib
import importlib.util
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from function import glossary  # noqa: E402
from function.glossary import Glossary, parse  # noqa: E402

_spec = importlib.util.spec_from_file_location("glossary_tool", ROOT / "scripts" / "glossary.py")
tool = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tool)

WORDS = Glossary(parse("""
# comment
SEPA: Cepa, see P A
PDF: BDF, tdf
PDA
Walter
Austria
ANTS
SharePoint
Montgomery
IT
C#: see sharp
"""))


class CorrectTest(unittest.TestCase):
    def check(self, text, expected):
        self.assertEqual(WORDS.correct(text), expected)

    def unchanged(self, *texts):
        for text in texts:
            self.check(text, text)

    def test_listed_forms_in_any_case_and_position(self):
        self.check("Cepa and CEPA and the cepa.", "SEPA and SEPA and the SEPA.")
        self.check("The see  p a wallet", "The SEPA wallet")
        self.check("In see sharp, yes", "In C#, yes")

    def test_plural_and_possessive(self):
        self.check("two BDFs, BDFS, the BDF's reader", "two PDFs, PDFs, the PDF's reader")

    def test_only_whole_words(self):
        self.unchanged("Ricepaper of the PBDFX", "The study")

    def test_another_entry_is_never_changed(self):
        self.unchanged("The PDA and the PDF")

    def test_spelled_out_acronyms(self):
        self.check("The S.E.P.A. wallet, S E P A, S-E-P-A", "The SEPA wallet, SEPA, SEPA")
        self.check("It is the S.E.P.A.", "It is the SEPA.")
        self.unchanged("Then I T can")

    def test_capitals_only_when_not_an_ordinary_word(self):
        self.check("on Sharepoint or sharepoint, the Sepa", "on SharePoint or SharePoint, the SEPA")
        self.unchanged("Ants are small, and ants eat.", "It is what it is, and It stays", "walter")

    def test_names_with_a_wrong_letter(self):
        self.check("Hi Walder, and Valter's mail to Mongomerry", "Hi Walter, and Walter's mail to Montgomery")

    def test_names_are_left_alone_when_in_doubt(self):
        self.unchanged("The Austrian law", "Falter prices", "a falter station", "Hi Wilber")
        self.assertEqual(Glossary({"Marina": [], "Karina": []}).correct("Hi Tarina"), "Hi Tarina")

    def test_words_that_differ_in_their_ending_are_both_right(self):
        words = Glossary({"Germany": [], "European": []})
        self.assertEqual(words.correct("The Germans in Europe"), "The Germans in Europe")

    def test_acronyms_with_a_small_letter(self):
        words = Glossary({"eSIM": ["ESAM"], "eBay": []})
        self.assertEqual(words.correct("The ESIM, ESAMs, E.S.I.M. and Ebay"), "The eSIM, eSIMs, eSIM and eBay")

    def test_addresses_are_not_touched(self):
        self.unchanged("Mail cepa@example.com or see https://cepa.eu/BDF and cepa.example.com")

    def test_changes(self):
        self.assertEqual(WORDS.changes("The Cepa and the PDA"), (("Cepa", "SEPA"),))

    def test_empty_glossary_changes_nothing(self):
        self.assertFalse(Glossary())
        self.assertEqual(Glossary().correct("The Cepa"), "The Cepa")

    def test_conflicting_form_is_reported_and_ignored(self):
        words = Glossary(parse("PDF: PDA\nPDA"))
        self.assertEqual(len(words.problems), 1)
        self.assertEqual(words.correct("the PDA"), "the PDA")

    def test_greek_names(self):
        words = Glossary(parse("Αθήνα: Αθύνα"))
        self.assertEqual(words.correct("Από την Αθύνα και της Αθήνας"), "Από την Αθήνα και της Αθήνας")

    def test_an_error_does_not_lose_the_captions(self):
        words = Glossary({"Walter": []})
        with mock.patch.object(words, "_correct", side_effect=RuntimeError), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(words.captions([(1.0, "Hi")]), [(1.0, "Hi")])
        self.assertFalse(words)


class LoadTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = os.path.join(folder.name, "glossary.txt")

    def load(self):
        with mock.patch.object(glossary.config, "GLOSSARY_FILE", self.file), \
                contextlib.redirect_stdout(io.StringIO()):
            return glossary.load()

    def test_missing_unreadable_and_notepad_files(self):
        self.assertFalse(self.load())
        Path(self.file).write_bytes(b"\xff\xfe\x00bad")
        self.assertFalse(self.load())
        Path(self.file).write_bytes("\ufeffSEPA: Cepa\r\n".encode("utf-8"))
        self.assertEqual(self.load().correct("The Cepa"), "The SEPA")

    def test_the_template_has_no_entries(self):
        self.assertEqual(parse(tool.TEMPLATE), {})


class ToolTest(unittest.TestCase):
    def test_suggests_similar_words_that_are_not_corrected(self):
        found = tool.suggestions(Glossary({"PDF": ["BDF"], "PDA": []}),
                                 ["[10:00:00] The BDF, the TDF and the PDA.", "[10:00:01] The TDF."])
        self.assertEqual({t: {w: len(x) for w, x in s.items()} for t, s in found.items()},
                         {"PDF": {"TDF": 2}})

    def test_corrects_a_transcript_without_overwriting(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a.txt"
            path.write_text("[10:00:00] The Cepa.\n[10:00:01] Hi.\n", encoding="utf-8")
            target = tool.correct_file(WORDS, path)
            self.assertEqual(target.read_text(encoding="utf-8"), "[10:00:00] The SEPA.\n[10:00:01] Hi.\n")
            self.assertIn("Cepa", path.read_text(encoding="utf-8"))
            with self.assertRaises(FileExistsError):
                tool.correct_file(WORDS, path)


if __name__ == "__main__":
    unittest.main()
