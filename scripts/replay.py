'''
Replay a recording's caption snapshots through the capture pipeline, offline.

Every recording also saves what Live Captions showed at each poll to
<save folder>\\snapshots\\<name>.snapshots.jsonl (config.SAVE_CAPTION_SNAPSHOTS).
This script feeds those readings to the same CaptionTracker the recorder
uses, applies the same cleanup, and reports how the transcript came out.
Run it before and after a change to the pipeline to measure the change.

    python scripts/replay.py SNAPSHOTS.jsonl
    python scripts/replay.py SNAPSHOTS.jsonl --reference corrected.txt --out replayed.txt
    python scripts/replay.py SNAPSHOTS.jsonl --json metrics.json

The reference is a hand-corrected transcript of the same recording: plain
text, or lines in the "[HH:MM:SS] sentence" format. Word error rate (WER) is
computed after the same normalisation the deduplicator uses (lower case,
spoken numbers as digits), with punctuation ignored.
'''
import argparse
import json
import os
import re
import sys
import tempfile
from collections.abc import Iterable, Iterator
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from function import snapshots  # noqa: E402
from function.dedup import Deduplicator  # noqa: E402
from function.save import format_line, replace_caption_line  # noqa: E402
from function.tracker import Append, CaptionTracker  # noqa: E402

TIMESTAMP = re.compile(r"^\s*\[\d{2}:\d{2}:\d{2}\]\s*")
deduper = Deduplicator()


# ------------------------------------------------------------
# Replay
# ------------------------------------------------------------

def resample(polls: Iterable[tuple[float, str]], interval: float) -> Iterator[tuple[float, str]]:
    '''Poll every interval seconds instead of at the recorded poll times.'''
    polls = list(polls)
    if not polls:
        return
    t, end, i, text = polls[0][0], polls[-1][0], 0, ""
    while t <= end:
        while i < len(polls) and polls[i][0] <= t:
            text = polls[i][1]
            i += 1
        yield t, text
        t += interval


def replay(polls: Iterable[tuple[float, str]]) -> tuple[list[str], dict]:
    '''Run the polls through a CaptionTracker. Returns (transcript lines, counters).'''
    tracker = CaptionTracker()
    lines: list[str] = []
    stats = {"polls": 0, "polls_with_text": 0, "text_changes": 0,
             "appends": 0, "replaces": 0, "replaces_not_found": 0,
             "duration_s": 0.0}
    first = last = None
    previous = None

    def apply(actions) -> None:
        for action in actions:
            if isinstance(action, Append):
                lines.append(format_line(action.caption))
                stats["appends"] += 1
            else:
                stats["replaces"] += 1
                if not replace_caption_line(lines, action.old, action.new):
                    stats["replaces_not_found"] += 1

    for now, text in polls:
        first = now if first is None else first
        last = now
        stats["polls"] += 1
        if text != previous:
            stats["text_changes"] += 1
            previous = text
        if not text:
            continue
        stats["polls_with_text"] += 1
        apply(tracker.poll(text, now))

    if last is not None:
        apply(tracker.finish(last))
        stats["duration_s"] = round(last - first, 1)
    return lines, stats


def cleanup(lines: list[str]) -> list[str]:
    '''Apply Deduplicator.cleanup_file, as the recorder does when it stops.'''
    fd, path = tempfile.mkstemp(suffix=".txt")
    os.close(fd)
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.writelines(lines)
        deduper.cleanup_file(path)
        with open(path, encoding="utf-8") as f:
            return f.readlines()
    finally:
        os.remove(path)


# ------------------------------------------------------------
# Scoring
# ------------------------------------------------------------

def sentence_of(line: str) -> str:
    return TIMESTAMP.sub("", line).strip()


def words(text: str) -> list[str]:
    return re.findall(r"[\w']+", deduper.normalize_sentence(text))


def word_errors(reference: list[str], hypothesis: list[str]) -> dict:
    '''Word-level edit distance: substitutions, deletions, insertions. O(len(ref) * len(hyp)).'''
    # each cell: (errors, substitutions, deletions, insertions)
    previous = [(j, 0, 0, j) for j in range(len(hypothesis) + 1)]
    for i, ref_word in enumerate(reference, 1):
        current = [(i, 0, i, 0)]
        for j, hyp_word in enumerate(hypothesis, 1):
            diag = previous[j - 1]
            if ref_word == hyp_word:
                best = diag
            else:
                up, left = previous[j], current[j - 1]
                best = min(
                    (diag[0] + 1, diag[1] + 1, diag[2], diag[3]),
                    (up[0] + 1, up[1], up[2] + 1, up[3]),
                    (left[0] + 1, left[1], left[2], left[3] + 1),
                )
            current.append(best)
        previous = current
    errors, subs, dels, ins = previous[-1]
    n = len(reference)
    return {"wer": round(errors / n, 4) if n else None, "reference_words": n,
            "hypothesis_words": len(hypothesis),
            "substitutions": subs, "deletions": dels, "insertions": ins}


