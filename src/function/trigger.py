'''
Starts a recording when the user opens Windows Live Captions, for example with
its Quick Settings button (setting RECORD_WITH_LIVE_CAPTIONS).

Windows has no event for "Live Captions was switched on", and its RunningState
registry value is not reliable. So the launcher looks for the Live Captions
window twice a second, which costs a few microseconds.
'''
import logging
import threading
from typing import Callable

log = logging.getLogger(__name__)


class CaptionsTrigger(threading.Thread):
    '''
    Calls start() once for every Live Captions window that the user opens.

    Not for a window that was already open when the trigger was created, and not
    for the one a recorder opens itself after the start hotkey.
    '''

    def __init__(self, find_window: Callable[[], int], is_recording: Callable[[], bool],
                 start: Callable[[], None], interval: float = 0.5):
        super().__init__(name="CaptionsTrigger", daemon=True)
        self._find_window = find_window
        self._is_recording = is_recording
        self._start_recording = start
        self._interval = interval
        self._handled = find_window()  # last window that was dealt with
        self._recorded = 0             # window the running recorder belongs to

    def check(self) -> None:
        # In this order: a window opened by a recorder is only seen after
        # is_recording() has become true
        window = self._find_window()
        recording = self._is_recording()

        if not recording:
            self._recorded = 0
            if window and window != self._handled:
                self._handled = self._recorded = window
                self._start_recording()
        elif window and not self._recorded:
            # started with the hotkey: this window is already being recorded
            self._handled = self._recorded = window
        # else: a new window while the previous recording is still being saved
        # is picked up as soon as that recorder has finished

    def run(self) -> None:
        pause = threading.Event()
        while True:
            try:
                self.check()
            except Exception:
                log.exception("Checking for the Live Captions window failed")
            pause.wait(self._interval)
