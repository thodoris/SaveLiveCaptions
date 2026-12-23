# Improvement plan: caption accuracy and performance

Working notes for improving the transcripts this fork produces. Started on
2026-12-05 from a review of the capture pipeline. Update the **Status** column
and the log at the bottom as work lands, so the next session can continue.

## Status on 2026-12-23

Steps 1 to 5 are done, on the branch `improve/replay-harness` (pushed, not merged
into `main`). Transcripts now contain exactly what Live Captions finally showed, plus the
corrections of the glossary. What remains wrong is what Live Captions misheard or
missed: 20.7% word errors on five minutes of a real meeting with four speakers.

Next:

1. **Record a normal meeting.** Error recovery and the glossary have been tested on
   recorded data only. Look for wrong corrections in the transcript, and for
   "Reading the captions failed" in `logs/recorder.log`.
2. If that goes well, merge the branch into `main`.
3. Correct parts of own recordings by hand for the evaluation set (1b). Decide on
   steps 6 to 8 with it, not before.

## Findings (review of 2026-12-05)

The defects in this review are fixed, except the warm-up loss: Live Captions misses
the first seconds of speech after it was opened.

### How capture worked at that time

`texthook.hook()` reads the whole Live Captions text (`CaptionsScrollViewer.Name`)
every 250 ms, re-splits all of it into sentences, and appends a sentence once the
*exact same string* has been seen in `STABLE_THRESHOLD` (3) consecutive polls.
A similar sentence saved in the last 3 seconds is replaced in place if the new
one is "better". On stop, `Deduplicator.cleanup_file` runs three passes to merge
near-duplicates, drop fragments, and remove global duplicates.

### Root cause of most accuracy loss

Live Captions keeps rewriting the last one or two sentences for several seconds.
Each rewrite is a new string, so it restarts the stability counter or, once
stable for 750 ms, is saved as another line. Revisions that arrive after the
3 s replace window are lost or duplicated. The cleanup at stop then has to guess
which version to keep, and sometimes keeps a fragment.

Evidence from `logs/recorder.log` (Sep to Nov 2026): 4,180 saves vs 170
in-place replacements. The 2026-10-29 recording went from 907 lines to 667
after cleanup (26% duplicates or fragments). Fragments such as `Today.` were saved
as lines of their own. One recording ended on a COM "Catastrophic failure".

### Smaller defects found

- `save_replace_txt` finds the line to replace by substring (`HH:MM:SS in line and
  old in line`) and rewrites the whole file on every replace.
- A COM error while reading the caption text ends the recording instead of
  re-finding the control.
- `MIN_LENGTH` in `config.py` is never used.
- `Deduplicator.is_substantial_sentence`: the filler-word filter (`but`, `so`,
  `and` ...) only ever runs on text containing Chinese, never on English.
- `find_and_replace_similar` returns the first saved sentence above the threshold,
  not the most similar one.
- A corrected word is never applied: when Live Captions turns "and to designers."
  into "and two designers.", the two are >= 95% similar, so
  `is_better_version` treats them as the same and keeps the first one. Only
  continuations, extra numbers, or clearly longer versions win. (Found with the
  replay harness; test `test_corrected_word_replaces_the_draft`.)
- Sentences of one poll were iterated as a `set`, so their order depended on
  Python's string hash seed. (Fixed with the replay harness: now spoken order.)

### Performance (measured on synthetic text, 2026-12-05)

Per poll, on the Tk thread: splitting a 3,600-character caption text takes
~19 ms (the splitter runs a regex on a growing string for every character, so
the cost grows with the square of the length); the similarity scan of 30
sentences against 50 saved ones takes ~35 ms. The full work also runs when the
caption text has not changed since the previous poll.

Fixed on 2026-12-23 (step 4). In real recordings of 75 to 84 minutes the effect
was larger than estimated: polls came every 0.58 to 0.83 s instead of 0.25 s, and
the cleanup at stop took about two minutes. Now a poll takes about 1 ms and the
cleanup under 1 s.

The slow polls had hidden a dependency: "seen in 3 polls" meant 1.2 to 1.7 s of
real time. At a true 0.25 s it would mean 0.5 s, and replaying the two recordings
at that rate saved 17 to 28% more lines and 3 to 5 times as many suspected duplicates.
`STABLE_SECONDS` (1.5) set the minimum time explicitly, until step 2 replaced it.

### What a live recording showed (2026-12-05)

A live check spoke the 8 sentences of `tests/fake_captions.py` with Windows
text-to-speech into a freshly started Live Captions. The replayed transcript was
identical to the live one. Result: 11 lines saved, 8 after cleanup, WER 14.5%
after cleanup (33.3% before). The errors, and what they mean for the roadmap:

- **Live Captions moves sentence boundaries afterwards.** It first showed
  "... opens in March as planned." and later "... opens in March. As planned, we
  hired ...", and moved "next" from "... twenty twenty six next." into "Next
  marketing.". The pipeline had already saved the early split, so words appear
  twice. Step 2 must therefore commit text from Live Captions' *latest* version
  of a region, not sentence by sentence as first split.
