'''
Turns successive readings of the Live Captions text into a transcript.

CaptionTracker has no I/O and no UI Automation: texthook.hook() feeds it live
readings, scripts/replay.py feeds it recorded ones.

Live Captions shows one continuous text. It appends new words, keeps rewriting
the last few hundred characters (corrected words, moved sentence ends), and
drops the oldest lines from the top. The tracker mirrors that text by position:
for each reading it works out what was dropped, what stayed, and what was
rewritten. Dropped text is final and goes into the history; everything else is
always Live Captions' latest version. So a late correction replaces the draft,
and a sentence that was said twice is in the transcript twice, without ever
having to guess whether two similar sentences are the same one.
'''
import re
from difflib import SequenceMatcher
from functools import lru_cache
from os.path import commonprefix
from typing import Any, Dict

Caption = tuple[float, str]  # (time first shown, sentence)

# Length of the start of the new text that is looked up in the previous one
_PROBE = 16
# More text than this is never rewritten at once: such a reading is a new text,
# e.g. after Live Captions was restarted. (Seen in 160 minutes of recordings:
# 595 characters at most.)
_MAX_REWRITE = 1000
# A text younger than this many seconds may be rewritten from its first word
_YOUNG = 10.0


# ------------------------------------------------------------
# Sentences
# ------------------------------------------------------------

# Sentence ends. Numbers like "3.14" or "2023.09.01" and abbreviations like
# "U.S." must not be split in the middle. Live Captions usually separates long
# Chinese sentences with "，", so commas also end a sentence that contains
# Chinese characters.
_CHINESE_END = re.compile(r'[，。！；？.;!?]+(?![0-9])')
_GENERAL_END = re.compile(r'[。！？.;!?]*[。！？]|[.;!?]+(?![0-9A-Za-z])')
# Group 1: punctuation from either pattern; otherwise a Chinese character
_SPLIT_CANDIDATE = re.compile(r'([，。！；？.;!?])|[一-鿿]')


@lru_cache(maxsize=1024)
def split_into_sentences(text: str) -> tuple[str, ...]:
    # handle space
    text = re.sub(r'\s+', ' ', text).strip()

    # keep e-mail addresses, URLs and domains in one piece
    placeholders: Dict[str, Any] = {}
    def protect(pattern, repl_prefix):
        nonlocal text
        def replacer(m):
            key = f"__{repl_prefix}{len(placeholders)}__"
            placeholders[key] = m.group(0)
            return key
        text = re.sub(pattern, replacer, text)

    protect(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}', 'EMAIL')
    protect(r'https?://[^\s]+', 'URL')
    protect(r'\b[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b', 'DOMAIN')  # economist.com

    sentences: list[str] = []

    def add(sentence: str) -> None:
        # newest first: an e-mail placeholder can be inside a later one
        for k, v in reversed(placeholders.items()):
            sentence = sentence.replace(k, v)
        if any(ch.isalnum() for ch in sentence):  # not just "..."
            sentences.append(sentence.strip())

    start = 0            # where the current sentence begins
    is_chinese = False   # does the current sentence contain a Chinese character?

    # A sentence can only end at a punctuation mark, or at its first Chinese
    # character (from there on, commas count too), so only look there.
    for mark in _SPLIT_CANDIDATE.finditer(text):
        if not mark.group(1):  # a Chinese character
            if is_chinese:
                continue
            is_chinese = True

        # Include the next character so the pattern can see it: otherwise "3." is
        # split off before the "14" of "3.14" arrives. Ignore matches that are
        # only in the lookahead character itself.
        end = mark.end()
        pattern = _CHINESE_END if is_chinese else _GENERAL_END
        m = pattern.search(text[start:end + 1])
        if m is None or m.end() > end - start:
            continue
        add(text[start:end])
        start = end
        is_chinese = False

    add(text[start:])  # not finished yet
    return tuple(sentences)


def is_incomplete_sentence(s: str) -> bool:
    '''True while the sentence has no final punctuation, so it is still being spoken.'''
    return not s.strip().endswith(tuple('.;!?。！？；，'))


# ------------------------------------------------------------
# Tracking
# ------------------------------------------------------------

def align(previous: str, new: str) -> tuple[int, int]:
    '''
    Return (d, k): new starts with previous[d:d + k]. The first d characters of
    previous were dropped from the top; what followed the k kept ones was rewritten.
    '''
    best = (0, len(commonprefix([previous, new])))
    probe = new[:_PROBE]
    drop = previous.find(probe, 1) if len(probe) == _PROBE else -1
    while drop > 0:
        # the same words can occur more than once: take the longest match
        keep = len(commonprefix([previous[drop:], new]))
        if keep > best[1]:
            best = (drop, keep)
        drop = previous.find(probe, drop + 1)
    return best


class CaptionTracker:
    '''Transcript of one recording.'''

    def __init__(self) -> None:
        self.history: list[Caption] = []  # final: no longer shown by Live Captions
        self.text = ""                    # what Live Captions shows now
        self._shown: list[float] = []     # when each character position of text was first filled
        self.rewrites = 0                 # readings that changed text already shown
        self.restarts = 0                 # readings that had nothing to do with the one before

    def poll(self, text: str, now: float) -> bool:
        '''Process one reading of the caption text. Returns whether anything changed.'''
        text = text.strip()
        # An empty reading says nothing: what was shown before stays valid
        if not text or text == self.text:
            return False

        drop, keep = align(self.text, text)
        if self.text and not self._continues(text, drop, keep, now):
            self.restarts += 1
            drop, keep = len(self.text), 0

        if drop:
            self.history += self._sentences(self.text[:drop], self._shown[:drop])
        elif keep < len(self.text):
            self.rewrites += 1

        # A rewritten sentence keeps the time at which its draft appeared
        shown = self._shown[drop:drop + len(text)]
        self._shown = shown + [now] * (len(text) - len(shown))
        self.text = text
        return True

    def captions(self, include_unfinished: bool = False) -> list[Caption]:
        '''The transcript so far; optionally with the sentence still being spoken.'''
        current = self._sentences(self.text, self._shown)
        if current and not include_unfinished and is_incomplete_sentence(current[-1][1]):
            current.pop()
        return self.history + current

    def _continues(self, text: str, drop: int, keep: int, now: float) -> bool:
        '''False if text is a new text rather than a later version of self.text.'''
        rewritten = len(self.text) - drop - keep
        if rewritten > _MAX_REWRITE:
            return False
        if keep >= _PROBE or rewritten == 0:
            return True
        # (nearly) everything changed: normal for the first words, otherwise
        # the two versions must at least resemble each other
        return (now - self._shown[0] < _YOUNG
                or SequenceMatcher(None, self.text, text[:len(self.text)], autojunk=False).ratio() >= 0.6)

    @staticmethod
    def _sentences(text: str, shown: list[float]) -> list[Caption]:
        # Live Captions only drops whole lines, and a line always ends with a
        # sentence. Splitting line by line gives the same result before and
        # after the lines above it are dropped.
        captions: list[Caption] = []
        start = 0
        for line in text.splitlines(keepends=True):
            position = 0
            for sentence in split_into_sentences(line):
                found = line.find(sentence, position)
                if found >= 0:
                    position = found
                captions.append((shown[start + position], sentence))
                if found >= 0:
                    position = min(found + len(sentence), len(line) - 1)
            start += len(line)
        return captions
