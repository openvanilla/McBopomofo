"""Guess bopomofo readings for phrases that are not in the lexicon yet.

Replaces the legacy ``bpmfmap.py``. The input is a phrase list, one phrase per
line with the phrase in the first column (like ``cand.occ``). The output has
the same layout as ``BPMFMappings.txt``: ``phrase syllable syllable ...``.

Compared with previous ``bpmfmap.py``:

* A phrase is split into the best sequence of lexicon entries (Viterbi over
  the scores in data.txt), so a heteronym is read in the context around it.
* A lone 不 becomes ㄅㄨˊ before a 4th-tone syllable, otherwise ㄅㄨˋ.
* ``--annotate`` marks single-character guesses that still have a close second
  reading, and lists the alternatives for a human to choose from.
* A character the lexicon does not know falls back to the legacy tables
  (heterophony1.list, BPMFBase.txt) and then to ``?``; it never crashes.

Hand-edited results can be checked with ``mcbpmf-validate-readings``.
"""

import argparse
import math
import random
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator, Optional

from .. import PROJECT_ROOT
from ..utils.reading_index import REVIEW_HINT_MARKER, ValueIndex, load_value_index

UNKNOWN_READING = "?"
UNKNOWN_SCORE = -20.0  # fallback-node score; worse than any lexicon node
MAX_SPAN = 16  # longest substring looked up in the lexicon
DEFAULT_GAP = 1.5

AMBIGUOUS = "AMBIGUOUS"
NOT_IN_LEXICON = "NOT_IN_LEXICON"
UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class Segment:
    """A piece of the phrase [start, end) read as one lexicon entry."""

    start: int
    end: int
    reading: str  # syllables joined by "-"
    fallback: bool  # True when the lexicon has no entry and a legacy reading was used


@dataclass(frozen=True)
class ReviewNote:
    """A guess that deserves a human look."""

    position: int  # 0-based index into the phrase
    char: str
    kind: str  # AMBIGUOUS, NOT_IN_LEXICON or UNKNOWN
    alternatives: tuple[str, ...] = ()


def load_legacy_readings(data_dir: Path = PROJECT_ROOT) -> dict[str, str]:
    """Character -> first reading, built the way ``bpmfmap.py`` builds it."""

    legacy: dict[str, str] = {}

    for name in ("heterophony1.list", "BPMFBase.txt"):
        path = data_dir / name
        if not path.exists():
            continue
        with open(path, encoding="utf-8") as f:
            for line in f:
                if line.startswith("#"):
                    continue
                elements = line.split()
                if len(elements) >= 2 and elements[0] not in legacy:
                    legacy[elements[0]] = elements[1]

    return legacy


def segment(
    text: str,
    index: ValueIndex,
    legacy: dict[str, str],
    exclude: Optional[str] = None,
) -> list[Segment]:
    """Split text into the best-scoring sequence of lexicon entries.

    ``exclude`` hides one phrase from the lexicon (leave-one-out testing).
    """

    n = len(text)
    best = [-math.inf] * (n + 1)
    back: list[Optional[tuple[int, str, bool]]] = [None] * (n + 1)
    best[0] = 0.0

    for i in range(n):
        if best[i] == -math.inf:
            continue

        for j in range(i + 1, min(n, i + MAX_SPAN) + 1):
            piece = text[i:j]
            if piece == exclude or piece not in index:
                continue
            reading, score = index[piece][0]
            if best[i] + score > best[j]:
                best[j] = best[i] + score
                back[j] = (i, reading, False)

        if text[i] not in index:  # no single-character entry in the lexicon
            reading = legacy.get(text[i], UNKNOWN_READING)
            if best[i] + UNKNOWN_SCORE > best[i + 1]:
                best[i + 1] = best[i] + UNKNOWN_SCORE
                back[i + 1] = (i, reading, True)

    segments: list[Segment] = []
    j = n
    while j:
        entry = back[j]
        assert entry is not None
        i, reading, fallback = entry
        segments.append(Segment(i, j, reading, fallback))
        j = i
    segments.reverse()

    return segments


