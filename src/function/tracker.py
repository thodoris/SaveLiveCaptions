'''
Turns successive readings of the Live Captions text into transcript changes.

CaptionTracker holds the capture state and has no I/O and no UI Automation:
texthook.hook() feeds it live readings, scripts/replay.py feeds it recorded
ones. For each reading (poll):
  1. split_into_sentences() cuts the text into sentences, protecting URLs,
     e-mail addresses, domains and decimals such as 3.14
  2. incomplete sentences (no final punctuation yet) are skipped
  3. a sentence similar to one saved in the last few seconds replaces that
     line if it is a better version (find_and_replace_similar)
  4. otherwise it is appended once it has been seen STABLE_THRESHOLD times
finish() flushes the pending and trailing sentences when recording stops.
Each call returns the Append / Replace actions to apply to the transcript.
'''
import re
from dataclasses import dataclass
from typing import Any, Dict

from function.config import MAX_SAVED_SENTENCES, SIMILARITY, STABLE_THRESHOLD
from function.dedup import Deduplicator

Caption = tuple[float, str]  # (time saved, sentence)

deduper = Deduplicator()


@dataclass(frozen=True)
class Append:
    '''Add a new line to the end of the transcript.'''
    caption: Caption


@dataclass(frozen=True)
class Replace:
    '''Replace the line of an earlier caption with a better version.'''
    old: Caption
    new: Caption


Action = Append | Replace


def split_into_sentences(text: str) -> list[str]:
    if not text:
        return []

    # handle space
    text = re.sub(r'\s+', ' ', text).strip()

    # -- Add email / url protection here if needed --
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

    # safe split, avoid splitting numbers like "3.14" or "2023.09.01" or "Ms. Menro"
    # specialized for Chinese, the live captions usually use "，" to separate long sentences without punctuation, so we can split by "，" if the sentence is too long and contains "，"
    chinese_punctuation = r'([，。！；？.;!?]+(?![0-9]))|((?<![A-Za-z0-9\w])\.(?![A-Za-z0-9]))'
    # general_punctuation is for English and other language
    general_punctuation = r'([。！？.;!?]+(?![0-9]))|((?<![A-Za-z0-9\w])\.(?![A-Za-z0-9]))'

    sentences = []
    i = 0
    current = ""

    def ends_sentence(pattern: str, current: str, lookahead: str) -> bool:
        # Include the next character so "(?![0-9])" can see it: otherwise "3." is
        # split off before the "14" of "3.14" arrives. Ignore matches that are
        # only in the lookahead character itself.
        m = re.search(pattern, current + lookahead)
        return m is not None and m.end() <= len(current)

    while i < len(text):
        current += text[i]
        lookahead = text[i + 1:i + 2]
        is_chinese = bool(re.search(r'[一-鿿]', current))
        # -- for Chinese, split by punctuation --
        if is_chinese:
            if ends_sentence(chinese_punctuation, current, lookahead):
                sentence = current.strip()
                for k, v in placeholders.items():
                    sentence = sentence.replace(k, v)
                if deduper.is_substantial_sentence(sentence):
                    sentences.append(sentence)
                current = ""
        else:
            # -- for non-Chinese, split by punctuation --
            if ends_sentence(general_punctuation, current, lookahead):
                sentence = current.strip()
                for k, v in placeholders.items():
                    sentence = sentence.replace(k, v)
                if deduper.is_substantial_sentence(sentence):
                    sentences.append(sentence)
                current = ""
        i += 1

    # handle last part
    if current.strip():
        sentence = current.strip()
        if deduper.is_substantial_sentence(sentence):
            sentences.append(sentence)

    return sentences


def is_incomplete_sentence(s: str) -> bool:
    s = s.strip()
    if not s:
        return True

    is_chinese = bool(re.search(r'[一-鿿]', s))
    # --for Chinese lossely judging--
    if is_chinese:
        # allow '，' for Chinese, but not for non-Chinese
        if s[-1] in ',，；;':
            return False

        return True

    #--for non-Chinese--
    else:
        if s[-1] in '.。!?！？':
            return False
        # if the sentence doesn't end with punctuation, it's likely incomplete
        if not re.search(r'[.。!?！？]', s):
            return True
        return False


