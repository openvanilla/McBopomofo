"""Guess bopomofo readings for phrases that are not in the lexicon yet.

Replaces the legacy ``bpmfmap.py``. The input is a phrase list, one phrase per
line with the phrase in the first column (like ``cand.occ``). The output has
the same layout as ``BPMFMappings.txt``: ``phrase syllable syllable ...``.

Compared with previous ``bpmfmap.py``:

* A phrase is split into the best sequence of lexicon entries (Viterbi over
  the scores in data.txt), so a heteronym is read in the context around it.
* A lone 不 becomes ㄅㄨˊ before a 4th-tone syllable, otherwise ㄅㄨˋ.
* A character the lexicon does not know falls back to the legacy tables
  (heterophony1.list, BPMFBase.txt) and then to ``?``; it never crashes.
"""

import argparse
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator, Optional

from .. import PROJECT_ROOT
from ..utils.reading_index import ValueIndex, load_value_index

UNKNOWN_READING = "?"
UNKNOWN_SCORE = -20.0  # fallback-node score; worse than any lexicon node
MAX_SPAN = 16  # longest substring looked up in the lexicon
TRAILING_PARTICLE_READINGS = {"啦": "ㄌㄚ˙"}


@dataclass(frozen=True)
class Segment:
    """A piece of the phrase [start, end) read as one lexicon entry."""

    start: int
    end: int
    reading: str  # syllables joined by "-"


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
    back: list[Optional[tuple[int, str]]] = [None] * (n + 1)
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
                back[j] = (i, reading)

        if text[i] not in index:  # no single-character entry in the lexicon
            reading = legacy.get(text[i], UNKNOWN_READING)
            if best[i] + UNKNOWN_SCORE > best[i + 1]:
                best[i + 1] = best[i] + UNKNOWN_SCORE
                back[i + 1] = (i, reading)

    segments: list[Segment] = []
    j = n
    while j:
        entry = back[j]
        assert entry is not None
        i, reading = entry
        segments.append(Segment(i, j, reading))
        j = i
    segments.reverse()

    return segments


def apply_bu_rule(text: str, syllables: list[str], single: list[bool]) -> None:
    """Lone 不: ㄅㄨˊ before a 4th-tone syllable, otherwise ㄅㄨˋ.

    Only a 不 that is its own segment is touched; a 不 inside a lexicon phrase
    keeps the phrase's reading.
    """

    for k, char in enumerate(text):
        if char == "不" and single[k] and k + 1 < len(text):
            syllables[k] = "ㄅㄨˊ" if syllables[k + 1].endswith("ˋ") else "ㄅㄨˋ"


def apply_trailing_particle_rule(
    text: str, syllables: list[str], single: list[bool]
) -> None:
    """Trailing standalone particle (e.g. 啦 -> ㄌㄚ˙)."""

    if text and single[-1] and len(syllables) == len(text):
        override = TRAILING_PARTICLE_READINGS.get(text[-1])
        if override is not None:
            syllables[-1] = override


def guess(
    text: str,
    index: ValueIndex,
    legacy: dict[str, str],
    exclude: Optional[str] = None,
) -> list[str]:
    """Guess the syllables of text."""

    segments = segment(text, index, legacy, exclude)

    syllables: list[str] = []
    single = [False] * len(text)
    for seg in segments:
        syllables.extend(seg.reading.split("-"))
        if seg.end - seg.start == 1:
            single[seg.start] = True

    apply_bu_rule(text, syllables, single)
    apply_trailing_particle_rule(text, syllables, single)

    return syllables


def guess_lines(
    lines: Iterable[str],
    index: ValueIndex,
    legacy: dict[str, str],
) -> Iterator[str]:
    """Turn phrase-list lines into result lines."""

    for line in lines:
        if not line.strip() or line.startswith("#"):
            continue
        phrase = line.split()[0]
        syllables = guess(phrase, index, legacy)
        yield phrase + " " + " ".join(syllables)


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

    def emit(lines: Iterable[str]) -> None:
        for result in guess_lines(lines, index, legacy):
            print(result)

    if args.input == "-":
        emit(sys.stdin)
    else:
        with open(args.input, encoding="utf-8") as f:
            emit(f)

    return 0


if __name__ == "__main__":
    sys.exit(main())
