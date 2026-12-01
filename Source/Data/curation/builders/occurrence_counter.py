"""Count phrase occurrences in a text corpus.

Replaces ``scripts/count_occurrences.py`` (and legacy ``bin/count.occurrence.py``).
Given a phrase list (first whitespace-delimited column per line, or ``-`` for
stdin), prints ``phrase count`` for each phrase found in the configured
corpus file.
"""

import argparse
import configparser
import multiprocessing
import sys
from pathlib import Path
from typing import Iterable, Optional, Sequence

from .. import CONFIG_FILE

_CORPUS = ""


def _init_worker(corpus: str) -> None:
    global _CORPUS
    _CORPUS = corpus


def _count_phrase(phrase: str) -> tuple[str, int]:
    return phrase, _CORPUS.count(phrase)


def load_corpus_path(config_file: Path = CONFIG_FILE) -> Path:
    """Read ``data.corpus_path`` from the project configuration file."""

    config = configparser.ConfigParser()
    if not config.read(config_file, encoding="utf-8"):
        raise FileNotFoundError(f"Config file not found: {config_file}")
    return Path(config.get("data", "corpus_path")).expanduser()


def read_phrases(lines: Iterable[str]) -> list[str]:
    """Extract the first column from non-empty, non-comment lines."""

    phrases: list[str] = []
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        phrases.append(stripped.split()[0])
    return phrases


def count_occurrences(
    phrases: Sequence[str],
    corpus: str,
    jobs: Optional[int] = None,
) -> list[tuple[str, int]]:
    """Count occurrences of each phrase in ``corpus``."""

    valid_phrases = [p for p in phrases if p]
    if not valid_phrases:
        return []
    if not corpus:
        return [(p, 0) for p in valid_phrases]

    ncores = multiprocessing.cpu_count()
    if jobs is not None and jobs > 0 and jobs < ncores:
        ncores = jobs

    if ncores == 1 or len(valid_phrases) == 1:
        return [(p, corpus.count(p)) for p in valid_phrases]

    with multiprocessing.Pool(
        processes=ncores, initializer=_init_worker, initargs=(corpus,)
    ) as pool:
        return pool.map(_count_phrase, valid_phrases)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Count phrase occurrences in a text corpus."
    )
    parser.add_argument(
        "-j",
        metavar="<nproc>",
        type=int,
        help="specify number of simultaneous search processes",
    )
    parser.add_argument(
        "--corpus",
        type=Path,
        help="corpus text file to search (default: corpus_path from textpool.rc)",
    )
    parser.add_argument(
        "phraselist",
        help="file with one phrase per line, use '-' for standard input",
    )
    args = parser.parse_args(argv)

    try:
        corpus_path = args.corpus if args.corpus is not None else load_corpus_path()
        corpus = corpus_path.read_text(encoding="utf-8")
    except (OSError, configparser.Error) as e:
        print(f"({e})", file=sys.stderr)
        return 1

    if args.phraselist == "-":
        phrases = read_phrases(sys.stdin)
    else:
        try:
            with open(args.phraselist, encoding="utf-8") as handle:
                phrases = read_phrases(handle)
        except OSError as e:
            print(f"({e})", file=sys.stderr)
            return 1

    for phrase, count in count_occurrences(phrases, corpus, jobs=args.j):
        print(f"{phrase} {count}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
