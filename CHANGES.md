# Changes in this fork

This personal fork differs from
[LiveCaptionsHelper/SaveLiveCaptions](https://github.com/LiveCaptionsHelper/SaveLiveCaptions)
as described below. It is based on upstream commit `309ebae`
("[Fix] Fix exit bug with only incomplete sentence"). Fixes marked
*(upstream PR)* have also been offered to the original project.

## Hotkey workflow

- `HotkeyLauncher.pyw`: resident background service started at login. It
  registers **Win+Alt+C**, which starts a recording.
- `AutoStartLiveCaptions.py`: recording worker. It opens Windows Live Captions
  by running `LiveCaptions.exe` directly (no longer by sending the toggling
  `Ctrl+Win+L` shortcut), then starts recording right away.
- **Win+Alt+X** stops, saves, closes Live Captions and exits.
- Both hotkeys can be changed in `src/function/config.py`. A system sound
  confirms each key press. A message box appears if a hotkey is already taken.

- Optional: `RECORD_WITH_LIVE_CAPTIONS` starts a recording whenever Live Captions
  is opened, for example with its Quick Settings button. Off by default.
- Closing Live Captions during a recording saves it and ends the recorder. Before,
  the ● / ◼ window stayed open although nothing was recorded any more.

## Installation

- `install.cmd` / `scripts/install.ps1`: creates `.venv`, installs
  dependencies, creates or repairs the Startup shortcut, and starts the
  service. Also supports `-Status`, `-Restart` and `-Uninstall`.
- Replaces the manual Startup shortcut and `StartSaveLiveCaptions.vbs`.

## Fixes

- **Stop hotkey never fired**: Tk's event loop consumed the `WM_HOTKEY`
  messages. Hotkeys now run on a dedicated listener thread (`function/hotkeys.py`).
- **Recording gave up after ~20 s of silence**: the recorder now waits for the
  first caption until you stop.
- **Decimals were split into two sentences** (`3.` / `14 today.`) in
  `split_into_sentences`. *(upstream PR:
  [#21](https://github.com/LiveCaptionsHelper/SaveLiveCaptions/pull/21))*
- **Spoken numbers were mangled during duplicate detection**: `word_to_number`
  matched number words inside other words and combined them wrongly
  ("twenty twenty six" became `406`, "nineteen eighty" became `9teen 8y`, and
  every letter "a" became `1`). It was rewritten to follow English number
  grammar, including years spoken in pairs, with unit tests. *(upstream PR:
  [#22](https://github.com/LiveCaptionsHelper/SaveLiveCaptions/pull/22))*
- **Duplicate check was case-sensitive**: "The meeting was held ..." was not
  recognised inside "Today the meeting was held ...", so both were kept.
  Sentences are now compared case-insensitively, with numbers normalized.
- **Corrected sentences were discarded**: when Live Captions first showed
  "... percent last." and then "... percent last quarter.", the longer version
  was rejected because it added only one word. A sentence that continues a
  saved one now replaces it, during recording and when you stop.
- **Pressing stop twice** (button and hotkey) could crash while closing the window.
- **Printing a caption could end a recording** when the console code page cannot
  show it (for example, Chinese on a Greek console).
- **Buttons clipped on high-DPI displays**: the dashboard now sizes itself to
  fit its buttons.
- Background processes wrote nothing visible. Logs now go to `logs/`, and
  uiautomation's `@AutomationLog.txt` goes there too.
- Recordings from the `.exe` build would have been saved inside PyInstaller's
  temporary folder.
- Recordings are saved to `Downloads\SaveLiveCaptions-Recordings` of the
  current user, which OneDrive does not sync. The real folder is used even when
  it has been moved or redirected. `SAVE_DIR` accepts `~` and `%VARIABLES%`.

## Measuring transcript quality

- Each recording also saves the raw caption text of every poll to
  `snapshots\<name>.snapshots.jsonl` in the save folder
  (`SAVE_CAPTION_SNAPSHOTS`).
- `scripts/replay.py` replays such a file through the capture pipeline offline
  and reports lines saved, duplicates, and word error rate against a
  hand-corrected transcript.
- The capture decisions moved from `texthook.py` into `CaptionTracker`
  (`function/tracker.py`), with no I/O, so that recording and replay share them.
  The output is unchanged, except that sentences completed in the same poll
  are now saved in spoken order (before, the order could vary between runs).
- Findings and the roadmap for improving accuracy are in
  [docs/IMPROVEMENT_PLAN.md](docs/IMPROVEMENT_PLAN.md).

## Accuracy

- The transcript follows the Live Captions text by position instead of guessing
  which sentences are versions of each other. Corrections are taken over however
  late they arrive, moved sentence ends no longer duplicate words, and a sentence
  said twice is saved twice.
- Short answers such as "OK." and "No." are saved.
- The time of a line is when the sentence first appeared, not when it was saved.
- This replaces the stability counter, the similarity rules and the cleanup when
  you stop, with their settings (`STABLE_THRESHOLD`, `SIMILARITY`,
  `MAX_SAVED_SENTENCES`, `MIN_LENGTH`). The fixes to them listed above are
  therefore history.

## Error recovery

- A failed read of the caption text no longer ends the recording. The recorder
  reconnects and continues; interruptions of a minute or two lose nothing.
- If the transcript file is locked by another program when you stop, it is saved
  as `<name>_complete.txt`.

## Glossary

- Names and acronyms are corrected from `glossary.txt` in the recordings folder.
  `scripts/glossary.py` suggests entries and corrects earlier transcripts.

## Performance

- Captions are now really read every 0.25 s. Before, comparing sentences slowed
  this down to 0.6 to 0.8 s in long recordings.
- Stopping is immediate. It took about two minutes after a long recording.
- While recording, the file is updated every 2 seconds (`SAVE_INTERVAL`), and only
  its changed end is written. `aiofiles` is no longer needed.

## Code structure

- New `function/livecaptions.py`, `hotkeys.py`, `winapi.py` and `applog.py`
  replace code that was copied in three places.
- `main.py`: a `Dashboard` class instead of module globals. Plain
  `python src/main.py` behaves like upstream. `--auto` starts recording
  immediately.
- `save.py`: removed an unused file handle that was never closed, plus
  duplicated similarity helpers.
- Unit tests in `tests/` for hotkey parsing and sentence splitting.
- `README.md` and `docs/ARCHITECTURE.md` rewritten and extended.
