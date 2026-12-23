'''
User-editable settings for SaveLiveCaptions.

Everything you are likely to want to change lives in this file:
caption-quality thresholds, where transcripts are saved, and the
global hotkeys used by the background launcher.
'''
import os
import sys
from pathlib import Path

from function.winapi import FOLDERID_DOCUMENTS, FOLDERID_DOWNLOADS, known_folder

# ============================================================
# Paths
# ============================================================

# True when running as a PyInstaller-built .exe
FROZEN = getattr(sys, 'frozen', False)

# Folder that contains src/, HotkeyLauncher.pyw, ... (or the .exe when frozen)
PROJECT_ROOT = Path(sys.executable).parent if FROZEN else Path(__file__).resolve().parents[2]

# The current user's folders, wherever they really are (OneDrive, other drive, ...)
DOCUMENTS_DIR = known_folder(FOLDERID_DOCUMENTS, "Documents")
DOWNLOADS_DIR = known_folder(FOLDERID_DOWNLOADS, "Downloads")

# Default transcript folder. Downloads is used because, unlike Documents,
# it is not synced by OneDrive folder backup.
DEFAULT_SAVE_DIR = os.path.join(DOWNLOADS_DIR, "SaveLiveCaptions-Recordings")

# Where caption files are written. Examples:
#   DEFAULT_SAVE_DIR                      Downloads\SaveLiveCaptions-Recordings (default)
#   os.path.join(DOCUMENTS_DIR, "Captions")   Documents (may be synced by OneDrive)
#   "~/Recordings"                        ~ = the current user's profile folder
#   "%USERPROFILE%\\Desktop\\Captions"     environment variables are expanded
#   ""                                    ask with a folder picker each time (upstream behaviour)
SAVE_DIR = DEFAULT_SAVE_DIR

# Launcher / recorder / uiautomation logs
LOG_DIR = PROJECT_ROOT / "logs"

# ============================================================
# Hotkeys (used by HotkeyLauncher.pyw and the dashboard)
# ============================================================
# Format: modifiers and one key joined with "+", case-insensitive.
# Modifiers: win, alt, ctrl, shift.  Keys: A-Z, 0-9, F1-F24.
# After changing these, restart the launcher: install.cmd -Restart

# Start Windows Live Captions and begin recording
START_HOTKEY = "win+alt+c"

# Stop recording, save the file and exit
STOP_HOTKEY = "win+alt+x"

# Play a short system sound when a hotkey is received,
# so you can tell the key press reached the launcher.
HOTKEY_FEEDBACK_SOUND = True

# Start recording whenever Windows Live Captions is opened, for example with its
# Quick Settings button, not only with START_HOTKEY. Closing Live Captions always
# saves and ends the recording, whatever this is set to.
# Every use of Live Captions is then recorded, however it was opened.
# After changing this, restart the launcher: install.cmd -Restart
RECORD_WITH_LIVE_CAPTIONS = False

# Close the Windows Live Captions window when recording stops
CLOSE_LIVE_CAPTIONS_ON_STOP = True

# ============================================================
# Caption capture quality (texthook)
# ============================================================

# How often the transcript file is updated during a recording, in seconds.
# A crash loses at most this much; Live Captions' corrections are written too.
SAVE_INTERVAL = 2.0

# Names and acronyms to correct in the transcript, one per line, each optionally
# followed by what Live Captions writes instead, e.g. "SEPA: Cepa, SIPA".
# Read at the start of each recording; no such file or "" = no corrections.
# scripts/glossary.py suggests entries from your recordings.
GLOSSARY_FILE = os.path.join(DEFAULT_SAVE_DIR, "glossary.txt")

# Also save what Live Captions showed at every poll, to
# <save folder>\snapshots\<transcript name>.snapshots.jsonl (roughly 1 MB per hour).
# scripts/replay.py replays such a file through the capture pipeline, to measure
# changes to it. The file holds the text without
# the corrections of the glossary.
SAVE_CAPTION_SNAPSHOTS = True
