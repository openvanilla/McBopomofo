"""Reverse views of a McBopomofo language model.

``lmreader.read_lm`` maps a reading to its values. Guessing or validating the
readings of a given text needs the opposite direction: value -> readings.
"""

from collections import defaultdict
from pathlib import Path
from typing import Union

from .lmreader import read_lm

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