- **Temporary punctuation:** "grew by three point." showed a period for a moment
  before "five" arrived. Waiting for following sentences (step 2) handles it.
- **Warm-up loss:** Live Captions did not caption the first ~4 seconds of speech
  after it was started ("Good morning everyone, thanks for joining"). The
  pipeline cannot recover that. In the hotkey workflow, a short beep once
  Live Captions shows its first text, or starting Live Captions at login,
  would tell you when it is listening.

### Found on 2026-12-23

- **A sentence said twice is saved once.** `find_and_replace_similar` skips a
  sentence similar to any of the last 50 saved ones, `seen` skips exact repeats,
  and cleanup pass 3 removes similar lines anywhere in the file. (Fixed with step 2.)
- **How Live Captions changes its text** (two recordings, 160 minutes, 5,500
  rewrites): 99% of the rewrites touch only the last 400 characters, 595 at most,
  up to 45 s after the words appeared. All 628 times that text left the top, it
  was whole lines, and a line always ends with a sentence. So the text can be
  followed by position, without comparing sentences.
- **Windows 11 26300.10253** (LiveCaptions.exe 26100.9818) needs no changes. Its
  "Audio source" menu can include the microphone; with system audio only, your
  own voice in a call is not captioned.
- **Quick Settings button:** opening Live Captions from it creates the window
  `LiveCaptionsDesktopWindow`; closing it destroys the window. The registry value
  `RunningState` is not reliable. Used by `RECORD_WITH_LIVE_CAPTIONS`.

### Constraint for any "second model"

UI Automation exposes only Live Captions' final text: no confidence scores, no
alternative hypotheses, no audio. A second model can therefore only correct the
finished text (LLM) or transcribe the audio again (Whisper), not re-rank Live
Captions' guesses.

## Roadmap

| # | Step | Status |
| --- | --- | --- |
| 1 | **Replay harness**: record raw caption snapshots during each recording; replay them offline through the pipeline; score against a hand-corrected reference (WER, duplicate lines). Every later step is measured with it. | Done (branch `improve/replay-harness`). Replay output verified identical to the live recorder on 5 simulated scenarios. |
| 1a | Live check against real Live Captions (text-to-speech test audio). | Done 2026-12-05: replay identical to live, WER 14.5% |
| 1b | Build an evaluation set from **real recordings** (see "Test audio"): 3 to 5 of 5 to 10 minutes, one with names and acronyms, with corrected references in `eval/` (not committed if private). | To do |
| 2 | **Follow the text by position**: line each reading up with the previous one; lines dropped from the top are final, the rest always is Live Captions' latest version. Replaces the stability counter, the similarity rules and the cleanup at stop. Time = when the draft appeared. | Done 2026-12-23 |
| 2b | Late corrections replace the draft, repeated sentences are kept. | Done 2026-12-23, follows from step 2 |
| 3 | **Error recovery**: when reading the captions fails while Live Captions is open, look the control up again, then renew the UI Automation connection, until it works. A locked transcript is saved under a second name. | Done 2026-12-23 |
| 4 | Performance: single-pass splitter, cached normalisation and comparisons, cheap upper limit before the full comparison. | Done 2026-12-23 |
| 5 | **Glossary** of names and acronyms (`function/glossary.py`, no model). Acronyms only from listed forms; names also with a wrong letter. Feeds step 6 too. | Done 2026-12-23 |
| 6 | **Optional LLM cleanup at stop** (off by default: sends text to an external API). Blocks of ~40 lines with ~10 previous corrected lines as context; fix misheard words, punctuation, fragments, duplicates; keep timestamps, never add content; JSON output per line id; keep the raw file as `_raw.txt`. Model `claude-opus-5-5` at low effort; compare `claude-haiku-5-5` on the eval set. Prompt caching for the glossary; Batch API if the result is not needed at once. Local alternative: Ollama (weaker in Greek). | To do |
| 7 | Same correction during recording on a background thread, every N sentences. | Later |
| 8 | Whisper (faster-whisper) as a second transcriber on recorded loopback audio, aligned by timestamp and reconciled by the LLM. Needs audio capture and CPU/GPU time. | Tried offline 2026-12-23: little gain for English (see below). Greek, accents and names not tested |

## Replay harness: how to use it

Each recording also writes `snapshots/<name>.snapshots.jsonl` next to the
transcript (setting `SAVE_CAPTION_SNAPSHOTS` in `config.py`). To replay one:

```powershell
.venv\Scripts\python.exe scripts\replay.py "$env:USERPROFILE\Downloads\SaveLiveCaptions-Recordings\snapshots\<name>.snapshots.jsonl"
```

Options: `--reference corrected.txt` scores word error rate against a
hand-corrected transcript; `--out result.txt` keeps the replayed transcript;
`--poll-interval 0.5` tries another poll rate; `--json metrics.json` saves the numbers for comparing runs. See
`scripts/replay.py --help`.

A reference transcript: copy the replayed transcript and correct it by hand
while listening to the recording (or a careful reading of what was said).
Timestamps are ignored when scoring; case, punctuation and number format
("twenty six" / "26") do not count as errors.

