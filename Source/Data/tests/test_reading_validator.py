import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from curation.compilers.compiler_utils import HEADER
from curation.utils.reading_index import build_syllable_tables, build_value_index
from curation.validators import reading_validator as rv

SAMPLE_DATA = """ㄅㄨˋ 不 -3.0
ㄅㄨˊ 不 -3.4
ㄆㄚˋ 怕 -5.0
ㄒㄧㄥˊ 行 -4.0
ㄏㄤˊ 行 -4.4
ㄧㄣˊ 銀 -5.0
ㄧㄣˊ-ㄏㄤˊ 銀行 -6.0
ㄓㄨㄥˋ 重 -4.0
ㄔㄨㄥˊ 重 -6.5
"""


def lm_from_text(text: str) -> dict[str, list[tuple[str, str]]]:
    lm: dict[str, list[tuple[str, str]]] = {}
    for line in text.splitlines():
        reading, value, score = line.split(" ")
        lm.setdefault(reading, []).append((value, score))
    return lm


class ValidateLinesTest(unittest.TestCase):
    def setUp(self):
        index = build_value_index(lm_from_text(SAMPLE_DATA))
        self.syllables, self.attested = build_syllable_tables(index)

    def validate(self, *lines: str):
        return rv.validate_lines(lines, self.syllables, self.attested)

    def summary(self, *lines: str):
        return [(f.lineno, f.level) for f in self.validate(*lines)]

    def test_clean_lines_produce_no_findings(self):
        self.assertEqual(self.validate("銀行 ㄧㄣˊ ㄏㄤˊ", "不怕 ㄅㄨˊ ㄆㄚˋ"), [])

    def test_blank_and_comment_lines_are_ignored(self):
        self.assertEqual(self.validate("", "# note", "   \n"), [])

    def test_placeholder_is_an_error(self):
        findings = self.validate("A怕 ? ㄆㄚˋ")
        self.assertEqual([(f.lineno, f.level) for f in findings], [(1, rv.ERROR)])
        self.assertIn("placeholder '?' at position 1", findings[0].message)

    def test_malformed_syllables_are_errors(self):
        for bad in ["ㄆㄚˋˋ", "ㄅㄅ", "ㄚㄆ", "ㄆㄩ"]:
            with self.subTest(bad=bad):
                self.assertEqual(self.summary(f"不怕 ㄅㄨˊ {bad}"), [(1, rv.ERROR)])

    def test_wrong_syllable_count_is_an_error(self):
        findings = self.validate("銀行 ㄧㄣˊ", "銀行 ㄧㄣˊ ㄏㄤˊ ㄏㄤˊ")
        self.assertEqual([f.level for f in findings], [rv.ERROR, rv.ERROR])
        self.assertIn("1 syllables for 2 characters", findings[0].message)

    def test_missing_readings_is_an_error(self):
        self.assertEqual(self.summary("銀行"), [(1, rv.ERROR)])

    def test_valid_but_unknown_reading_for_a_character_is_a_warning(self):
        findings = self.validate("重 ㄆㄚˋ")
        self.assertEqual([f.level for f in findings], [rv.WARNING])
        self.assertIn("重@1 reads 'ㄆㄚˋ'", findings[0].message)
        self.assertIn("ㄓㄨㄥˋ", findings[0].message)

    def test_known_alternative_reading_is_fine(self):
        self.assertEqual(self.validate("重 ㄔㄨㄥˊ"), [])

    def test_character_the_lexicon_never_saw_is_not_checked(self):
        self.assertEqual(self.validate("鯊 ㄆㄚˋ"), [])

    def test_no_character_level_check_when_counts_do_not_line_up(self):
        # Only the count error: positions cannot be trusted.
        self.assertEqual(self.summary("重重 ㄆㄚˋ"), [(1, rv.ERROR)])

    def test_leftover_review_hint_is_a_warning(self):
        findings = self.validate("重 ㄓㄨㄥˋ\t# REVIEW 重@1: ㄓㄨㄥˋ* | ㄔㄨㄥˊ")
        self.assertEqual([f.level for f in findings], [rv.WARNING])
        self.assertIn("review hint", findings[0].message)

    def test_line_numbers_count_every_line(self):
        self.assertEqual(
            self.summary("銀行 ㄧㄣˊ ㄏㄤˊ", "", "# c", "銀行 ㄧㄣˊ"), [(4, rv.ERROR)]
        )

    def test_format_finding_follows_the_postprocessor_style(self):
        finding = rv.Finding(3, rv.ERROR, "oops")
        self.assertEqual(rv.format_finding(finding), "error (line 3): oops\n")


class CommandLineTest(unittest.TestCase):
    def run_main(self, content: str):
        with tempfile.TemporaryDirectory() as tmp:
            lexicon = Path(tmp) / "data.txt"
            lexicon.write_text(HEADER + SAMPLE_DATA, encoding="utf-8")
            source = Path(tmp) / "edited.txt"
            source.write_text(content, encoding="utf-8")
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                status = rv.main(["--lexicon", str(lexicon), str(source)])
        return status, out.getvalue(), err.getvalue()

    def test_exit_status_is_zero_without_errors(self):
        status, out, err = self.run_main("銀行 ㄧㄣˊ ㄏㄤˊ\n重 ㄆㄚˋ\n")
        self.assertEqual(status, 0)  # a warning does not fail the check
        self.assertEqual(out, "checked 2 lines: 0 errors, 1 warnings\n")
        self.assertTrue(err.startswith("warning (line 2):"))

    def test_exit_status_is_one_with_errors(self):
        status, out, err = self.run_main("銀行 ?  ㄏㄤˊ\n")
        self.assertEqual(status, 1)
        self.assertEqual(out, "checked 1 lines: 1 errors, 0 warnings\n")
        self.assertTrue(err.startswith("error (line 1):"))

    def test_missing_lexicon_is_reported(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            status = rv.main(["--lexicon", "/nonexistent/data.txt", "-"])
        self.assertEqual(status, 1)
        self.assertIn("not found", err.getvalue())


if __name__ == "__main__":
    unittest.main()
