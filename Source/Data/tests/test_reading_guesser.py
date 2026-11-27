import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from typing import Optional

from curation.builders import reading_guesser as rg
from curation.compilers.compiler_utils import HEADER
from curation.mandarin.grid import most_plausible_walk
from curation.utils.reading_index import ValueIndex, build_value_index

SAMPLE_DATA = """ㄅㄨˋ 不 -3.0
ㄅㄨˊ 不 -3.4
ㄆㄚˋ 怕 -5.0
ㄍㄨㄟˇ 鬼 -5.5
ㄧㄣˊ 銀 -5.0
ㄒㄧㄥˊ 行 -4.0
ㄏㄤˊ 行 -4.4
ㄧㄣˊ-ㄏㄤˊ 銀行 -6.0
ㄘㄨㄣˊ 存 -5.5
ㄎㄨㄢˇ 款 -5.2
ㄘㄨㄣˊ-ㄎㄨㄢˇ 存款 -6.2
ㄓㄨㄥˋ 重 -4.0
ㄔㄨㄥˊ 重 -6.5
ㄐㄧㄣ 今 -4.5
ㄊㄧㄢ 天 -4.5
ㄐㄧㄣ-ㄊㄧㄢ 今天 -3.2
ㄐㄧㄣ-ㄊㄧㄢ MACRO@DATE_TODAY_SHORT -8
_punctuation_Standard_< ， -1.0
"""


def lm_from_text(text: str) -> dict[str, list[tuple[str, str]]]:
    """What read_lm() would return for these 'reading value score' lines."""

    lm: dict[str, list[tuple[str, str]]] = {}
    for line in text.splitlines():
        reading, value, score = line.split(" ")
        lm.setdefault(reading, []).append((value, score))
    return lm


class TextLM(dict):
    """Presents the index as most_plausible_walk wants it: text slice -> unigrams.

    The walk is written for readings -> values; feeding it characters with an
    empty separator runs the very same dynamic program over text.
    """

    def __init__(self, index: ValueIndex):
        super().__init__()
        self.index = index

    def get(self, key, default=None):
        return self.index.get(key, default)


class ValueIndexTest(unittest.TestCase):
    def test_skips_symbols_and_macros_and_sorts_best_first(self):
        index = build_value_index(lm_from_text(SAMPLE_DATA))
        self.assertNotIn("，", index)
        self.assertNotIn("MACRO@DATE_TODAY_SHORT", index)
        self.assertEqual(index["不"], [("ㄅㄨˋ", -3.0), ("ㄅㄨˊ", -3.4)])
        self.assertEqual(index["今天"], [("ㄐㄧㄣ-ㄊㄧㄢ", -3.2)])


