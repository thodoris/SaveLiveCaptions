'''
Help with the glossary of names and acronyms (config.GLOSSARY_FILE).

    python scripts/glossary.py                          what the glossary corrects in
                                                        your recordings, and what to add
    python scripts/glossary.py --correct TRANSCRIPT.txt correct an earlier transcript;
                                                        writes TRANSCRIPT_corrected.txt

The first form reads the snapshots of all recordings and changes nothing. If there
is no glossary yet, it creates one with instructions and no entries.
'''
import argparse
import re
import sys
from collections import Counter
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "src"), str(Path(__file__).resolve().parent)]

import replay  # noqa: E402
from function import config, glossary, snapshots  # noqa: E402
from function.save import save_dir  # noqa: E402

TEMPLATE = '''# Names and acronyms that Live Captions gets wrong, one per line.
#
# The right spelling, then a colon and what Live Captions writes instead:
#     SEPA: Cepa, SIPA
# A name of 6 letters or more can stand alone; one wrong letter is then corrected
# without listing it (Walder becomes Walter):
#     Walter
# An entry is never changed itself. So if two similar names or acronyms both occur
# in your meetings, add both.
#
# Used from the next recording on. Lines starting with # are ignored.
'''
CAPITALISED = re.compile(r"(?<!\w)[A-Z][A-Za-z0-9]+(?!\w)")


def recordings() -> dict[str, list[str]]:
    '''Transcript lines of every recording with snapshots, uncorrected.'''
    result = {}
    for path in sorted(Path(save_dir or config.DEFAULT_SAVE_DIR).glob("snapshots/*.snapshots.jsonl")):
        try:
            result[path.name.split(".")[0]] = replay.replay(snapshots.read(path)[1])[0]
        except Exception as e:
            print(f"Skipped {path.name}: {e}")
    return result


def resembles(word: str, term: str) -> bool:
    '''Could this be a misheard form? Looser than what the recorder corrects by itself.'''
    a, b = word.casefold(), term.casefold()
    if a == b or min(len(a), len(b)) < 3 or a.rstrip("s") == b.rstrip("s"):
        return False
    if not glossary.is_acronym(term) and glossary.same_but_ending(a, b):
        return False
    return glossary.distance(a, b) <= (1 if max(len(a), len(b)) < 6 else 2)


def suggestions(words: glossary.Glossary, lines: list[str]) -> dict[str, dict[str, list[str]]]:
    '''term -> similar word -> lines with it, for words that are not corrected yet.'''
    found: dict[str, dict[str, list[str]]] = {}
    known = {t.casefold() for t in words.terms}
    for line in lines:
        for word in dict.fromkeys(CAPITALISED.findall(words.correct(replay.sentence_of(line)))):
            if word.casefold() in known:
                continue
            for term in words.terms:
                if resembles(word, term):
                    found.setdefault(term, {}).setdefault(word, []).append(line.strip())
    return found


def frequent_names(lines: list[str]) -> Counter:
    '''Capitalised words inside sentences that never occur in lower case.'''
    sentences = [replay.sentence_of(line) for line in lines]
    ordinary = set(re.findall(r"(?<!\w)[a-z]+(?!\w)", " ".join(sentences)))
    return Counter(w for s in sentences for w in CAPITALISED.findall(s[1:]) if w.lower() not in ordinary)


def context(line: str, word: str, width: int = 90) -> str:
    text = replay.sentence_of(line)
    at = max(0, text.find(word) - width // 2)
    return f"{line[:10]} {'...' if at else ''}{text[at:at + width]}{'...' if at + width < len(text) else ''}"


def report(words: glossary.Glossary, found: dict[str, list[str]]) -> None:
    lines = [line for part in found.values() for line in part]
    print(f"{len(found)} recordings, {len(lines)} lines\n")
    if not words:
        print("Names and acronyms that occur most often:")
        print("  " + ", ".join(f"{w} ({n})" for w, n in frequent_names(lines).most_common(60)))
        return
    print("Corrected by the glossary:")
    for (heard, right), n in glossary.count_changes(words, [replay.sentence_of(x) for x in lines]).most_common():
        print(f"  {n:3} x {heard} -> {right}")
    print("\nSimilar, but not corrected. Add the misheard ones to the entry:")
    for term, similar in suggestions(words, lines).items():
        print(f"  {term}: {', '.join(similar)}")
        for word, where in sorted(similar.items(), key=lambda x: -len(x[1])):
            print(f"    {word} ({len(where)} lines), e.g. {context(where[0], word)}")


def correct_file(words: glossary.Glossary, path: Path) -> Path:
    target = path.with_name(f"{path.stem}_corrected{path.suffix}")
    lines = path.read_text(encoding="utf-8").splitlines()
    with open(target, "x", encoding="utf-8") as f:  # never overwrites
        for line in lines:
            stamp = replay.TIMESTAMP.match(line)
            start = stamp.end() if stamp else 0
            f.write(line[:start] + words.correct(line[start:]) + "\n")
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description="Help with the glossary of names and acronyms.")
    parser.add_argument("--correct", type=Path, metavar="TRANSCRIPT", help="correct an earlier transcript")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    if not glossary.path():
        raise SystemExit("The glossary is switched off (GLOSSARY_FILE in src/function/config.py).")
    file = Path(glossary.path())
    if not file.exists():
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(TEMPLATE, encoding="utf-8")
        print(f"Created {file}")
    words = glossary.load()

    if args.correct:
        if not words:
            raise SystemExit("The glossary has no entries yet.")
        try:
            print(f"Written: {correct_file(words, args.correct)}")
        except FileExistsError as e:
            raise SystemExit(f"Already there, not overwritten: {e.filename}")
    else:
        report(words, recordings())


if __name__ == "__main__":
    main()
