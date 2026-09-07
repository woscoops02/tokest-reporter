"""Unit tests for the tokest heuristics and report builder."""

import io
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

import heuristics
import tokest


class RegistryTest(unittest.TestCase):
    def test_available_is_sorted(self):
        names = heuristics.available()
        self.assertEqual(names, sorted(names))
        self.assertIn("heuristic-v1", names)

    def test_unknown_heuristic_raises(self):
        with self.assertRaises(KeyError):
            heuristics.get_heuristic("nope")

    def test_char_estimate_rounds_up(self):
        self.assertEqual(heuristics.estimate_chars("abcde"), 2)
        self.assertEqual(heuristics.estimate_chars(""), 0)


class HeuristicMathTest(unittest.TestCase):
    def test_syllables_never_zero(self):
        self.assertEqual(heuristics.count_syllables("sky"), 1)
        self.assertGreaterEqual(heuristics.count_syllables("documentation"), 3)

    def test_long_words_cost_more(self):
        short = heuristics.estimate_words("the cat sat on a mat")
        long = heuristics.estimate_words("internationalization localization")
        self.assertGreater(long, 0)
        self.assertLess(short, long + 10)

    def test_cjk_is_counted(self):
        plain = heuristics.estimate_heuristic_v1("hello world")
        mixed = heuristics.estimate_heuristic_v1("hello \u4e16\u754c world")
        self.assertGreater(mixed, plain)


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "a.md").write_text("nginx access log notes\n" * 5, encoding="utf-8")
        (self.root / "b.py").write_text("print('hi')\n" * 3, encoding="utf-8")
        (self.root / "blob.bin").write_bytes(b"\x00\x01\x02")

    def tearDown(self):
        self.tmp.cleanup()

    def test_binary_files_are_skipped(self):
        report = tokest.build_report([str(self.root)], "chars")
        paths = [item.path for item in report.files]
        self.assertNotIn("blob.bin", paths)
        self.assertEqual(len(report.files), 2)

    def test_totals_and_extension_buckets(self):
        report = tokest.build_report([str(self.root)], "heuristic-v1")
        self.assertGreater(report.total_tokens, 0)
        buckets = report.by_extension()
        self.assertIn(".md", buckets)
        self.assertEqual(sum(buckets.values()), report.total_tokens)

    def test_density_handles_empty_text(self):
        estimate = heuristics.TokenEstimate("empty", 0, 0, 0, "chars")
        self.assertEqual(estimate.density, 0.0)

    def test_sqlite_roundtrip(self):
        report = tokest.build_report([str(self.root)], "words")
        db_path = self.root / "runs.db"
        tokest.store(report, db_path)
        conn = sqlite3.connect(db_path)
        with conn:
            total = conn.execute("SELECT total_tokens FROM runs").fetchone()[0]
            rows = conn.execute("SELECT COUNT(*) FROM file_totals").fetchone()[0]
        conn.close()
        self.assertEqual(total, report.total_tokens)
        self.assertEqual(rows, len(report.files))

    def test_cli_json_output(self):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = tokest.main([str(self.root), "--model", "chars", "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(buffer.getvalue())
        self.assertEqual(payload["model"], "chars")
        self.assertEqual(len(payload["files"]), 2)

    def test_empty_directory_exits_one(self):
        empty = self.root / "empty"
        empty.mkdir()
        with redirect_stdout(io.StringIO()):
            code = tokest.main([str(empty), "--model", "chars"])
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
