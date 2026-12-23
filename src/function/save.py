'''
Writing captions to the transcript file.

Each line is "[HH:MM:SS] sentence". Live Captions keeps correcting its last few
sentences, so the end of the file is rewritten while recording.
'''
import os
import time
import tkinter as tk
from tkinter import filedialog

from function import config

save_dir = os.path.expandvars(os.path.expanduser(config.SAVE_DIR)) if config.SAVE_DIR else ""


def choose_save_dir() -> str:
    '''
    Return the path of a new timestamped transcript file.
    If no save directory is configured, ask once with a folder picker.
    '''
    global save_dir

    timestamp = time.strftime("%Y-%m-%d_%H-%M-%S", time.localtime())

    if not save_dir:
        root = tk.Tk()
        root.withdraw()
        save_dir = filedialog.askdirectory(
            title="choose direction",
            initialdir=os.path.expanduser("~")
        )
        root.destroy()

        if not save_dir:
            save_dir = config.DEFAULT_SAVE_DIR

    os.makedirs(save_dir, exist_ok=True)
    return os.path.join(save_dir, f"{timestamp}_captions.txt")


def format_line(caption: tuple[float, str]) -> str:
    '''Transcript line "[HH:MM:SS] sentence" plus newline for a (time, sentence) caption.'''
    t, cap = caption
    return f"[{time.strftime('%H:%M:%S', time.localtime(t))}] {cap}\n"


def snapshot_path(filename: str) -> str:
    '''Where the raw caption snapshots of a transcript go: snapshots/<name>.snapshots.jsonl.'''
    folder, name = os.path.split(filename)
    return os.path.join(folder, "snapshots", os.path.splitext(name)[0] + ".snapshots.jsonl")


class TranscriptFile:
    '''Keeps a transcript file equal to a list of captions, rewriting only what changed.'''

    def __init__(self, filename: str) -> None:
        self.filename = filename
        self._written: list[bytes] = []

    def write(self, captions: list[tuple[float, str]]) -> None:
        '''Update the file. It is created with the first caption. Raises OSError.'''
        lines = [format_line(c).replace("\n", os.linesep).encode("utf-8") for c in captions]
        if lines == self._written:
            return

        same = 0
        for old, new in zip(self._written, lines):
            if old != new:
                break
            same += 1
        offset = sum(map(len, self._written[:same]))

        # Start over if the file was moved, deleted or edited in the meantime
        try:
            unchanged = os.path.getsize(self.filename) == sum(map(len, self._written))
        except FileNotFoundError:
            unchanged = False
        if not self._written or not unchanged:
            same = offset = 0

        with open(self.filename, "r+b" if offset else "wb") as f:
            f.seek(offset)
            f.write(b"".join(lines[same:]))
            f.truncate()
        self._written = lines
