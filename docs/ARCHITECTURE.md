# Architecture

This page describes this personal fork. The caption capture pipeline
(`texthook`, `dedup`, `transformation`, `save`) comes from the original
[LiveCaptionsHelper/SaveLiveCaptions](https://github.com/LiveCaptionsHelper/SaveLiveCaptions).
The hotkey service, the installer, and the `livecaptions`, `hotkeys`, `winapi`
and `applog` modules were added in this fork.

## Processes

The hotkey workflow uses two processes, so that every recording starts from a
clean state and a crash in one recording never takes down the hotkey service.

```mermaid
flowchart LR
    login([Windows login]) -->|Startup shortcut| L
    subgraph L[HotkeyLauncher.pyw - resident]
        LH[HotkeyListener thread<br/>START_HOTKEY]
    end
    LH -->|spawns pythonw| W
    LT[CaptionsTrigger thread<br/>optional] -->|spawns pythonw --attach| W
    LT -.looks for the window.-> LC
    subgraph W[AutoStartLiveCaptions.py - one per recording]
        direction TB
        S[livecaptions.start] --> D[main.Dashboard<br/>Tk + asyncio]
        D --> H[texthook.hook]
        WH[HotkeyListener thread<br/>STOP_HOTKEY] -.stop flag.-> D
    end
    H <-->|UI Automation| LC[Windows Live Captions]
    H -->|append lines, rewrite the corrected end| F[(Downloads/SaveLiveCaptions-Recordings/*.txt)]
```

| Process | Lifetime | Log |
| --- | --- | --- |
| `HotkeyLauncher.pyw` | From login until logout. A named mutex keeps it to one instance. | `logs/launcher.log` |
| `AutoStartLiveCaptions.py` | One recording. Exits after stop. The launcher starts at most one at a time. | `logs/recorder.log` |

Both run under `pythonw.exe`, which has no console. `function.applog`
redirects `print()` output and tracebacks into the log files, so background
problems stay visible.

## Modules (`src/`)

| Module | Responsibility |
| --- | --- |
| `main.py` | `Dashboard`: the floating ● / ◼ window. It glues Tk and asyncio on one thread: every 10 ms Tk runs one asyncio iteration. |
| `function/config.py` | All user settings: paths, hotkeys, capture thresholds. |
| `function/livecaptions.py` | Find, start, and close the Live Captions window. Locates the `CaptionsScrollViewer` control whose `Name` is the caption text. |
| `function/texthook.py` | Capture loop: poll the caption text, pass each reading to the tracker, update the transcript file, record snapshots. |
| `function/tracker.py` | `CaptionTracker`: the transcript, without I/O. Follows the caption text by position and splits it into sentences. |
| `function/snapshots.py` | Writes and reads the raw caption text of every poll (`snapshots/*.snapshots.jsonl`), stored as small edits of the previous reading. |
| `function/dedup.py` | Sentence normalization and similarity, for scoring transcripts in `scripts/replay.py`. |
| `function/transformation.py` | Spoken numbers to digits ("twenty twenty six" becomes 2026) for similarity comparison. |
| `function/glossary.py` | Corrects names and acronyms from the user's list, on the way from the tracker to the file. The tracker and the snapshots keep the original text. |
| `function/save.py` | Transcript and snapshot file naming, line formatting, `TranscriptFile` (rewrites only the changed end of the file). |
| `function/hotkeys.py` | `HotkeyListener`: `RegisterHotKey` plus a dedicated message-loop thread. Parses `"win+alt+c"`. |
| `function/trigger.py` | `CaptionsTrigger`: starts a recording when the user opens Live Captions (`RECORD_WITH_LIVE_CAPTIONS`). |
| `function/winapi.py` | ctypes declarations for the Win32 calls used (hotkeys, message box, mutex). |
| `function/applog.py` | Rotating log files and stdout/stderr capture under pythonw. |

## Why the hotkey listener has its own thread

`RegisterHotKey(NULL, ...)` posts `WM_HOTKEY` to the message queue of the
thread that registered it. The first version registered the stop hotkey on the
Tk thread and polled with `PeekMessage` every 50 ms. Tk's own event loop drains
the same queue and discards thread messages it does not know, so the stop
hotkey never fired. `HotkeyListener` owns a thread whose only job is a
`GetMessage` loop. Its callback sets a `threading.Event`, and the Tk loop picks
that up on its next 10 ms tick.

## Starting and ending with Live Captions

With `RECORD_WITH_LIVE_CAPTIONS`, the launcher looks for the Live Captions window
twice a second and starts a recorder for each new window. It skips a window that
was open before the launcher started, and the one a recorder opens itself after
the start hotkey. The recorder gets `--attach`, so it never opens Live Captions
again if you have closed it in the meantime.

A recorder always ends when Live Captions is closed: reading the caption text
fails, the window is gone, and `hook()` saves what was shown last. If Live
Captions is reopened while that recorder is still saving, the launcher starts the
next recording as soon as it has finished.

## Capture pipeline

1. Wait until Live Captions creates `CaptionsScrollViewer`, which happens on the
   first caption. Waiting has no time limit: it ends when you press stop or
   close Live Captions.
2. Every 250 ms, read the full caption text (`texthook.hook`).
3. Line it up with the previous reading (`tracker.align`). Live Captions appends
   words, keeps rewriting the last few hundred characters, and drops whole lines
   from the top. Dropped lines are final and move to the history. The rest is
   replaced by the new reading, so every correction is followed.
4. Split into sentences, line by line. The splitter protects URLs, e-mail
   addresses, domains and decimals such as `3.14`. The time of a sentence is when
   its first draft appeared.
5. Every `SAVE_INTERVAL` seconds, and when you stop, update the transcript file.
   The sentence still being spoken is only written when you stop.

If reading the text fails while the Live Captions window is still there, the
control is looked up again every half second, from the second failure on through a
new UI Automation connection (`livecaptions.find_captions`). Live Captions keeps
its last minutes of text, so short interruptions lose nothing.

Sentences are never compared with each other, so something said twice is in the
transcript twice. If a reading has nothing in common with the previous one (Live
Captions was restarted), the old text is kept and the new text follows it.

## Replay harness

`scripts/replay.py` reads a snapshot file and feeds every recorded reading to
a fresh `CaptionTracker`, the same class the recorder uses. The replayed transcript is identical to the one recorded live, so a
change to the pipeline can be measured on real recordings: lines,
corrections followed, suspected duplicates, and the word error rate against
a hand-corrected reference. `tests/fake_captions.py` simulates Live Captions
(words appearing, late revisions, text scrolling away) for unit tests.

```mermaid
flowchart LR
    LC[Live Captions text] -->|every poll| T[texthook.hook]
    T --> CT[CaptionTracker] --> F[(transcript .txt)]
    T --> S[(snapshots/*.jsonl)]
    S --> R[scripts/replay.py] --> CT2[CaptionTracker] --> M[metrics, replayed transcript]
```

## Installation layout

`scripts/install.ps1` (through `install.cmd`) manages the per-user install:
`.venv`, the Startup-folder shortcut
`SaveLiveCaptions Hotkey Launcher.lnk` → `.venv\Scripts\pythonw.exe HotkeyLauncher.pyw`,
and starting or stopping the launcher. Nothing needs administrator rights.
