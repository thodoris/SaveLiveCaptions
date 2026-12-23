'''
Capture loop: reads the ever-changing Live Captions text and writes the transcript.

hook() polls the caption text every 250 ms and hands each reading to a
CaptionTracker (function.tracker), which decides which sentences to append
and which earlier lines to replace. When stopped, the pending and trailing
sentences are flushed and the file is cleaned by Deduplicator.cleanup_file.

Every reading is also written to a snapshot file (function.snapshots), so the
recording can be replayed offline with scripts/replay.py. Thresholds and the
SAVE_CAPTION_SNAPSHOTS switch live in config.py.
'''
import asyncio
import time

from function import config, livecaptions
from function.save import save_replace_txt, save_txt, snapshot_path
from function.snapshots import SnapshotWriter
from function.tracker import (  # noqa: F401  (re-exported for callers and tests)
    Action, Append, CaptionTracker, Replace, deduper,
    find_and_replace_similar, is_incomplete_sentence, split_into_sentences,
)


async def apply_action(filename: str, action: Action) -> None:
    if isinstance(action, Append):
        await save_txt(filename, action.caption)
    else:
        await save_replace_txt(filename, action.old, action.new)


def open_snapshots(filename: str) -> SnapshotWriter | None:
    if not config.SAVE_CAPTION_SNAPSHOTS:
        return None
    path = snapshot_path(filename)
    try:
        writer = SnapshotWriter(path, time.time(),
                                transcript=filename,
                                stable_threshold=config.STABLE_THRESHOLD,
                                stable_seconds=config.STABLE_SECONDS,
                                similarity=config.SIMILARITY)
    except OSError as e:
        print(f"Could not create snapshot file {path}: {e}")
        return None
    print(f"Saving caption snapshots to {path}")
    return writer


def lc_detect() -> bool:
    found = livecaptions.is_running()
    print("Live Captions Found" if found else "Live Captions Not Found")
    return found


async def hook(filename, exit_event):
    tracker = CaptionTracker()
    snapshots: SnapshotWriter | None = None

    try:
        captions_window = livecaptions.find_window()
        if captions_window is None:
            print("Live Captions Not Found")
            return False

        # Live Captions only creates the text control once the first caption
        # appears, which can take a while if nobody is speaking yet.
        # Keep waiting until the user stops the recording.
        print("Waiting for the first caption...")
        captions_scrollviewer = None
        while captions_scrollviewer is None:
            if exit_event.is_set():
                return False
            if not captions_window.Exists(0):
                print("ERROR: Live Captions window was closed.")
                return False
            captions_scrollviewer = livecaptions.find_captions_control(captions_window, timeout=0)
            if captions_scrollviewer is None:
                await asyncio.sleep(0.5)
        print("CaptionsScrollViewer found.")

        print("Start capture...")
        print(f"Settings: STABLE_THRESHOLD={config.STABLE_THRESHOLD}, "
              f"STABLE_SECONDS={config.STABLE_SECONDS}, SIMILARITY={config.SIMILARITY}")
        snapshots = open_snapshots(filename)

        while not exit_event.is_set():
            current_text = captions_scrollviewer.Name.strip()
            now = time.time()

            if snapshots is not None:
                try:
                    snapshots.record(now, current_text)
                except Exception as e:  # never let the snapshot file end a recording
                    print(f"Snapshot recording stopped: {e}")
                    snapshots.close()
                    snapshots = None

            if not current_text:
                await asyncio.sleep(0.5)
                continue

            for action in tracker.poll(current_text, now):
                await apply_action(filename, action)

            await asyncio.sleep(0.25)  # Adjust the sleep time as needed

    except Exception as e:
        print(f"Exceptions Caught: {e}")
        return False

    finally:
        if snapshots is not None:
            snapshots.close()

        # save the last sentences when exit
        try:
            for action in tracker.finish(time.time()):
                await apply_action(filename, action)
        except Exception as e:
            print(f"Error saving last sentences: {e}")

        await asyncio.to_thread(deduper.cleanup_file, filename)

        print("[EXIT] Done!")
