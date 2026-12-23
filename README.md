# Save Live Captions (personal fork)

> [!NOTE]
> **This is a personal project and a fork.** It is a fork of
> [LiveCaptionsHelper/SaveLiveCaptions](https://github.com/LiveCaptionsHelper/SaveLiveCaptions)
> by M.T.Arden, adapted for my own daily use on Windows 11. It is **not
> affiliated with or endorsed by** the original authors. It is shared as is,
> without support or release guarantees, and may change at any time.
> For the original application, its releases and its issue tracker, go to the
> [original repository](https://github.com/LiveCaptionsHelper/SaveLiveCaptions).

Save the text of **Windows Live Captions** to timestamped text files, so a
meeting, lecture or video you listened to can be read back later.

What this fork adds on top of the original (details in [CHANGES.md](CHANGES.md)):

- a background **hotkey workflow**: one key combination opens Live Captions and
  starts recording, another stops and saves
- a one-step **installer** with autostart at login, plus status, restart and uninstall
- log files, configurable hotkeys and save folder, and several bug fixes
- restructured code with unit tests and [architecture documentation](docs/ARCHITECTURE.md)

```text
[10:02:13] Good morning everyone, let's start with the results from last week.
[10:02:19] Revenue grew by 3.5 percent compared to the previous quarter.
```

## Requirements

- Windows 11 22H2 or later (that is where Live Captions exists; try `Ctrl+Win+L`).
  Open Live Captions once by hand first to finish its setup and language download.
- Python 3.10 or newer from [python.org](https://www.python.org/downloads/)
  (tick *Add python.exe to PATH* during setup).

Developed and tested on Windows 11 (build 26200) with Python 3.12.

## Quick start (hotkey workflow)

```powershell
git clone https://github.com/thodoris/SaveLiveCaptions.git
cd SaveLiveCaptions
.\install.cmd
```

`install.cmd` creates a virtual environment in `.venv`, installs the
dependencies, adds a shortcut to your **Startup folder** so the hotkey service
starts every time you log in, and starts it right away.

| Hotkey | Action |
| --- | --- |
| **Win + Alt + C** | Open Windows Live Captions and start recording |
| **Win + Alt + X** | Stop, save the file, close Live Captions |

You hear a short system sound when a hotkey is received. While recording, the
small dashboard (● / ◼) sits in the top-left corner; its ◼ button stops too.
Transcripts go to `Downloads\SaveLiveCaptions-Recordings\YYYY-MM-DD_HH-MM-SS_captions.txt`
in your user folder. Downloads is used because OneDrive does not sync it, unlike Documents.

Live Captions transcribes whatever your PC plays. To include what *you* say,
enable **Include microphone audio** in the Live Captions settings (gear icon).

### Recording with the Live Captions button

Windows 11 has a **Live captions** button in Quick Settings (`Win+A`). To record
with it, set `RECORD_WITH_LIVE_CAPTIONS = True` in `src\function\config.py` and
run `install.cmd -Restart`. Then:

- opening Live Captions, with the button or any other way, starts a recording;
- closing it saves the transcript and ends the recording.

**Every use of Live Captions is then recorded**, which is why this is off by
default. The hotkeys keep working. Closing Live Captions also saves and ends a
recording that was started with the hotkey, whatever this is set to.

### Correcting names and acronyms

List the names and acronyms that Live Captions gets wrong in `glossary.txt` in the
recordings folder, one per line:

```text
SEPA: Cepa, SIPA
Walter
```

- After the colon come the misheard forms. They are replaced wherever they occur.
- A name of 6 letters or more also gets single wrong letters corrected without
  listing them (`Walder` becomes `Walter`), except at the start of a sentence.
- Acronyms are never guessed, because a similar one can be real. List the misheard forms.
- An entry is never changed itself. If two similar names both occur, add both.

```powershell
.venv\Scripts\python.exe scripts\glossary.py
```

This creates the file if there is none, shows what it corrects in your recordings, and
lists similar words that you may want to add. `--correct TRANSCRIPT.txt` corrects an
earlier transcript into a second file. The snapshots keep the original text.

### Managing the service

```powershell
.\install.cmd -Status      # running? which folder? autostart OK? last log lines
.\install.cmd -Restart     # after editing src\function\config.py
.\install.cmd              # after moving the folder or `git pull` - repairs everything
.\install.cmd -Uninstall   # stop it and remove autostart (keeps your recordings)
```

The service runs from the folder you installed it from. **If you move the
folder, run `install.cmd` again from the new location**; otherwise the Startup
shortcut points to a folder that no longer exists.

## Configuration

Everything is in [`src/function/config.py`](src/function/config.py):

| Setting | Default | Meaning |
| --- | --- | --- |
| `SAVE_DIR` | `Downloads\SaveLiveCaptions-Recordings` | Where transcripts go. `~` and `%VARIABLES%` are expanded, so paths can be relative to the current user. `""` = ask with a folder picker |
| `START_HOTKEY` / `STOP_HOTKEY` | `win+alt+c` / `win+alt+x` | Modifiers `win alt ctrl shift` + a key `A-Z 0-9 F1-F24` |
| `HOTKEY_FEEDBACK_SOUND` | `True` | Beep when a hotkey is received |
| `RECORD_WITH_LIVE_CAPTIONS` | `False` | Also start recording whenever Live Captions is opened, e.g. with its Quick Settings button |
| `CLOSE_LIVE_CAPTIONS_ON_STOP` | `True` | Close the Live Captions window after saving |
| `SAVE_INTERVAL` | `2.0` | How often the transcript file is updated while recording, in seconds |
| `GLOSSARY_FILE` | `glossary.txt` in the default save folder | Names and acronyms to correct, see above. `""` = off |
| `SAVE_CAPTION_SNAPSHOTS` | `True` | Also save the raw caption text of every poll to `snapshots\` in the save folder, for `scripts\replay.py` (roughly 1 MB per hour) |

Run `install.cmd -Restart` after changing hotkeys or `RECORD_WITH_LIVE_CAPTIONS`. Other settings apply to the
next recording.

## Other ways to run it

- **Dashboard only** (the original upstream behaviour): open Live Captions,
  then `.venv\Scripts\python.exe src\main.py`. Press ● to record, ◼ to stop and
  exit. Add `--auto` to start recording immediately.
- **Recorder without hotkeys**: `.venv\Scripts\python.exe AutoStartLiveCaptions.py`
  opens Live Captions and starts recording.
- **Prebuilt .exe**: this fork publishes no releases. The original project's
  [Releases](https://github.com/LiveCaptionsHelper/SaveLiveCaptions/releases)
  page has builds of the original app, without this fork's hotkey workflow.

## Troubleshooting

| Symptom | What to do |
| --- | --- |
| Pressing Win+Alt+C does nothing, no sound | `install.cmd -Status`. If it is not running, run `install.cmd`. Use the **left** Alt key: on keyboard layouts with AltGr, right Alt counts as Ctrl+Alt. |
| A message says the hotkey could not be registered | Another program uses that combination. Change `START_HOTKEY` in `config.py`, then `install.cmd -Restart`. |
| Win+Alt+C beeps differently and nothing happens | A recording is already running. Stop it first with Win+Alt+X. |
| Recording starts but the file stays empty | Live Captions only shows text once it hears speech. Check the Live Captions window shows captions. For your own voice, enable *Include microphone audio*. |
| Worked before, broke after a Windows update | Open Live Captions and run `.venv\Scripts\python.exe scripts\diagnose_live_captions.py`. It shows whether the `CaptionsScrollViewer` control still exists. |
| Anything else | Check `logs\launcher.log` (hotkey service) and `logs\recorder.log` (each recording). |

## How it works

Live Captions exposes its text through Windows UI Automation. The recorder
polls that text four times a second, follows every correction Live Captions
makes to its last sentences, and writes the result to the file, one sentence per
line. See
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the components and data flow.

## Repository layout

| Path | Purpose |
| --- | --- |
| `install.cmd`, `scripts/install.ps1` | Install, repair, status, restart, uninstall (this fork) |
| `HotkeyLauncher.pyw` | Background hotkey service, started at login (this fork) |
| `AutoStartLiveCaptions.py` | Recording worker started by the hotkey (this fork) |
| `src/main.py` | The floating ● / ◼ dashboard (original, restructured) |
| `src/function/config.py` | All settings |
| `src/function/texthook.py`, `tracker.py`, `dedup.py`, `transformation.py`, `save.py` | Caption capture and saving (from the original; `tracker.py` was rewritten in this fork) |
| `src/function/glossary.py`, `scripts/glossary.py` | Correction of names and acronyms, and suggestions for the list (this fork) |
| `src/function/snapshots.py`, `scripts/replay.py` | Raw caption snapshots and the offline replay harness (this fork) |
| `src/function/livecaptions.py`, `hotkeys.py`, `winapi.py`, `applog.py` | Live Captions control, hotkeys, Win32 calls, logging (this fork) |
| `scripts/ami_check.py` | Measures accuracy on a real meeting from the AMI corpus (this fork) |
| `scripts/diagnose_live_captions.py` | Dumps the Live Captions UI tree for troubleshooting |
| `tests/` | Unit tests (this fork) |
| `docs/ARCHITECTURE.md` | Processes, modules and capture pipeline |
| `docs/IMPROVEMENT_PLAN.md` | Findings and roadmap for transcript accuracy and performance |
| `SaveLiveCaptionsWithLC.py`, `installer.iss`, `.github/workflows/` | The original project's `.exe` and installer packaging. Kept for reference, not maintained here |

Not in Git (see `.gitignore`): `.venv/` (created by the installer), `logs/` and `eval/`
(audio and transcripts for measuring accuracy).

## Development

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests   # unit tests
```

To measure a change to the capture pipeline, replay a real recording's
snapshots through it, before and after the change:

```powershell
.venv\Scripts\python.exe scripts\replay.py "<save folder>\snapshots\<name>.snapshots.jsonl" --reference corrected.txt
```

It reports the lines saved, corrections followed, suspected duplicates,
and, with a hand-corrected `--reference` transcript, the word error rate.
`--help` lists the options. The plan this serves is in
[docs/IMPROVEMENT_PLAN.md](docs/IMPROVEMENT_PLAN.md).

Git remotes: `origin` is this fork, `upstream` is the original project.
To pull improvements from the original project:

```powershell
git fetch upstream
git merge upstream/main
```

### Contributing back

Fixes that also apply to the original project are offered upstream as
separate, minimal pull requests:

- [LiveCaptionsHelper/SaveLiveCaptions#21](https://github.com/LiveCaptionsHelper/SaveLiveCaptions/pull/21):
  decimals such as `3.14` were split into two sentences.
- [LiveCaptionsHelper/SaveLiveCaptions#22](https://github.com/LiveCaptionsHelper/SaveLiveCaptions/pull/22):
  `word_to_number` mangled numbers and words ("twenty twenty six" became `406`).

## Credits and license

- Original project: [LiveCaptionsHelper/SaveLiveCaptions](https://github.com/LiveCaptionsHelper/SaveLiveCaptions),
  Copyright (c) 2025 M.T.Arden. It provides the caption capture, de-duplication
  and dashboard this fork builds on.
- Fork modifications: Copyright (c) 2026 thodoris.

Both are released under the MIT License, see [LICENSE](LICENSE).