def apply_bu_rule(text: str, syllables: list[str], single: list[bool]) -> set[int]:
    """Lone 不: ㄅㄨˊ before a 4th-tone syllable, otherwise ㄅㄨˋ.

    Only a 不 that is its own segment is touched; a 不 inside a lexicon phrase
    keeps the phrase's reading. Returns the positions the rule handled.
    """

    handled: set[int] = set()

    for k, char in enumerate(text):
        if char == "不" and single[k] and k + 1 < len(text):
            syllables[k] = "ㄅㄨˊ" if syllables[k + 1].endswith("ˋ") else "ㄅㄨˋ"
            handled.add(k)

    return handled


def distinct_readings(index: ValueIndex, char: str) -> list[tuple[str, float]]:
    """Readings of one character, best first, without duplicates."""

    seen: set[str] = set()
    result: list[tuple[str, float]] = []

    for reading, score in index.get(char, []):
        if reading not in seen:
            seen.add(reading)
            result.append((reading, score))

    return result


def guess(
    text: str,
    index: ValueIndex,
    legacy: dict[str, str],
    gap: float = DEFAULT_GAP,
    exclude: Optional[str] = None,
) -> tuple[list[str], list[ReviewNote]]:
    """Guess the syllables of text; also return what needs a human look."""

    segments = segment(text, index, legacy, exclude)

    syllables: list[str] = []
    single = [False] * len(text)
    fallback = [False] * len(text)
    for seg in segments:
        syllables.extend(seg.reading.split("-"))
        if seg.end - seg.start == 1:
            single[seg.start] = True
            fallback[seg.start] = seg.fallback

    handled = apply_bu_rule(text, syllables, single)

    notes: list[ReviewNote] = []
    for k, char in enumerate(text):
        if not single[k] or k in handled:
            continue
        if syllables[k] == UNKNOWN_READING:
            notes.append(ReviewNote(k, char, UNKNOWN))
        elif fallback[k]:
            notes.append(ReviewNote(k, char, NOT_IN_LEXICON))
        else:
            readings = distinct_readings(index, char)
            if len(readings) >= 2 and readings[0][1] - readings[1][1] < gap:
                alternatives = tuple(reading for reading, _ in readings[:4])
                notes.append(ReviewNote(k, char, AMBIGUOUS, alternatives))

    return syllables, notes


def format_notes(syllables: list[str], notes: list[ReviewNote]) -> str:
    parts = []

    for note in notes:
        label = f"{note.char}@{note.position + 1}"
        if note.kind == AMBIGUOUS:
            others = [a for a in note.alternatives if a != syllables[note.position]]
            parts.append(f"{label}: {syllables[note.position]}* | {' | '.join(others)}")
        elif note.kind == NOT_IN_LEXICON:
            parts.append(
                f"{label}: not in lexicon, legacy table gave {syllables[note.position]}"
            )
        else:
            parts.append(f"{label}: unknown character")

    return "; ".join(parts)


def guess_lines(
    lines: Iterable[str],
    index: ValueIndex,
    legacy: dict[str, str],
    gap: float = DEFAULT_GAP,
    annotate: bool = False,
    review_only: bool = False,
) -> Iterator[str]:
    """Turn phrase-list lines into result lines."""

    for line in lines:
        if not line.strip() or line.startswith("#"):
            continue
        phrase = line.split()[0]
        syllables, notes = guess(phrase, index, legacy, gap)
        if review_only and not notes:
            continue
        result = phrase + " " + " ".join(syllables)
        if (annotate or review_only) and notes:
            result += REVIEW_HINT_MARKER + " " + format_notes(syllables, notes)
        yield result


def _is_cjk_ideographs(text: str) -> bool:
    return all(0x4E00 <= ord(char) <= 0x9FFF for char in text)


