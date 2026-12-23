'''
Capture loop: reads the ever-changing Live Captions text and writes the transcript.

hook() polls the caption text every 250 ms and hands each reading to a
CaptionTracker (function.tracker), which keeps the transcript in step with it.
The transcript file is updated every SAVE_INTERVAL seconds and when stopped.

Every reading is also written to a snapshot file (function.snapshots), so the
recording can be replayed offline with scripts/replay.py. The settings live in
config.py.
'''
import asyncio
import time

from function import config, livecaptions
from function.save import TranscriptFile, snapshot_path
from function.snapshots import SnapshotWriter
from function.tracker import CaptionTracker


def open_snapshots(filename: str) -> SnapshotWriter | None:
    if not config.SAVE_CAPTION_SNAPSHOTS:
        return None
    path = snapshot_path(filename)
    try:
        writer = SnapshotWriter(path, time.time(), transcript=filename)
    except OSError as e:
        print(f"Could not create snapshot file {path}: {e}")
        return None
    print(f"Saving caption snapshots to {path}")
    return writer


async def save_final(transcript: TranscriptFile, tracker: CaptionTracker) -> None:
    '''Write the complete transcript; retry while another program locks the file.'''
    captions = tracker.captions(include_unfinished=True)
    for attempt in range(5):
        if attempt:
            await asyncio.sleep(0.5)
        try:
            transcript.write(captions)
            print(f"Saved {len(captions)} lines ({tracker.rewrites} corrections followed, "
                  f"{tracker.restarts} restarts of the caption text).")
            return
        except OSError as e:
            print(f"Could not save the transcript: {e}")


async def hook(filename, exit_event):
    tracker = CaptionTracker()
    transcript = TranscriptFile(filename)
    saved_at = 0.0
    unsaved = False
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

            unsaved |= tracker.poll(current_text, now)
            if unsaved and now - saved_at >= config.SAVE_INTERVAL:
                saved_at = now
                try:
                    transcript.write(tracker.captions())
                    unsaved = False
                except OSError as e:  # e.g. locked by another program; try again later
                    print(f"Could not update the transcript: {e}")

            await asyncio.sleep(0.25)  # Adjust the sleep time as needed

    except Exception as e:
        print(f"Exceptions Caught: {e}")
        return False

    finally:
        if snapshots is not None:
            snapshots.close()

        await save_final(transcript, tracker)
        print("[EXIT] Done!")