def suspected_duplicates(lines: list[str], window: int = 3) -> list[tuple[str, str]]:
    '''Pairs of nearby lines that look like two versions of one sentence.'''
    sentences = [sentence_of(line) for line in lines]
    pairs = []
    for i, a in enumerate(sentences):
        for b in sentences[i + 1:i + 1 + window]:
            ca, cb = deduper.comparable(a), deduper.comparable(b)
            if not ca or not cb:
                continue
            short, long_ = sorted((ca, cb), key=len)
            if short in long_ or deduper.similarity_ratio(a, b) >= 0.85:
                pairs.append((a, b))
    return pairs


def read_reference(path: str) -> list[str]:
    with open(path, encoding="utf-8") as f:
        return words(" ".join(sentence_of(line) for line in f))


# ------------------------------------------------------------
# Command line
# ------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[1],
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("snapshots", help="a .snapshots.jsonl file")
    parser.add_argument("--reference", help="hand-corrected transcript, to compute WER")
    parser.add_argument("--out", help="write the replayed transcript (after cleanup) here")
    parser.add_argument("--raw-out", help="write the replayed transcript before cleanup here")
    parser.add_argument("--no-cleanup", action="store_true", help="skip Deduplicator.cleanup_file")
    parser.add_argument("--poll-interval", type=float,
                        help="poll every N seconds instead of at the recorded poll times")
    parser.add_argument("--json", metavar="PATH", help="also write the metrics as JSON ('-' for stdout)")
    parser.add_argument("--show-duplicates", action="store_true", help="list the suspected duplicates")
    parser.add_argument("-v", "--verbose", action="store_true", help="show the pipeline's own log lines")
    args = parser.parse_args(argv)

    header, polls = snapshots.read(args.snapshots)
    if args.poll_interval:
        polls = resample(polls, args.poll_interval)

    log = StringIO()
    with redirect_stdout(sys.stdout if args.verbose else log):
        raw, stats = replay(polls)
        final = raw if args.no_cleanup else cleanup(raw)

    for path, lines in ((args.raw_out, raw), (args.out, final)):
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.writelines(lines)

    duplicates = suspected_duplicates(final)
    metrics = {
        "snapshots": os.path.abspath(args.snapshots),
        "settings": {"stable_threshold": header.get("stable_threshold"),
                     "poll_interval": args.poll_interval or "recorded"},
        **stats,
        "raw_lines": len(raw),
        "final_lines": len(final),
        "removed_by_cleanup": len(raw) - len(final),
        "suspected_duplicates": len(duplicates),
    }
    if args.reference:
        reference = read_reference(args.reference)
        metrics["raw"] = word_errors(reference, words(" ".join(map(sentence_of, raw))))
        metrics["final"] = word_errors(reference, words(" ".join(map(sentence_of, final))))

    print(f"Replayed {metrics['snapshots']}")
    print(f"  duration            : {stats['duration_s']} s, {stats['polls']} polls, "
          f"{stats['text_changes']} text changes")
    print(f"  appends / replaces  : {stats['appends']} / {stats['replaces']}"
          + (f" ({stats['replaces_not_found']} replaced line not found)" if stats["replaces_not_found"] else ""))
    removed_pct = f" ({100 * metrics['removed_by_cleanup'] / len(raw):.0f}%)" if raw else ""
    print(f"  lines raw -> final  : {len(raw)} -> {len(final)}, "
          f"{metrics['removed_by_cleanup']} removed by cleanup{removed_pct}")
    print(f"  suspected duplicates: {len(duplicates)} nearby pairs left in the final transcript")
    if args.reference:
        for label in ("raw", "final"):
            m = metrics[label]
            print(f"  WER {label:<5}           : {m['wer']:.1%} "
                  f"(sub {m['substitutions']}, del {m['deletions']}, ins {m['insertions']}; "
                  f"{m['reference_words']} reference words)")
    if args.show_duplicates:
        for a, b in duplicates:
            print(f"    - {a}\n      {b}")

    if args.json:
        text = json.dumps(metrics, ensure_ascii=False, indent=2)
        if args.json == "-":
            print(text)
        else:
            with open(args.json, "w", encoding="utf-8") as f:
                f.write(text + "\n")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    sys.exit(main())