class GuessTest(unittest.TestCase):
    def setUp(self):
        self.index = build_value_index(lm_from_text(SAMPLE_DATA))
        self.legacy: dict[str, str] = {}

    def guess(self, text: str, exclude: Optional[str] = None, gap: float = 1.5):
        return rg.guess(text, self.index, self.legacy, gap, exclude)

    def test_heteronym_is_read_in_context(self):
        # Alone, 行 is ㄒㄧㄥˊ; inside the phrase 銀行 it is ㄏㄤˊ.
        self.assertEqual(self.guess("行")[0], ["ㄒㄧㄥˊ"])
        self.assertEqual(
            self.guess("銀行存款")[0], ["ㄧㄣˊ", "ㄏㄤˊ", "ㄘㄨㄣˊ", "ㄎㄨㄢˇ"]
        )

    def test_hidden_phrase_falls_back_to_single_characters(self):
        self.assertEqual(self.guess("銀行", exclude="銀行")[0], ["ㄧㄣˊ", "ㄒㄧㄥˊ"])

    def test_bu_before_fourth_tone_becomes_second_tone(self):
        self.assertEqual(self.guess("不怕")[0], ["ㄅㄨˊ", "ㄆㄚˋ"])

    def test_bu_before_other_tones_becomes_fourth_tone(self):
        self.assertEqual(self.guess("不鬼")[0], ["ㄅㄨˋ", "ㄍㄨㄟˇ"])

    def test_bu_rule_works_in_both_directions(self):
        lm = lm_from_text("ㄅㄨˊ 不 -3.0\nㄅㄨˋ 不 -3.4\nㄍㄨㄟˇ 鬼 -5.5\n")
        index = build_value_index(lm)
        syllables, _ = rg.guess("不鬼", index, {})
        self.assertEqual(syllables, ["ㄅㄨˋ", "ㄍㄨㄟˇ"])

    def test_bu_at_the_end_is_left_alone(self):
        self.assertEqual(self.guess("怕不")[0], ["ㄆㄚˋ", "ㄅㄨˋ"])

    def test_bu_inside_a_lexicon_phrase_keeps_the_phrase_reading(self):
        lm = lm_from_text("ㄅㄨˋ-ㄆㄚˋ 不怕 -4.0\nㄅㄨˊ 不 -3.0\nㄆㄚˋ 怕 -5.0\n")
        syllables, _ = rg.guess("不怕", build_value_index(lm), {})
        self.assertEqual(syllables, ["ㄅㄨˋ", "ㄆㄚˋ"])

    def test_unknown_character_gets_a_placeholder_and_a_note(self):
        syllables, notes = self.guess("A怕")
        self.assertEqual(syllables, ["?", "ㄆㄚˋ"])
        self.assertEqual([(n.position, n.kind) for n in notes], [(0, rg.UNKNOWN)])

    def test_character_known_only_to_legacy_tables(self):
        self.legacy = {"鯊": "ㄕㄚ"}
        syllables, notes = self.guess("鯊怕")
        self.assertEqual(syllables, ["ㄕㄚ", "ㄆㄚˋ"])
        self.assertEqual(
            [(n.position, n.kind) for n in notes], [(0, rg.NOT_IN_LEXICON)]
        )

    def test_close_second_reading_is_flagged_with_alternatives(self):
        _, notes = self.guess("行")
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0].kind, rg.AMBIGUOUS)
        self.assertEqual(notes[0].alternatives, ("ㄒㄧㄥˊ", "ㄏㄤˊ"))

    def test_gap_controls_what_is_flagged(self):
        self.assertEqual(self.guess("行", gap=0.1)[1], [])  # 0.4 apart
        self.assertEqual(self.guess("重")[1], [])  # 2.5 apart
        self.assertEqual(len(self.guess("重", gap=3.0)[1]), 1)

    def test_lexicon_phrases_and_clear_cases_are_not_flagged(self):
        self.assertEqual(self.guess("銀行")[1], [])
        self.assertEqual(self.guess("怕")[1], [])  # single reading
        self.assertEqual(self.guess("不怕")[1], [])  # handled by the 不 rule

    def test_format_notes(self):
        syllables, notes = self.guess("A行")
        self.assertEqual(
            rg.format_notes(syllables, notes),
            "A@1: unknown character; 行@2: ㄒㄧㄥˊ* | ㄏㄤˊ",
        )


class SegmentTest(unittest.TestCase):
    def test_segmentation_matches_the_postprocessor_walk(self):
        """Guards against drift from grid.most_plausible_walk, which runs the
        same dynamic program in the readings -> values direction."""

        index = build_value_index(lm_from_text(SAMPLE_DATA))
        for text in ["銀行存款", "行存", "不怕鬼", "重行銀行", "存款銀行今天"]:
            mine = [(s.end - s.start, s.reading) for s in rg.segment(text, index, {})]
            nodes = most_plausible_walk(list(text), TextLM(index), separator="")
            theirs = [(len(n.reading), n.value) for n in nodes]
            self.assertEqual(mine, theirs, text)


class CommandLineTest(unittest.TestCase):
    def run_main(self, phrases: str, *extra: str) -> str:
        with tempfile.TemporaryDirectory() as tmp:
            lexicon = Path(tmp) / "data.txt"
            lexicon.write_text(HEADER + SAMPLE_DATA, encoding="utf-8")
            source = Path(tmp) / "cand.occ"
            source.write_text(phrases, encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                status = rg.main(["--lexicon", str(lexicon), str(source), *extra])
            self.assertEqual(status, 0)
        return out.getvalue()

    def test_output_layout_matches_the_legacy_tool(self):
        out = self.run_main("# comment\n銀行存款 12\n\n不怕 3\n")
        self.assertEqual(
            out, "銀行存款 ㄧㄣˊ ㄏㄤˊ ㄘㄨㄣˊ ㄎㄨㄢˇ\n不怕 ㄅㄨˊ ㄆㄚˋ\n"
        )

    def test_annotate_and_review_only(self):
        out = self.run_main("銀行\n行\n", "--annotate")
        self.assertEqual(
            out, "銀行 ㄧㄣˊ ㄏㄤˊ\n行 ㄒㄧㄥˊ\t# REVIEW 行@1: ㄒㄧㄥˊ* | ㄏㄤˊ\n"
        )
        out = self.run_main("銀行\n行\n", "--review-only")
        self.assertEqual(out, "行 ㄒㄧㄥˊ\t# REVIEW 行@1: ㄒㄧㄥˊ* | ㄏㄤˊ\n")

    def test_missing_lexicon_is_reported(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            status = rg.main(["--lexicon", "/nonexistent/data.txt", "-"])
        self.assertEqual(status, 1)
        self.assertIn("not found", err.getvalue())


if __name__ == "__main__":
    unittest.main()
