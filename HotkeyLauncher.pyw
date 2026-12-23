'''
Resident background service that owns the global START hotkey.

Started at login by the Startup-folder shortcut that scripts/install.ps1
creates. On START_HOTKEY (default Win+Alt+C) it launches the recording
worker, AutoStartLiveCaptions.py, as a separate process; the worker itself
listens for STOP_HOTKEY. With RECORD_WITH_LIVE_CAPTIONS it also launches the
worker when the user opens Live Captions. Logs go to logs/launcher.log.
'''
import subprocess
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from function import config, livecaptions, winapi  # noqa: E402
from function.applog import setup_logging  # noqa: E402
from function.hotkeys import HotkeyListener, format_hotkey  # noqa: E402
from function.trigger import CaptionsTrigger  # noqa: E402

WORKER = ROOT / "AutoStartLiveCaptions.py"
MUTEX_NAME = "Local\\SaveLiveCaptionsHotkeyLauncher"

log = setup_logging("launcher")


def _pythonw() -> str:
    '''Prefer the windowless interpreter next to the one running us.'''
    candidate = Path(sys.executable).with_name("pythonw.exe")
    return str(candidate) if candidate.exists() else sys.executable


class Launcher:
    def __init__(self) -> None:
        self.worker: subprocess.Popen | None = None
        self._lock = threading.Lock()  # hotkey and trigger run on their own threads

    def is_recording(self) -> bool:
        with self._lock:
            return self._worker_running()

    def _worker_running(self) -> bool:
        return self.worker is not None and self.worker.poll() is None

    def on_start_hotkey(self) -> None:
        self._start(f"{format_hotkey(config.START_HOTKEY)} pressed")

    def on_captions_opened(self) -> None:
        self._start("Live Captions was opened", "--attach")

    def _start(self, reason: str, *arguments: str) -> None:
        with self._lock:
            if self._worker_running():
                log.info("%s; ignored: a recording is already running (stop it with %s).",
                         reason, format_hotkey(config.STOP_HOTKEY))
                if config.HOTKEY_FEEDBACK_SOUND:
                    winapi.beep(winapi.MB_ICONWARNING)
                return

            log.info("%s; starting recorder.", reason)
            if config.HOTKEY_FEEDBACK_SOUND:
                winapi.beep()
            try:
                self.worker = subprocess.Popen(
                    [_pythonw(), str(WORKER), *arguments],
                    cwd=ROOT,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                log.info("Recorder started (pid %d).", self.worker.pid)
            except OSError:
                log.exception("Could not start the recorder")


def main() -> int:
    log.info("=" * 60)
    log.info("SaveLiveCaptions hotkey launcher starting from %s", ROOT)

    if not winapi.acquire_single_instance_mutex(MUTEX_NAME):
        log.info("Another launcher is already running; exiting.")
        return 0

    launcher = Launcher()
    listener = HotkeyListener({config.START_HOTKEY: launcher.on_start_hotkey})
    listener.start()
    listener.wait_until_ready()

    if listener.failed:
        winapi.message_box(
            "SaveLiveCaptions",
            f"Could not register the hotkey {format_hotkey(config.START_HOTKEY)}.\n\n"
            "Another program is probably using it. Change START_HOTKEY in\n"
            f"{ROOT / 'src' / 'function' / 'config.py'}\n"
            "and run install.cmd -Restart.",
            winapi.MB_ICONERROR,
        )
        return 1

    log.info("Ready. Press %s to record, %s to stop.",
             format_hotkey(config.START_HOTKEY), format_hotkey(config.STOP_HOTKEY))
    if config.RECORD_WITH_LIVE_CAPTIONS:
        CaptionsTrigger(livecaptions.window_handle, launcher.is_recording,
                        launcher.on_captions_opened).start()
        log.info("Opening Live Captions also starts a recording.")
    listener.join()
    return 0


if __name__ == "__main__":
    sys.exit(main())
