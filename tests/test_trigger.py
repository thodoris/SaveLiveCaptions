"""Unit tests for starting a recording when Live Captions is opened."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from function.trigger import CaptionsTrigger  # noqa: E402


class CaptionsTriggerTest(unittest.TestCase):
    def setUp(self):
        self.window = 0          # handle of the open Live Captions window
        self.recording = False
        self.started = 0
        self.trigger = self.make()

    def make(self):
        return CaptionsTrigger(lambda: self.window, lambda: self.recording, self.start)

    def start(self):
        self.started += 1
        self.recording = True

    def step(self, window=None, recording=None):
        if window is not None:
            self.window = window
        if recording is not None:
            self.recording = recording
        for _ in range(3):
            self.trigger.check()
        return self.started

    def test_each_opening_starts_one_recording(self):
        self.assertEqual(self.step(), 0)
        self.assertEqual(self.step(window=1), 1)
        self.assertEqual(self.step(window=0, recording=False), 1)
        self.assertEqual(self.step(window=2), 2)

    def test_window_already_open_at_login_is_left_alone(self):
        self.window = 1
        self.trigger = self.make()
        self.assertEqual(self.step(), 0)

    def test_hotkey_recording_is_not_started_twice(self):
        self.step(recording=True)                       # hotkey pressed, recorder is starting
        self.assertEqual(self.step(window=1), 0)        # it opens Live Captions
        self.assertEqual(self.step(recording=False), 0)  # stopped, Live Captions left open
        self.assertEqual(self.step(window=0), 0)
        self.assertEqual(self.step(window=2), 1)

    def test_stop_hotkey_with_live_captions_left_open(self):
        self.step(window=1)
        self.assertEqual(self.step(recording=False), 1)

    def test_reopened_while_the_last_recording_is_being_saved(self):
        self.step(window=1)
        self.assertEqual(self.step(window=2), 1)
        self.assertEqual(self.step(recording=False), 2)

    def test_closed_again_before_the_last_recording_was_saved(self):
        self.step(window=1)
        self.step(window=2)
        self.step(window=0)
        self.assertEqual(self.step(recording=False), 1)


if __name__ == "__main__":
    unittest.main()
