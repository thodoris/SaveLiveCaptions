"""Unit tests for CaptionTracker, the transcript file and the capture loop."""
import asyncio
import os
import random
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from function import texthook  # noqa: E402
from function.save import TranscriptFile, format_line  # noqa: E402
from function.tracker import CaptionTracker, align  # noqa: E402


def track(*readings, step=1.0):
    tracker = CaptionTracker()
    for i, text in enumerate(readings):
        tracker.poll(text, i * step)
    return tracker


def sentences(tracker, **kwargs):
    return [s for _, s in tracker.captions(**kwargs)]


class AlignTest(unittest.TestCase):
    def test_top_dropped_and_tail_rewritten_at_once(self):
        previous = "This line goes away.\nThis line stays here.\nWe hired to design"
        new = "This line stays here.\nWe hired two designers."
        drop, keep = align(previous, new)
        self.assertEqual(previous[:drop], "This line goes away.\n")
        self.assertEqual(previous[drop:drop + keep], "This line stays here.\nWe hired t")

    def test_repeated_line_at_the_top(self):
        previous = "Next slide please.\nFirst topic.\nNext slide please.\nSecond topic."
        self.assertEqual(align(previous, "Next slide please.\nSecond topic. And")[0],
                         len("Next slide please.\nFirst topic.\n"))


class CaptionTrackerTest(unittest.TestCase):
    def test_moved_sentence_end(self):
        # seen in a live test: words used to appear twice
        tracker = track("The office opens in March as planned.",
                        "The office opens in March. As planned, we hired",
                        "The office opens in March. As planned, we hired four engineers.")
        self.assertEqual(sentences(tracker), ["The office opens in March.", "As planned, we hired four engineers."])

    def test_unfinished_sentence_only_on_request(self):
        tracker = track("It is done. And now we")
        self.assertEqual(sentences(tracker), ["It is done."])
        self.assertEqual(sentences(tracker, include_unfinished=True), ["It is done.", "And now we"])

    def test_time_is_when_the_draft_appeared(self):
        tracker = track("Good morning.", "Good morning. We hired to designers.",
                        "Good morning. We hired two designers.")
        self.assertEqual(tracker.captions(), [(0.0, "Good morning."), (1.0, "We hired two designers.")])

    def test_new_text_after_a_restart_keeps_the_old_one(self):
        old = "The first part of the meeting was about the budget. Everybody agreed with the numbers."
        tracker = track(*[old] * 1, "", old + " Then a break.", step=20)
        tracker.poll("Welcome back.", 100)
        tracker.poll("Welcome back. We continue.", 101)
        self.assertEqual(tracker.restarts, 1)
        self.assertEqual(sentences(tracker), [
            "The first part of the meeting was about the budget.", "Everybody agreed with the numbers.",
            "Then a break.", "Welcome back.", "We continue."])

    def test_first_words_may_be_rewritten_completely(self):
        self.assertEqual(sentences(track("Could", "Good mourning", "Good morning everyone.")),
                         ["Good morning everyone."])

    def test_random_speech_with_rewrites_and_scrolling(self):
        # tail rewrites and dropped lines in the same reading, many equal lines
        rng = random.Random(5)
        words = "yes no we hired two designers last quarter in Berlin okay".split()
        for _ in range(30):
            tracker, lines, top = CaptionTracker(), [], 0
            for i in range(120):
                lines.append(" ".join(rng.choices(words, k=rng.randint(1, 9))).capitalize() + ".")
                if rng.random() < 0.5 and i:
                    lines[-2] = lines[-2][:-1] + " corrected."
                while len("\n".join(lines[top:])) > 500:
                    top += 1
                tracker.poll("\n".join(lines[top:]), i)
            self.assertEqual(sentences(tracker), lines)
            self.assertEqual(tracker.restarts, 0)


class TranscriptFileTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "t.txt")

    def check(self, captions):
        with open(self.path, encoding="utf-8") as f:
            self.assertEqual(f.read(), "".join(map(format_line, captions)))

    def test_follows_every_change(self):
        rng = random.Random(1)
        file, captions = TranscriptFile(self.path), []
        for i in range(200):
            if captions and rng.random() < 0.5:
                captions = captions[:-rng.randint(1, 3)]
            captions = captions + [(i, rng.choice(["Yes.", "Καλημέρα σε όλους.", "We hired two designers."]))]
            file.write(captions)
            self.check(captions)

    def test_no_file_without_captions(self):
        TranscriptFile(self.path).write([])
        self.assertFalse(os.path.exists(self.path))

    def test_rewritten_when_deleted_or_edited(self):
        file, captions = TranscriptFile(self.path), [(0, "One."), (1, "Two.")]
        file.write(captions)
        os.remove(self.path)
        captions = captions + [(2, "Three.")]
        file.write(captions)
        self.check(captions)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write("my note")
        captions = captions + [(3, "Four.")]
        file.write(captions)
        self.check(captions)


