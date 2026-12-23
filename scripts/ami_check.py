'''
Play part of a real meeting to Windows Live Captions, record it with the app's
own capture loop, and score the transcript against the human one.

Uses the AMI Meeting Corpus (https://groups.inf.ed.ac.uk/ami/download, CC BY 4.0):
real meetings of four people, with manual transcripts. Expected in eval/ami:

    audio/ES2002a.Mix-Headset.wav      "Headset mix" of one meeting
    manual/words/ES2002a.*.words.xml   from ami_public_manual_*.zip
    manual/segments/ES2002a.*.segments.xml

    python scripts/ami_check.py ES2002a --start 120 --minutes 6
    python scripts/ami_check.py ES2002a --start 120 --minutes 6 --score TRANSCRIPT.txt

The audio plays through the default output in real time; play nothing else
meanwhile. With RECORD_WITH_LIVE_CAPTIONS switched on, the hotkey service makes
its own recording of the test as well.
'''
import argparse
import asyncio
import re
import sys
import time
import wave
import winsound
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]

import replay  # noqa: E402

AMI = ROOT / "eval" / "ami"
ID = "{http://nite.sourceforge.net/}id"
# Live Captions misses the first seconds of speech after it was opened. The audio
# starts this much earlier, and only what follows is scored.
LEAD_IN = 20.0
FILLERS = {"uh", "um", "mm", "hmm", "mhm", "erm", "er", "ah", "oh", "hm"}
# The same words written differently by the transcribers and Live Captions
SPELLINGS = {"okay": "ok", "gonna": "going to", "wanna": "want to", "gotta": "got to", "dunno": "don't know",
             "'cause": "because", "alright": "all right", "yep": "yeah", "mp3": "mp 3"}


def reference(meeting: str, start: float, end: float) -> list[tuple[float, str, str]]:
    '''(time, speaker, text) of everything said between start and end seconds, by turn.'''
    turns = []
    for path in sorted((AMI / "manual" / "segments").glob(f"{meeting}.*.segments.xml")):
        speaker = path.name.split(".")[1]
        words = list(ET.parse(AMI / "manual" / "words" / f"{meeting}.{speaker}.words.xml").getroot())
        position = {w.get(ID): i for i, w in enumerate(words)}
        for segment in ET.parse(path).getroot():
            for child in segment:
                ids = re.findall(r"id\(([^)]+)\)", child.get("href", ""))
                if not ids or ids[0] not in position:
                    continue
                text, first = "", None
                for w in words[position[ids[0]]:position.get(ids[-1], position[ids[0]]) + 1]:
                    if not w.tag.endswith("w") or not w.text or not start <= float(w.get("starttime", -1)) < end:
                        continue
                    first = float(w.get("starttime")) if first is None else first
                    text += w.text if w.get("punc") else " " + w.text
                if text.strip():
                    turns.append((first, speaker, text.strip()))
    return sorted(turns)


def spoken_words(text: str) -> list[str]:
    # AMI writes spelled letters as "T_V_"; Live Captions as "TV"
    text = re.sub(r"\b(?:[A-Za-z]_)+", lambda m: m.group().replace("_", ""), text)
    words = replay.words(text.replace("-", " "))
    words = " ".join(SPELLINGS.get(w, w) for w in words).split()
    return [w for w in words if w not in FILLERS and w != "mm'hmm"]


def cut(meeting: str, start: float, end: float, target: Path) -> None:
    with wave.open(str(AMI / "audio" / f"{meeting}.Mix-Headset.wav")) as source:
        source.setpos(int(start * source.getframerate()))
        frames = source.readframes(int((end - start) * source.getframerate()))
        with wave.open(str(target), "wb") as clip:
            clip.setparams(source.getparams())
            clip.writeframes(frames)


async def record(clip: Path, transcript: Path) -> float:
    '''Play the clip while hook() records. Returns the time at which it started playing.'''
    from function import config, livecaptions
    from function.texthook import hook

    config.GLOSSARY_FILE = ""  # measure Live Captions, not the user's own corrections
    if livecaptions.is_running():
        raise SystemExit("Close Live Captions first.")
    if not livecaptions.start():
        raise SystemExit("Live Captions could not be started.")
    stop = asyncio.Event()
    recording = asyncio.create_task(hook(str(transcript), stop))
    await asyncio.sleep(4)
    started = time.time()
    await asyncio.to_thread(winsound.PlaySound, str(clip), winsound.SND_FILENAME)
    await asyncio.sleep(6)  # let Live Captions finish its last corrections
    stop.set()
    await recording
    livecaptions.close()
    return started


def score(meeting: str, start: float, end: float, transcript: Path, played_at: float) -> None:
    turns = reference(meeting, start, end)
    ref = spoken_words(" ".join(text for _, _, text in turns))
    kept = []
    for line in transcript.read_text(encoding="utf-8").splitlines():
        shown = datetime.fromtimestamp(played_at).strftime("%Y-%m-%d ") + line[1:9]
        if datetime.strptime(shown, "%Y-%m-%d %H:%M:%S").timestamp() >= played_at + LEAD_IN:
            kept.append(replay.sentence_of(line))
    hyp = spoken_words(" ".join(kept))
    m = replay.word_errors(ref, hyp)
    print(f"{meeting} {start:.0f}-{end:.0f} s, {len({s for _, s, _ in turns})} speakers, {len(kept)} lines")
    print(f"  WER {m['wer']:.1%}: {m['substitutions']} wrong, {m['deletions']} missing, "
          f"{m['insertions']} extra; {m['reference_words']} reference words (fillers such as 'uh' ignored)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Score the app on a real meeting (AMI corpus).")
    parser.add_argument("meeting", help="for example ES2002a")
    parser.add_argument("--start", type=float, default=120, help="where to start, in seconds")
    parser.add_argument("--minutes", type=float, default=6)
    parser.add_argument("--score", type=Path, metavar="TRANSCRIPT", help="score an earlier result again")
    args = parser.parse_args()
    end = args.start + args.minutes * 60

    if args.score:
        transcript, played_at = args.score, float(args.score.with_suffix(".started").read_text())
    else:
        results = AMI / "results"
        results.mkdir(parents=True, exist_ok=True)
        name = f"{meeting_name(args.meeting)}_{args.start:.0f}s_{time.strftime('%Y-%m-%d_%H-%M-%S')}"
        clip, transcript = results / f"{name}.wav", results / f"{name}.txt"
        cut(args.meeting, args.start - LEAD_IN, end, clip)
        try:
            played_at = asyncio.run(record(clip, transcript))
        finally:
            clip.unlink()
        transcript.with_suffix(".started").write_text(str(played_at))
        turns = reference(args.meeting, args.start, end)
        transcript.with_suffix(".reference.txt").write_text(
            "".join(f"[{t:7.1f}] {speaker}: {text}\n" for t, speaker, text in turns), encoding="utf-8")
        print(f"Transcript: {transcript}")
    score(args.meeting, args.start, end, transcript, played_at)


def meeting_name(meeting: str) -> str:
    if not re.fullmatch(r"\w+", meeting):
        raise SystemExit(f"Not a meeting name: {meeting}")
    return meeting


if __name__ == "__main__":
    main()