Baseline before step 2 on the simulated meeting in `tests/fake_captions.py` (5
words/s, revisions 4 s after each sentence ends): WER 34.8%. Now 0%.

Without a hand-corrected reference, the transcripts can only be compared with
what Live Captions finally showed. Against that text, the two recordings of
2026-12-16 and 2026-12-18 had 97 to 234 missing and 637 to 965 extra or outdated
words before step 2, and none now. What Live Captions itself misheard remains, which
is what steps 5 to 8 and the evaluation set (1b) are for.

## Test audio

Use recordings of real people, not text-to-speech. Synthetic speech is clean and
scripted; the 0% word error rate it gave says nothing about real meetings. The
text-to-speech checks in this document only show that the pieces work together.

| Source | Good for | Access |
| --- | --- | --- |
| Own recordings (`snapshots/`) | Everything after Live Captions: following corrections, errors, speed. No audio needed. | Already there; private, never commit |
| [AMI Meeting Corpus](https://groups.inf.ed.ac.uk/ami/download) | Live checks and word error rate on real English meetings: several speakers, hesitations, overlaps. Human transcripts. | CC BY 4.0. One meeting, headset mix: about 30 MB; transcripts of all meetings: 22 MB |
| [Mozilla Common Voice](https://mozilladatacollective.com/) | Many voices and accents, other languages. Mostly single sentences read aloud, so not like a meeting. | Account and acceptance of the licence of each dataset; large packages (British English: 7 GB). Do not re-share |

### Baseline on a real meeting

`scripts/ami_check.py` plays part of an AMI meeting to Live Captions, records it
with the app and scores it. It needs the audio and transcripts in `eval/ami` (see
the top of the script).

```powershell
.venv\Scripts\python.exe scripts\ami_check.py ES2002a --start 720 --minutes 5
```

2026-12-23, meeting ES2002a, minutes 12 to 17 (four speakers, 892 words): **WER
20.7%** (38 wrong, 136 missing, 11 extra). The version before the accuracy rework
gets 23.5% on the same captions, with 28 extra words. The transcript is exactly what Live
Captions showed, so this is Live Captions' own error on fast, overlapping speech. Two
speakers who say little lose about half of their words; the two main ones 17 to 20%.
Most errors are missing words. It is one stretch of one meeting, so treat it as an
indication.

### Whisper on the same five minutes

faster-whisper 1.2.1 on the audio file, `int8`, 4 threads, i7-1185G7 without a
usable graphics card (2026-12-23). "Fairer" orders the words by the time each was
spoken and leaves out the 20 words that speakers broke off; `ami_check.py` lists whole
turns one after another, which counts some overlapping speech as errors.

| | WER (`ami_check.py`) | WER (fairer) | Time for 320 s of audio | Memory |
| --- | --- | --- | --- | --- |
| Live Captions | 20.7% | 18.6% | live | - |
| Whisper `small.en` | 20.5% | 17.9% | 120 s | 0.7 GB |
| Whisper `large-v3-turbo` | 19.5% | 16.2% | 288 s | 2.0 GB |

The difference is within what chance can produce on so little speech (large model:
0.9% fewer to 4.8% more words recognised than Live Captions, 95% range). 112 of the
892 words are missed by all three, mostly short replies and overlapping speech. So
Whisper alone is not worth its cost for English meetings like this one on this PC. Not tested:
Greek, strong accents, names and acronyms.

## Log

- 2026-12-05: review, this plan, replay harness (step 1). Snapshots are on by
  default from now on, so new recordings can go into the evaluation set (1b).
  Live check the same day: replay identical to the live transcript; findings
  under "What a live recording showed".
- 2026-12-23: performance (step 4), done before step 2. With the same polls and
  without `STABLE_SECONDS`, the replayed transcripts of 2026-12-16 and 2026-12-18 are
  identical to the ones recorded live. At 0.27 s polls with `STABLE_SECONDS` = 1.5
  they have 653 and 737 lines (before: 651 and 742).
- 2026-12-23: steps 2 and 2b. `STABLE_THRESHOLD`, `STABLE_SECONDS`, `SIMILARITY`,
  `MAX_SAVED_SENTENCES`, `MIN_LENGTH` and `Deduplicator.cleanup_file` are gone.
  Checked against a transcript stitched from settled text only (identical), and in
  a live text-to-speech test with a repeated sentence (WER 0%).
- 2026-12-23: `RECORD_WITH_LIVE_CAPTIONS`, and closing Live Captions ends the
  recording. Checked with the real Quick Settings button.
- 2026-12-23: error recovery (step 3). Both real recordings were run through
  `hook()` with about 150 random read failures of up to 15 s each, and with an
  outage of 90 s: transcripts identical to the undisturbed ones. After an outage
  of 10 minutes, the part that Live Captions had already dropped is missing (about
  1,000 words). The recording of 2026-11-09 had stopped at its first failed read,
  while the dashboard stayed open for five more minutes.
- 2026-12-23: glossary (step 5). In the two real recordings, acronyms are often one
  letter off, and so are other real acronyms, so those are never guessed. Check of
  the name matching: each of the 158 names and acronyms in the recordings as the only
  entry changed nothing but spellings of that same name.
