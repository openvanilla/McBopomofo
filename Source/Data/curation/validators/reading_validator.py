"""Validate a hand-edited reading file (``phrase syllable syllable ...``).

Meant for the results of ``mcbpmf-guess`` after a human has fixed them, and for
new lines headed for ``BPMFMappings.txt``. Findings are written to stderr in
the same ``error (line N): ...`` style as the postprocessor.

Errors (the exit status is 1 when any is found):

* a ``?`` placeholder is still on the line;
* a syllable never occurs in the lexicon (malformed, or not a real syllable);
* the number of syllables differs from the number of characters.

Warnings:

* a syllable is valid, but the lexicon has never seen it for that character;
* a ``# REVIEW`` hint is still on the line.
"""

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

from .. import PROJECT_ROOT
from ..utils.reading_index import (
    REVIEW_HINT_MARKER,
    build_syllable_tables,
    load_value_index,
)

ERROR = "error"
WARNING = "warning"


@dataclass(frozen=True)
class Finding:
    lineno: int
    level: str  # ERROR or WARNING
    message: str


def _data_part(line: str) -> str:
    """The line without its trailing '<TAB># ...' hint."""

    return line.split("\t#", 1)[0].rstrip("\n")


def _is_data_line(line: str) -> bool:
    body = _data_part(line)
    return bool(body.strip()) and not body.lstrip().startswith("#")


def validate_lines(
    lines: Iterable[str],
    syllables: set[str],
    attested: dict[str, set[str]],
) -> list[Finding]:
    """Check result lines against the syllables and per-character readings."""

    findings: list[Finding] = []

    for lineno, line in enumerate(lines, 1):
        if not _is_data_line(line):
            continue

        word, *readings = _data_part(line).split()

        if REVIEW_HINT_MARKER in line:
            findings.append(
                Finding(lineno, WARNING, f"{word}: review hint is still on the line")
            )

        if not readings:
            findings.append(Finding(lineno, ERROR, f"{word}: no readings"))
            continue

        aligned = len(readings) == len(word)
        if not aligned:
            findings.append(
                Finding(
                    lineno,
                    ERROR,
                    f"{word}: {len(readings)} syllables for {len(word)} characters",
                )
            )

        for k, syllable in enumerate(readings):
            position = k + 1
            if syllable == "?":
                findings.append(
                    Finding(
                        lineno, ERROR, f"{word}: placeholder '?' at position {position}"
                    )
                )
            elif syllable not in syllables:
                findings.append(
                    Finding(
                        lineno,
                        ERROR,
                        f"{word}: '{syllable}' at position {position} is not a "
                        "syllable that occurs in the lexicon",
                    )
                )
            elif aligned and word[k] in attested and syllable not in attested[word[k]]:
                known = " | ".join(sorted(attested[word[k]])[:5])
                findings.append(
                    Finding(
                        lineno,
                        WARNING,
                        f"{word}: {word[k]}@{position} reads '{syllable}'; "
                        f"the lexicon knows {known}",
                    )
                )

    return findings


def format_finding(finding: Finding) -> str:
    return f"{finding.level} (line {finding.lineno}): {finding.message}\n"


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate a hand-edited reading file against the lexicon."
    )
    parser.add_argument("input", help="file to check; '-' reads stdin")
    parser.add_argument(
        "--lexicon",
        type=Path,
        default=PROJECT_ROOT / "data.txt",
        help="compiled lexicon to check against (default: data.txt)",
    )
    args = parser.parse_args(argv)

    if not args.lexicon.exists():
        print(
            f"{args.lexicon} not found. "
            f"Build it first: make -C {PROJECT_ROOT} data.txt",
            file=sys.stderr,
        )
        return 1

    syllables, attested = build_syllable_tables(load_value_index(args.lexicon))

    if args.input == "-":
        lines = sys.stdin.readlines()
    else:
        with open(args.input, encoding="utf-8") as f:
            lines = f.readlines()

    findings = validate_lines(lines, syllables, attested)
    for finding in findings:
        sys.stderr.write(format_finding(finding))

    errors = sum(1 for finding in findings if finding.level == ERROR)
    checked = sum(1 for line in lines if _is_data_line(line))
    print(
        f"checked {checked} lines: {errors} errors, {len(findings) - errors} warnings"
    )

    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
