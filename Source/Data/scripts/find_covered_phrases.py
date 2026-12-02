#!/usr/bin/env python3
"""Find longer phrases in data.txt already covered by shorter phrases.

Uses a pure-Python Viterbi DP matching Gramambular2::ReadingGrid (max span length 6),
with an optional --verify-tui flag to cross-check hits against Tools/mcb_tui.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile

DAQIAN_MAP = {
    "ㄅ": "1", "ㄆ": "q", "ㄇ": "a", "ㄈ": "z", "ㄉ": "2", "ㄊ": "w", "ㄋ": "s", "ㄌ": "x",
    "ㄍ": "e", "ㄎ": "d", "ㄏ": "c", "ㄐ": "r", "ㄑ": "f", "ㄒ": "v",
    "ㄓ": "5", "ㄔ": "t", "ㄕ": "g", "ㄖ": "b", "ㄗ": "y", "ㄘ": "h", "ㄙ": "n",
    "ㄧ": "u", "ㄨ": "j", "ㄩ": "m",
    "ㄚ": "8", "ㄛ": "i", "ㄜ": "k", "ㄝ": ",", "ㄞ": "9", "ㄟ": "o", "ㄠ": "l", "ㄡ": ".",
    "ㄢ": "0", "ㄣ": "p", "ㄤ": ";", "ㄥ": "/", "ㄦ": "-",
    "ˊ": "6", "ˇ": "3", "ˋ": "4", "˙": "7",
}
TONES = set("ˊˇˋ˙")
COMPOSING_RE = re.compile(r"Composing : (.*)\|")
NODES_RE = re.compile(r"Nodes     : (.*?)  score=([^\s]+)")


def reading_to_daqian_keys(reading: str) -> str:
    """Convert a hyphen-delimited Bopomofo reading to mcb_tui Standard Daqian keys."""
    out: list[str] = []
    for syl in reading.split("-"):
        has_tone = any(ch in TONES for ch in syl)
        for ch in syl:
            out.append(DAQIAN_MAP[ch])
        if not has_tone:
            out.append("<Space>")
    return "".join(out)


def load_lm(
    data_path: Path, include_emoji: bool
) -> tuple[
    dict[tuple[str, ...], tuple[str, float]],
    dict[tuple[str, ...], list[tuple[str, float]]],
    list[tuple[tuple[str, ...], str, float, str]],
]:
    """Load best unigram per reading tuple, top-2 per reading, and candidate phrases."""
    best_unigram: dict[tuple[str, ...], tuple[str, float]] = {}
    top2_unigrams: dict[tuple[str, ...], list[tuple[str, float]]] = defaultdict(list)
    phrases: list[tuple[tuple[str, ...], str, float, str]] = []

    with data_path.open(encoding="utf-8") as f:
        for line in f:
            if line.startswith("#") or line.startswith("_"):
                continue
            parts = line.strip().split()
            if len(parts) < 3:
                continue
            reading, value, score_str = parts[0], parts[1], parts[2]
            if value.startswith("MACRO@"):
                continue

            score = float(score_str)
            syllables = tuple(reading.split("-"))
            prev = best_unigram.get(syllables)
            if prev is None or score > prev[1]:
                best_unigram[syllables] = (value, score)

            top2 = top2_unigrams[syllables]
            top2.append((value, score))
            top2.sort(key=lambda x: x[1], reverse=True)
            if len(top2) > 2:
                top2.pop()

            if not include_emoji and score_str == "-8":
                continue
            if len(syllables) >= 2 and len(value) == len(syllables):
                phrases.append((syllables, value, score, score_str))

    return best_unigram, top2_unigrams, phrases


def viterbi_walk(
    syllables: tuple[str, ...],
    best_unigram: dict[tuple[str, ...], tuple[str, float]],
    max_span_len: int,
    max_allowed_span: int,
) -> tuple[float, list[tuple[tuple[str, ...], str, float]]] | None:
    """Find the highest-scoring segmentation over spans of length 1..min(max_span_len, max_allowed_span)."""
    n = len(syllables)
    span_cap = min(max_span_len, max_allowed_span)
    dp_score = [-math.inf] * (n + 1)
    dp_back: list[tuple[int, tuple[str, ...], str, float] | None] = [None] * (n + 1)
    dp_score[0] = 0.0

    for j in range(1, n + 1):
        start_i = max(0, j - span_cap)
        for i in range(start_i, j):
            if dp_score[i] == -math.inf:
                continue
            span = syllables[i:j]
            entry = best_unigram.get(span)
            if entry is None:
                continue
            cand_score = dp_score[i] + entry[1]
            if cand_score > dp_score[j]:
                dp_score[j] = cand_score
                dp_back[j] = (i, span, entry[0], entry[1])

    if dp_score[n] == -math.inf:
        return None

    nodes: list[tuple[tuple[str, ...], str, float]] = []
    cur = n
    while cur > 0:
        step = dp_back[cur]
        assert step is not None
        prev_i, span, val, scr = step
        nodes.append((span, val, scr))
        cur = prev_i
    nodes.reverse()
    return dp_score[n], nodes


def verify_with_tui(
    tui_path: Path,
    data_path: Path,
    hits: list[tuple[tuple[str, ...], str, str, float, str]],
    candidates: list[tuple[tuple[str, ...], str, float, str]],
    mode: str,
    batch_size: int,
) -> tuple[int, int]:
    """Cross-check DP hits against Tools/mcb_tui --script --trace. Returns (checked, mismatched)."""
    checked = 0
    mismatched = 0

    def run_group(group: list[tuple[tuple[str, ...], str, str, float, str]], user_dir: Path) -> None:
        nonlocal checked, mismatched
        for start in range(0, len(group), batch_size):
            batch = group[start : start + batch_size]
            script = "".join(reading_to_daqian_keys("-".join(rd)) + "<Enter>" for rd, *_ in batch)
            proc = subprocess.run(
                [str(tui_path), str(data_path), "--script", "--trace", "--user-dir", str(user_dir)],
                input=script,
                text=True,
                capture_output=True,
                check=True,
            )
            blocks = proc.stdout.split("--- key: ")
            pre_enter = [
                blocks[i - 1] for i in range(1, len(blocks)) if blocks[i].startswith("<special>")
            ]
            if len(pre_enter) != len(batch):
                raise RuntimeError(
                    f"Expected {len(batch)} pre-Enter trace blocks, got {len(pre_enter)}"
                )
            for (rd, val, *_), blk in zip(batch, pre_enter):
                checked += 1
                m_comp = COMPOSING_RE.search(blk)
                m_nodes = NODES_RE.search(blk)
                if not (m_comp and m_nodes):
                    mismatched += 1
                    print(f"[TUI mismatch] {'-'.join(rd)} {val}: missing trace output", file=sys.stderr)
                    continue
                comp = m_comp.group(1)
                nodes_str = m_nodes.group(1)
                if comp != val or len(nodes_str.split()) <= 1:
                    mismatched += 1
                    print(
                        f"[TUI mismatch] {'-'.join(rd)} {val}: got Composing={comp!r}, Nodes={nodes_str!r}",
                        file=sys.stderr,
                    )

    with tempfile.TemporaryDirectory(prefix="mcb_tui_verify_") as tmp_dir:
        user_dir = Path(tmp_dir)
        if mode == "outscored":
            run_group(hits, user_dir)
        else:
            by_len: dict[int, list[tuple[tuple[str, ...], str, str, float, str]]] = defaultdict(list)
            for item in hits:
                by_len[len(item[1])].append(item)
            for length in sorted(by_len):
                (user_dir / "exclude-phrases.txt").write_text(
                    "".join(
                        f"{val} {'-'.join(rd)}\n"
                        for rd, val, *_ in candidates
                        if len(val) >= length
                    ),
                    encoding="utf-8",
                )
                run_group(by_len[length], user_dir)

    return checked, mismatched


def main() -> int:
    parser = argparse.ArgumentParser(
        description="List longer phrases in data.txt already covered by shorter phrases."
    )
    parser.add_argument("--data", type=Path, default=Path("data.txt"), help="Path to data.txt")
    parser.add_argument("--tui", type=Path, default=Path("./Tools/mcb_tui"), help="Path to mcb_tui")
    parser.add_argument("--min-len", type=int, default=2, help="Minimum phrase character length (default: 2)")
    parser.add_argument(
        "--max-span-len",
        type=int,
        default=8,
        help="Maximum single-node span length, matching Gramambular2 (default: 8)",
    )
    parser.add_argument(
        "--mode",
        choices=("outscored", "excluded"),
        default="excluded",
        help="excluded: disallow spans >= len(phrase) to find redundant composable candidates (default); "
             "outscored: shorter phrases already beat the longer phrase in data.txt",
    )
    parser.add_argument("--verify-tui", action="store_true", help="Cross-check hits with Tools/mcb_tui")
    parser.add_argument("--batch-size", type=int, default=2000, help="Phrases per mcb_tui batch when verifying")
    parser.add_argument("--include-emoji", action="store_true", help="Include score=-8 emoji entries")
    args = parser.parse_args()

    best_unigram, top2_unigrams, phrases = load_lm(args.data, args.include_emoji)
    candidates = [p for p in phrases if len(p[1]) >= args.min_len]

    hits: list[tuple[tuple[str, ...], str, str, float, str]] = []
    for syllables, value, orig_score, orig_score_str in candidates:
        max_allowed = args.max_span_len if args.mode == "outscored" else len(syllables) - 1
        res = viterbi_walk(syllables, best_unigram, args.max_span_len, max_allowed)
        if res is None:
            continue
        combined_score, nodes = res
        if args.mode == "excluded" and len(syllables) <= args.max_span_len:
            if any(
                other_val != value and other_scr > combined_score
                for other_val, other_scr in top2_unigrams.get(syllables, ())
            ):
                continue
        if len(nodes) > 1 and "".join(val for _, val, _ in nodes) == value:
            nodes_str = " ".join(f"{val}({'-'.join(span)})" for span, val, _ in nodes)
            hits.append((syllables, value, orig_score_str, combined_score, nodes_str))
            print(f"{'-'.join(syllables)}\t{value}\t{orig_score_str}\t{combined_score:.4f}\t{nodes_str}")

    print(
        f"Checked {len(candidates)} phrases (len >= {args.min_len}, mode={args.mode}); found {len(hits)} covered.",
        file=sys.stderr,
    )

    if args.verify_tui and hits:
        checked, mismatched = verify_with_tui(
            args.tui, args.data, hits, candidates, args.mode, args.batch_size
        )
        print(
            f"Verified {checked} hits against {args.tui}: {checked - mismatched} matched, {mismatched} mismatched.",
            file=sys.stderr,
        )
        if mismatched:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
