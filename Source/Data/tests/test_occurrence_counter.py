import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from curation.builders import occurrence_counter as oc


class ReadPhrasesTest(unittest.TestCase):
    def test_skips_comments_and_blanks_and_takes_first_column(self):
        lines = [
            "# header comment\n",
            "\n",
            "   \n",
            "銀行 10\n",
            "  存款\t20\n",
            "今天\n",
        ]
        self.assertEqual(oc.read_phrases(lines), ["銀行", "存款", "今天"])


class CountOccurrencesTest(unittest.TestCase):
    def test_counts_substrings_single_and_multiprocess(self):
        corpus = "銀行存款，今天去銀行領存款，銀行。"
        phrases = ["銀行", "存款", "不存在"]
        expected = [("銀行", 3), ("存款", 2), ("不存在", 0)]

        self.assertEqual(oc.count_occurrences(phrases, corpus, jobs=1), expected)
        self.assertEqual(oc.count_occurrences(phrases, corpus, jobs=2), expected)

    def test_empty_inputs(self):
        self.assertEqual(oc.count_occurrences([], "abc", jobs=1), [])
        self.assertEqual(oc.count_occurrences(["a"], "", jobs=1), [("a", 0)])


class CommandLineTest(unittest.TestCase):
    def test_reads_file_and_writes_space_separated_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = Path(tmp) / "corpus.txt"
            corpus.write_text("一二三 一二 一", encoding="utf-8")
            phrases = Path(tmp) / "phrase.list"
            phrases.write_text("# comment\n一\n一二\n四\n", encoding="utf-8")

            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                status = oc.main(
                    ["-j", "1", "--corpus", str(corpus), str(phrases)]
                )

        self.assertEqual(status, 0)
        self.assertEqual(out.getvalue(), "一 3\n一二 2\n四 0\n")

    def test_reads_stdin_with_dash(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = Path(tmp) / "corpus.txt"
            corpus.write_text("測試測試", encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(
                io.StringIO()
            ):
                orig_stdin = oc.sys.stdin
                try:
                    oc.sys.stdin = io.StringIO("測試\n")
                    status = oc.main(["-j", "1", "--corpus", str(corpus), "-"])
                finally:
                    oc.sys.stdin = orig_stdin

        self.assertEqual(status, 0)
        self.assertEqual(out.getvalue(), "測試 2\n")

    def test_missing_corpus_returns_error(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            status = oc.main(["--corpus", "/nonexistent/corpus.txt", "-"])
        self.assertEqual(status, 1)
        self.assertTrue(err.getvalue())

    def test_missing_phraselist_returns_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = Path(tmp) / "corpus.txt"
            corpus.write_text("abc", encoding="utf-8")
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                status = oc.main(
                    ["--corpus", str(corpus), "/nonexistent/phrase.list"]
                )
        self.assertEqual(status, 1)
        self.assertTrue(err.getvalue())


if __name__ == "__main__":
    unittest.main()