def run_self_test(
    index: ValueIndex, legacy: dict[str, str], count: int, gap: float
) -> None:
    """Leave-one-out check: each tested phrase is hidden from the lexicon.

    The truth is the lexicon's own top reading, so this measures agreement
    with data.txt, not linguistic correctness.
    """

    multi = {
        char
        for char, entries in index.items()
        if len(char) == 1 and len({reading for reading, _ in entries}) > 1
    }
    phrases = [v for v in index if 2 <= len(v) <= 4 and _is_cjk_ideographs(v)]
    sample = random.Random(7).sample(phrases, min(count, len(phrases)))

    def legacy_guess(text: str) -> str:
        return "-".join(legacy.get(char, UNKNOWN_READING) for char in text)

    subsets = {
        "all phrases": sample,
        "phrases with a heteronym": [t for t in sample if any(c in multi for c in t)],
    }
    totals = {}
    for label, subset in subsets.items():
        old = new = flagged = flag_errors = errors = 0
        for text in subset:
            truth = index[text][0][0]
            old += legacy_guess(text) == truth
            syllables, notes = guess(text, index, legacy, gap, exclude=text)
            wrong = "-".join(syllables) != truth
            new += not wrong
            errors += wrong
            flagged += bool(notes)
            flag_errors += bool(notes) and wrong
        totals[label] = (len(subset), old, new, flagged, flag_errors, errors)

    print(
        f"self-test: {len(sample)} random lexicon phrases (2-4 characters), "
        "exact phrase hidden"
    )
    for label, (total, old, new, _, _, _) in totals.items():
        print(
            f"  {label:<26} legacy {100.0 * old / total:5.1f}%   "
            f"this script {100.0 * new / total:5.1f}%   ({total} phrases)"
        )
    total, _, _, flagged, flag_errors, errors = totals["all phrases"]
    if errors:
        print(
            f"  review flags: {flagged}/{total} phrases flagged "
            f"({100.0 * flagged / total:.0f}%), catching {flag_errors}/{errors} "
            f"errors ({100.0 * flag_errors / errors:.0f}%)"
        )
    print("  (truth = the lexicon's own top reading; measures agreement with data.txt)")


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Guess bopomofo readings for phrases not in the lexicon."
    )
    parser.add_argument(
        "input",
        nargs="?",
        default=str(PROJECT_ROOT / "cand.occ"),
        help="phrase list, first column is the phrase; '-' reads stdin "
        "(default: cand.occ in the data directory)",
    )
    parser.add_argument(
        "--lexicon",
        type=Path,
        default=PROJECT_ROOT / "data.txt",
        help="compiled lexicon to learn from (default: data.txt)",
    )
    parser.add_argument(
        "--annotate",
        action="store_true",
        help="append '<TAB># REVIEW ...' to lines that need a human look",
    )
    parser.add_argument(
        "--review-only",
        action="store_true",
        help="print only the lines that have review notes (implies --annotate)",
    )
    parser.add_argument(
        "--gap",
        type=float,
        default=DEFAULT_GAP,
        help="flag a single-character guess when its second reading is within "
        f"this many log-score points (default: {DEFAULT_GAP})",
    )
    parser.add_argument(
        "--selftest",
        type=int,
        metavar="N",
        help="run a leave-one-out accuracy check on N lexicon phrases and exit",
    )
    args = parser.parse_args(argv)

    if not args.lexicon.exists():
        print(
            f"{args.lexicon} not found. "
            f"Build it first: make -C {PROJECT_ROOT} data.txt",
            file=sys.stderr,
        )
        return 1

    index = load_value_index(args.lexicon)
    legacy = load_legacy_readings()

    if args.selftest:
        run_self_test(index, legacy, args.selftest, args.gap)
        return 0

    def emit(lines: Iterable[str]) -> None:
        for result in guess_lines(
            lines, index, legacy, args.gap, args.annotate, args.review_only
        ):
            print(result)

    if args.input == "-":
        emit(sys.stdin)
    else:
        with open(args.input, encoding="utf-8") as f:
            emit(f)

    return 0


if __name__ == "__main__":
    sys.exit(main())