class HookTest(unittest.TestCase):
    '''The capture loop with a simulated Live Captions window.'''

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "t.txt")
        self.connections: list[bool] = []
        self.glossary = os.path.join(folder.name, "glossary.txt")  # not the user's own
        patch = mock.patch.object(texthook.config, "GLOSSARY_FILE", self.glossary)
        patch.start()
        self.addCleanup(patch.stop)

    def record(self, readings, window_open=lambda: True, stop_at_end=True):
        '''Run hook() over the readings; an exception among them is raised by that read.'''
        remaining = list(readings)
        exit_event = asyncio.Event()

        class Control:
            @property
            def Name(self):
                reading = remaining.pop(0) if remaining else OSError("no more readings")
                if not remaining and stop_at_end:
                    exit_event.set()
                if isinstance(reading, Exception):
                    raise reading
                return reading

        def find_captions(new_connection=False):
            self.connections.append(new_connection)
            return Control()

        real_sleep = asyncio.sleep

        async def run():
            with mock.patch.object(texthook.livecaptions, "window_handle", return_value=1234), \
                    mock.patch.object(texthook.livecaptions, "find_captions", find_captions), \
                    mock.patch.object(texthook, "user32", mock.Mock(IsWindow=lambda hwnd: window_open())), \
                    mock.patch.object(texthook.asyncio, "sleep", lambda seconds: real_sleep(0)), \
                    mock.patch.object(texthook.config, "SAVE_INTERVAL", 0.0), \
                    redirect_stdout(StringIO()) as log:
                await asyncio.wait_for(texthook.hook(self.path, exit_event), 10)
            self.log = log.getvalue()

        asyncio.run(run())
        return self.saved(self.path)

    def saved(self, path):
        with open(path, encoding="utf-8") as f:
            return [line[11:].rstrip("\n") for line in f]

    def test_corrections_and_last_words_are_saved(self):
        self.assertEqual(
            self.record(["We hired to designers.", "We hired two designers. Thank you", "",
                         "We hired two designers. Thank you all"]),
            ["We hired two designers.", "Thank you all"])
        self.assertTrue(os.path.exists(os.path.join(os.path.dirname(self.path), "snapshots", "t.snapshots.jsonl")))

    def test_glossary_corrects_the_transcript_but_not_the_snapshots(self):
        with open(self.glossary, "w", encoding="utf-8") as f:
            f.write("SEPA: Cepa\n")
        self.assertEqual(self.record(["The Cepa wallet.", "The Cepa wallet. Thanks."]), ["The SEPA wallet.", "Thanks."])
        with open(os.path.join(os.path.dirname(self.path), "snapshots", "t.snapshots.jsonl"), encoding="utf-8") as f:
            self.assertNotIn("SEPA", f.read())

    def test_recording_continues_after_read_errors(self):
        error = OSError("Catastrophic failure")
        self.assertEqual(
            self.record(["All good so far. And", error, error, error, "All good so far. And it goes on.",
                         error, "All good so far. And it goes on. Thanks."]),
            ["All good so far.", "And it goes on.", "Thanks."])
        # first look the control up again, then also renew the connection
        self.assertEqual(self.connections, [False, False, True, True, False])
        self.assertEqual(self.log.count("works again"), 2)

    def test_stopping_while_reads_fail_saves_what_was_shown(self):
        error = OSError("Catastrophic failure")
        self.assertEqual(self.record(["All good so far. And", error, error]), ["All good so far.", "And"])

    def test_closing_live_captions_ends_the_recording_and_saves(self):
        closing = iter([True, True, False])  # still there when the first read fails
        window_open = lambda: next(closing, False)  # noqa: E731
        self.assertEqual(self.record(["All good so far. And"], window_open, stop_at_end=False),
                         ["All good so far.", "And"])
        self.assertIn("Live Captions was closed.", self.log)

    def test_locked_transcript_is_saved_under_another_name(self):
        real_open = open

        def locked(path, *args, **kwargs):
            if path == self.path:
                raise PermissionError("in use")
            return real_open(path, *args, **kwargs)

        with mock.patch("function.save.open", locked, create=True), self.assertRaises(FileNotFoundError):
            self.record(["All good so far."])
        self.assertEqual(self.saved(self.path.replace("t.txt", "t_complete.txt")), ["All good so far."])


if __name__ == "__main__":
    unittest.main()
