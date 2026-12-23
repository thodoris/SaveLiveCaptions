'''
Corrects names and acronyms in the transcript from a list the user keeps.

The list is a text file (config.GLOSSARY_FILE), one entry per line: the right
spelling, optionally followed by what Live Captions writes instead.

    # comment
    SEPA: Cepa, SIPA
    Walter

Live Captions often gets an acronym wrong by one letter, and that can be another
real acronym (PDF, PDA). So acronyms are only corrected from the listed forms.
Without a list, only corrections that are close to certain are made; see correct().

The snapshot file of a recording keeps the text as Live Captions showed it.
'''
import os
import re
import unicodedata
from collections import Counter
from functools import lru_cache
from os.path import commonprefix

from function import config

# Never changed: e-mail addresses, URLs and domains
_FIXED = r"\S+@\S+|https?://\S+|(?:\w+\.)+[a-z]{2,}(?!\w)"
_INNER_CAPITAL = re.compile(r"[a-z][A-Z]")  # SharePoint, eBay: not an ordinary word


def _key(text: str) -> str:
    return " ".join(text.casefold().split())


def is_acronym(term: str) -> bool:
    '''SEPA, WP2, also eSIM and eBay: at least half capitals.'''
    capitals = sum(c.isupper() for c in term)
    return term.isalnum() and capitals >= 2 and capitals * 2 >= len(term)


def distance(a: str, b: str) -> int:
    '''Number of letters to change, add or remove to get from a to b.'''
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        previous, row = row, [i]
        for j, y in enumerate(b, 1):
            row.append(min(previous[j] + 1, row[-1] + 1, previous[j - 1] + (x != y)))
    return row[-1]


def same_but_ending(a: str, b: str) -> bool:
    '''Do a and b only differ in their ending? Then both are probably right: Austria, Austrian.'''
    return len(commonprefix([a, b])) >= min(len(a), len(b)) - 1


def _plain(word: str) -> str:
    '''Lower case without accents.'''
    return "".join(c for c in unicodedata.normalize("NFD", word.casefold()) if not unicodedata.combining(c))


