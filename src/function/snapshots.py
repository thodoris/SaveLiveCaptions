'''
Raw caption snapshots: what Live Captions showed at every poll of a recording.

They let scripts/replay.py run a recording through the capture pipeline again
offline, so a change to the pipeline can be measured on real captions.

File format (JSON Lines, UTF-8). The first line is a header:

    {"format": "savelivecaptions-snapshots", "version": 1, "start": <epoch seconds>, ...}

Then one line per poll, in order, with "t" = seconds since "start":

    {"t": 1.25}                                  text unchanged since the previous poll
    {"t": 1.5, "d": 0, "k": 120, "a": " more."}  text changed

A changed text is stored as an edit of the previous one, because Live Captions
mostly rewrites the end of its text and drops old lines from the top:
new = previous[d : d + k] + a.
'''
import json
import os
from collections.abc import Iterator
from os.path import commonprefix

FORMAT = "savelivecaptions-snapshots"
VERSION = 1

# Length of the start of the new text looked up in the previous one,
# to notice that lines were dropped from the top
_PROBE = 16


def diff(previous: str, new: str) -> tuple[int, int, str]:
    '''Return (d, k, a) such that new == previous[d:d + k] + a, with a short a.'''
    best = (0, len(commonprefix([previous, new])))
    probe = new[:_PROBE]
    if probe:
        drop = previous.find(probe, 1)
        if drop > 0:
            keep = len(commonprefix([previous[drop:], new]))
            if keep > best[1]:
                best = (drop, keep)
    drop, keep = best
    return drop, keep, new[keep:]


def patch(previous: str, drop: int, keep: int, added: str) -> str:
    return previous[drop:drop + keep] + added


class SnapshotWriter:
    '''Appends one line per poll to a snapshot file.'''

    def __init__(self, path: str, start: float, **header) -> None:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.path = path
        self.start = start
        self.previous = ""
        self._file = open(path, "w", encoding="utf-8", newline="\n")
        self._write({"format": FORMAT, "version": VERSION, "start": start, **header})

    def _write(self, record: dict) -> None:
        self._file.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
        self._file.flush()  # a crash loses at most the current line

    def record(self, now: float, text: str) -> None:
        entry: dict = {"t": round(now - self.start, 3)}
        if text != self.previous:
            entry["d"], entry["k"], entry["a"] = diff(self.previous, text)
            self.previous = text
        self._write(entry)

    def close(self) -> None:
        if not self._file.closed:
            self._file.close()


def read(path: str) -> tuple[dict, Iterator[tuple[float, str]]]:
    '''Return (header, iterator of (epoch time, text) for every poll).'''
    f = open(path, encoding="utf-8")
    header = json.loads(f.readline())
    if header.get("format") != FORMAT:
        f.close()
        raise ValueError(f"{path} is not a caption snapshot file")
    if header.get("version") != VERSION:
        f.close()
        raise ValueError(f"{path}: unsupported snapshot version {header.get('version')}")

    def polls() -> Iterator[tuple[float, str]]:
        text = ""
        with f:
            for line in f:
                if not line.strip():
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    break  # last line cut off by a crash
                if "a" in entry:
                    text = patch(text, entry["d"], entry["k"], entry["a"])
                yield header["start"] + entry["t"], text

    return header, polls()
