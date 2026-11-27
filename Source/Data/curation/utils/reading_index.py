"""Reverse views of a McBopomofo language model.

``lmreader.read_lm`` maps a reading to its values. Guessing or validating the
readings of a given text needs the opposite direction: value -> readings.
"""

from collections import defaultdict
from pathlib import Path
from typing import Union

from .lmreader import read_lm

# Marks a result line that still needs a human look. The guesser appends it,
# the validator warns when it is still there.
REVIEW_HINT_MARKER = "\t# REVIEW"

# value -> [(reading, score)], best score first
ValueIndex = dict[str, list[tuple[str, float]]]


def build_value_index(lm: dict[str, list[tuple[str, str]]]) -> ValueIndex:
    """Invert ``read_lm`` output into value -> [(reading, score)].

    Entries that are not plain text readings are skipped: underscore keys
    (punctuation, symbols), ``MACRO@`` values, and entries whose number of
    characters differs from their number of syllables.
    """

    index: dict[str, list[tuple[str, float]]] = defaultdict(list)

    for reading, unigrams in lm.items():
        if reading.startswith("_"):
            continue
        syllable_count = reading.count("-") + 1
        for value, score in unigrams:
            if value.startswith("MACRO@") or len(value) != syllable_count:
                continue
            index[value].append((reading, float(score)))

    for entries in index.values():
        entries.sort(key=lambda entry: -entry[1])

    return dict(index)


def load_value_index(path: Union[str, Path]) -> ValueIndex:
    """Read a McBopomofo LM file (such as data.txt) as a value index."""

    return build_value_index(read_lm(str(path)))


def build_syllable_tables(
    index: ValueIndex,
) -> tuple[set[str], dict[str, set[str]]]:
    """Return every syllable that occurs, and the syllables seen for each char."""

    syllables: set[str] = set()
    attested: dict[str, set[str]] = defaultdict(set)

    for value, entries in index.items():
        for reading, _ in entries:
            parts = reading.split("-")
            syllables.update(parts)
            for char, syllable in zip(value, parts):
                attested[char].add(syllable)

    return syllables, dict(attested)
