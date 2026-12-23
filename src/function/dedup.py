'''
Comparing sentences: normalization and similarity.

Used to score transcripts (scripts/replay.py). The capture itself follows the
caption text by position (function.tracker) and does not compare sentences.
'''
import re
from collections import Counter
from difflib import SequenceMatcher
from functools import lru_cache

from function.transformation import word_to_number

# The same sentences are compared many times, so the results are cached.


@lru_cache(maxsize=8192)
def _normalize(s: str) -> str:
    s = s.strip()
    # space
    s = re.sub(r'\s+', ' ', s)
    # @email.com -> at email dot com
    s = re.sub(r'(\w+)@(\w+)\.(\w+)', r'\1 at \2 dot \3', s)
    # .com .cn -> dot com dot cn dash
    s = re.sub(r'\.(com|cn|net|org|io|gov)', r' dot \1', s)
    # @ -> at
    s = re.sub('@', ' at ', s)
    # lower letter
    s = s.lower()
    # "twenty twenty six" -> "2026"
    s = word_to_number(s)
    # symbol
    s = re.sub(r'\s+([.,!?])', r'\1', s)
    return s


@lru_cache(maxsize=8192)
def _char_counts(s: str) -> Counter:
    return Counter(s)


@lru_cache(maxsize=65536)
def _ratio_at_least(a: str, b: str, threshold: float) -> bool:
    '''
    SequenceMatcher(None, a, b).ratio() >= threshold, for normalized sentences.

    ratio() is 2 * matching characters / total characters. The characters two
    strings have in common, in any order, are an upper limit for that, and much
    cheaper to count, so most pairs are ruled out without running the matcher.
    '''
    total = len(a) + len(b)
    if total:
        counts_a, counts_b = _char_counts(a), _char_counts(b)
        common = sum(min(n, counts_b[ch]) for ch, n in counts_a.items() if ch in counts_b)
        if 2.0 * common / total < threshold:
            return False
    return SequenceMatcher(None, a, b).ratio() >= threshold


class Deduplicator:
    def normalize_sentence(self, s: str) -> str:
        return _normalize(s)

    def similarity_ratio(self, s1: str, s2: str) -> float:
        """calculate the similarity"""
        norm1 = self.normalize_sentence(s1)
        norm2 = self.normalize_sentence(s2)
        return SequenceMatcher(None, norm1, norm2).ratio()

    def is_similar(self, s1: str, s2: str, threshold: float) -> bool:
        """Same as similarity_ratio(s1, s2) >= threshold, but much faster."""
        a, b = _normalize(s1), _normalize(s2)
        # different lengths alone often rule a pair out (see _ratio_at_least)
        if a and b and 2.0 * min(len(a), len(b)) / (len(a) + len(b)) < threshold:
            return False
        return _ratio_at_least(a, b, threshold)

    def comparable(self, s: str) -> str:
        '''Normalized sentence without its final punctuation, for containment checks.'''
        return self.normalize_sentence(s).rstrip('.!?。！？')