def find_and_replace_similar(sentence: str, saved: list[Caption], now: float,
                             threshold: float = 0.85, max_time_diff: float = 3.0) -> tuple[None | int, bool]:
    """
    Find a saved caption similar to sentence.
    Returns (its index, whether sentence is a better version) if it was saved
    within max_time_diff seconds, otherwise (None, False).
    """
    # for short sentences, use higher threshold to avoid false positive
    threshold = 0.92 if len(sentence) <= 20 else threshold
    for i, (saved_time, saved_text) in enumerate(saved):
        if deduper.similarity_ratio(sentence, saved_text) >= threshold:
            # if in time window, consider replacing if it's a better version
            if now - saved_time <= max_time_diff:
                should_replace = deduper.is_better_version(sentence, saved_text)
                return (i, should_replace)
            else:
                # if it's too old, consider it as a new sentence and don't replace
                return (None, False)
    return (None, False)


class CaptionTracker:
    '''Capture state of one recording.'''

    def __init__(self) -> None:
        self.saved: list[Caption] = []           # recently saved captions, oldest first
        self.seen: set[str] = set()              # every sentence saved so far
        self.pending: dict[str, int] = {}        # {complete sentence: polls seen in a row}
        self.last_full_text = ""

    def _append(self, sentence: str, now: float) -> Append:
        self.seen.add(sentence)
        caption = (now, sentence)
        self.saved.append(caption)
        return Append(caption)

    def _replace(self, index: int, sentence: str) -> Replace:
        old = self.saved[index]
        new = (old[0], sentence)
        self.saved[index] = new
        self.seen.discard(old[1])
        self.seen.add(sentence)
        return Replace(old, new)

    def poll(self, text: str, now: float) -> list[Action]:
        '''Process one non-empty reading of the caption text taken at time now.'''
        actions: list[Action] = []
        pending: dict[str, int] = {}

        # dict.fromkeys: each sentence once, in spoken order
        for sentence in dict.fromkeys(split_into_sentences(text)):
            if is_incomplete_sentence(sentence):
                continue

            similar_index, should_replace = find_and_replace_similar(sentence, self.saved, now)
            if similar_index is not None:
                if should_replace:
                    actions.append(self._replace(similar_index, sentence))
                continue

            pending[sentence] = self.pending.get(sentence, 0) + 1
            if pending[sentence] >= STABLE_THRESHOLD and sentence not in self.seen:
                print(f"[SAVE] {sentence}")
                actions.append(self._append(sentence, now))
                # forget old captions, so that a sentence repeated much later
                # (e.g. after a loop) is recorded again
                if len(self.saved) >= MAX_SAVED_SENTENCES:
                    self.saved.pop(0)

        self.pending = pending
        self.last_full_text = text
        return actions

    def finish(self, now: float) -> list[Action]:
        '''Save what is still pending when recording stops.'''
        actions: list[Action] = []

        for sentence in self.pending:
            if sentence not in self.seen:
                print(f"[SAVE ON EXIT] {sentence}")
                actions.append(self._append(sentence, now))

        text = self.last_full_text
        if not text:
            return actions

        last_punct_match = None
        last_two_punct_match = None
        for m in re.finditer(r'[，。！？.;!?]+', text):
            last_two_punct_match = last_punct_match
            last_punct_match = m
        if last_punct_match:
            trailing_text = text[last_punct_match.end():].strip()
        else:
            trailing_text = text.strip()
        second_last_text = (text[last_two_punct_match.end(): last_punct_match.start() + 1].strip()
                            if last_two_punct_match else "")

        for label, candidate in (("SECOND LAST", second_last_text), ("TRAILING", trailing_text)):
            action = self._save_on_exit(candidate, label, now)
            if action is not None:
                actions.append(action)
        return actions

    def _save_on_exit(self, text: str, label: str, now: float) -> Action | None:
        if not text or text in self.seen:
            return None
        # a more complete version of a recently saved line replaces it
        for i, (_, saved_text) in enumerate(self.saved):
            if (deduper.similarity_ratio(text, saved_text) >= SIMILARITY
                    and deduper.is_better_version(text, saved_text)):
                print(f"[REPLACE {label} ON EXIT] {text}")
                return self._replace(i, text)
        if any(deduper.similarity_ratio(text, s) >= SIMILARITY for s in self.seen):
            return None
        print(f"[SAVE {label} ON EXIT] {text}")
        return self._append(text, now)
