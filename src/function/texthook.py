'''
Capture loop: reads the ever-changing Live Captions text and writes the transcript.

hook() polls the caption text every 250 ms and hands each reading to a
CaptionTracker (function.tracker), which keeps the transcript in step with it.
The transcript file is updated every SAVE_INTERVAL seconds and when stopped, with
names and acronyms corrected from the user's glossary (function.glossary).

Every reading is also written, uncorrected, to a snapshot file
(function.snapshots), so the recording can be replayed offline with
scripts/replay.py. The settings live in config.py.
'''
import asyncio
import os
import time
import traceback

from function import config, glossary, livecaptions
from function.save import TranscriptFile, snapshot_path
from function.snapshots import SnapshotWriter
from function.tracker import CaptionTracker
from function.winapi import user32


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


async def save_final(transcript: TranscriptFile, tracker: CaptionTracker, words: glossary.Glossary) -> None:
    '''Write the complete transcript; retry while another program locks the file.'''
    shown = tracker.captions(include_unfinished=True)
    if not shown:
        print("No captions were shown; nothing to save.")
        return
    captions = words.captions(shown)
    corrected = glossary.count_changes(words, [sentence for _, sentence in shown]).total()
    if corrected:
        print(f"Glossary: {corrected} names and acronyms corrected.")
    name, extension = os.path.splitext(transcript.filename)
    for attempt in range(6):
        if attempt:
            await asyncio.sleep(0.5)
        if attempt == 5:  # still locked: better a second file than none
            transcript = TranscriptFile(f"{name}_complete{extension}")
        try:
            transcript.write(captions)
            print(f"Saved {len(captions)} lines to {transcript.filename} "
                  f"({tracker.rewrites} corrections followed, "
                  f"{tracker.restarts} restarts of the caption text).")
            return
        except OSError as e:
            print(f"Could not save the transcript: {e}")


async def was_closed(hwnd: int) -> bool:
    '''After a failed read: was the Live Captions window closed? It may take a moment to go.'''
    for _ in range(5):
        if not user32.IsWindow(hwnd):
            return True
        await asyncio.sleep(0.2)
    return False


async def hook(filename, exit_event) -> None:
    '''
    Record until exit_event is set or Live Captions is closed, then save.

    Reading the captions can fail while Live Captions is still open. The control
    is then looked up again until it works. Live Captions keeps several minutes of
    text, so a short interruption loses nothing.
    '''
    tracker = CaptionTracker()
    words = glossary.load()
    transcript = TranscriptFile(filename)
    saved_at = 0.0
    unsaved = False
    snapshots: SnapshotWriter | None = None

    try:
        hwnd = livecaptions.window_handle()

        # Live Captions only creates the text control once the first caption
        # appears, which can take a while if nobody is speaking yet.
        # Keep waiting until the user stops the recording.
        print("Waiting for the first caption...")
        control = None
        while control is None:
            if exit_event.is_set():
                return
            if not hwnd or not user32.IsWindow(hwnd):
                print("Live Captions was closed before the first caption.")
                return
            control = livecaptions.find_captions()
            if control is None:
                await asyncio.sleep(0.5)

        print("Start capture...")
        snapshots = open_snapshots(filename)
        failures = 0
        failed_at = 0.0

        while not exit_event.is_set():
            try:
                current_text = control.Name.strip()
            except Exception as e:
                if not failures:
                    failed_at = time.time()
                closed = not user32.IsWindow(hwnd) if failures else await was_closed(hwnd)
                if closed:
                    print("Live Captions was closed.")
                    return
                failures += 1
                if failures == 1:
                    print(f"Reading the captions failed; trying again: {e}")
                control = livecaptions.find_captions(new_connection=failures > 1) or control
                await asyncio.sleep(0.5)
                continue

            now = time.time()
            if failures:
                print(f"Reading the captions works again after {now - failed_at:.1f} s.")
                failures = 0

            if snapshots is not None:
                try:
                    snapshots.record(now, current_text)
                except Exception as e:  # never let the snapshot file end a recording
                    print(f"Snapshot recording stopped: {e}")
                    snapshots.close()
                    snapshots = None

            if not current_text:
                # Nothing shown, or a control that is no longer in use
                control = livecaptions.find_captions() or control
                await asyncio.sleep(0.5)
                continue

            unsaved |= tracker.poll(current_text, now)
            if unsaved and now - saved_at >= config.SAVE_INTERVAL:
                saved_at = now
                try:
                    transcript.write(words.captions(tracker.captions()))
                    unsaved = False
                except OSError as e:  # e.g. locked by another program; try again later
                    print(f"Could not update the transcript: {e}")

            await asyncio.sleep(0.25)  # Adjust the sleep time as needed

    except Exception:
        print(f"The recording ended unexpectedly:\n{traceback.format_exc()}")

    finally:
        if snapshots is not None:
            snapshots.close()

        await save_final(transcript, tracker, words)
        print("[EXIT] Done!")