class Glossary:
    def __init__(self, entries: dict[str, list[str]] | None = None) -> None:
        '''entries: right spelling -> misheard forms.'''
        entries = entries or {}
        self.terms = list(entries)
        self.problems: list[str] = []
        self._terms = {_key(t): t for t in entries}
        self._heard: dict[str, str] = {}
        for term, forms in entries.items():
            for form in forms:
                other = self._terms.get(_key(form)) or self._heard.get(_key(form))
                if other and other != term:
                    self.problems.append(f"'{form}' is listed for {term}, but also stands for {other}; ignored")
                elif form != term:
                    self._heard[_key(form)] = term

        # words that are right as they are, also as part of a longer entry
        self._right = {_plain(w) for t in entries for w in t.split()}
        self._names = {_plain(t): t for t in entries
                       if t.isalpha() and t.isascii() and len(t) >= 6 and not is_acronym(t)}
        self._spelled = {}
        spelled = []
        for term in filter(is_acronym, entries):
            self._spelled[term.upper()] = term
            letters = [re.escape(c) for c in term.upper()]
            spelled += [r"\. ?".join(letters) + r"\.?", "-".join(letters)]
            if len(term) >= 3:  # "A I" can be the end of one thought and the start of the next
                spelled.append(" ".join(letters))

        known = sorted({**self._terms, **self._heard}, key=len, reverse=True)
        parts = [f"(?P<fixed>{_FIXED})"]
        if known:
            alternatives = "|".join(r"\s+".join(map(re.escape, k.split())) for k in known)
            parts.append(rf"(?P<known>(?i:{alternatives}))(?P<plural>[sS]?)(?!\w)")
        if spelled:
            parts.append(rf"(?P<spelled>{'|'.join(spelled)})(?!\w)")
        parts.append(r"(?P<word>[A-Z][A-Za-z]{4,})(?!\w)")
        self._pattern = re.compile(rf"(?<!\w)(?:{'|'.join(parts)})")
        self._correct = lru_cache(maxsize=20_000)(self._correct_uncached)

    def __bool__(self) -> bool:
        return bool(self.terms)

    def correct(self, sentence: str) -> str:
        '''
        The sentence with names and acronyms corrected:
        - misheard forms from the list, whatever their case, also in the plural (BDFs -> PDFs)
        - acronyms that were spelled out: S.E.P.A. or S E P A -> SEPA
        - capitals: Sharepoint -> SharePoint, Sepa -> SEPA. An ordinary word that
          looks like an entry (ants, or Ants at the start of a sentence) stays
        - names of 6 letters or more with one wrong letter, two from 10 letters
          on: Walder -> Walter. Not at the start of a sentence, where every word has a
          capital, and not if only the ending differs (Germany, Germans)
        '''
        return self._correct(sentence)[0] if self else sentence

    def changes(self, sentence: str) -> tuple[tuple[str, str], ...]:
        '''(heard, corrected) for everything correct() changes in the sentence.'''
        return self._correct(sentence)[1] if self else ()

    def captions(self, captions: list[tuple[float, str]]) -> list[tuple[float, str]]:
        try:
            return [(t, self.correct(sentence)) for t, sentence in captions]
        except Exception as e:  # an uncorrected transcript is better than none
            print(f"Glossary switched off: {e!r}")
            self.terms = []
            return captions

    def _correct_uncached(self, sentence: str) -> tuple[str, tuple[tuple[str, str], ...]]:
        changes = []

        def replace(m: re.Match) -> str:
            heard = m.group()
            right = self._right_form(m, sentence)
            if right != heard:
                changes.append((heard, right))
            return right

        return self._pattern.sub(replace, sentence), tuple(changes)

    def _right_form(self, m: re.Match, sentence: str) -> str:
        found = m.groupdict()
        heard = m.group()
        starts_sentence = not any(c.isalnum() for c in sentence[:m.start()])

        if found.get("known"):
            known, plural = found["known"], found["plural"]
            term = self._heard.get(_key(known))
            listed = term is not None
            term = term or self._terms[_key(known)]
            if plural and not (is_acronym(term) and len(known) >= 3):
                return heard  # another word
            if not listed and known != term:
                certain = _INNER_CAPITAL.search(term) or (
                    known[0].isupper() and not starts_sentence and len(term) >= 3)
                if not certain:
                    return heard
            # PDFS -> PDFs, but "PDFS" stays if it is an entry of its own
            return term + ("s" if plural else "")

        if found.get("spelled"):
            term = self._spelled[re.sub(r"[\s.-]", "", heard)]
            ends_sentence = heard.endswith(".") and m.end() == len(sentence)
            return term + ("." if ends_sentence else "")

        if found.get("word") and not starts_sentence:
            return self._similar_name(heard) or heard
        return heard

    def _similar_name(self, heard: str) -> str | None:
        word = _plain(heard)
        if word in self._right:
            return None
        similar = [term for name, term in self._names.items()
                   if not same_but_ending(name, word)
                   and abs(len(name) - len(word)) <= 2
                   and distance(name, word) <= (2 if len(name) >= 10 else 1)]
        return similar[0] if len(similar) == 1 else None


def parse(text: str) -> dict[str, list[str]]:
    entries: dict[str, list[str]] = {}
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            continue
        term, _, forms = line.partition(":")
        term = " ".join(term.split())
        if term:
            entries.setdefault(term, []).extend(" ".join(f.split()) for f in forms.split(",") if f.strip())
    return entries


def path() -> str:
    return os.path.expandvars(os.path.expanduser(config.GLOSSARY_FILE)) if config.GLOSSARY_FILE else ""


def load() -> Glossary:
    '''The user's glossary; an empty one if there is none or it cannot be read.'''
    file = path()
    if not file or not os.path.exists(file):
        return Glossary()
    try:
        with open(file, encoding="utf-8-sig") as f:
            glossary = Glossary(parse(f.read()))
    except Exception as e:  # never let the glossary prevent a recording
        print(f"Glossary not used, could not read {file}: {e}")
        return Glossary()
    print(f"Glossary: {len(glossary.terms)} entries from {file}")
    for problem in glossary.problems:
        print(f"Glossary: {problem}")
    return glossary


def count_changes(glossary: Glossary, sentences: list[str]) -> Counter:
    return Counter(change for s in sentences for change in glossary.changes(s))
