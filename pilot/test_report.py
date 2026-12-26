"""Regression tests using captured Android records and threshold boundaries."""
from pathlib import Path
import unittest

from report import parse, stats, grade

RESULTS = Path(__file__).resolve().parents[1] / "results"


class PhoneReport(unittest.TestCase):
    def setUp(self):
        self.raw = (RESULTS / "tawc-cold.txt").read_text()

    def test_gate_includes_p95_and_allows_exact_cap(self):
        self.assertEqual(stats(range(1, 31)), (15.5, 29))
        self.assertEqual(grade((100, 100), (108, 108)), "TARGET")
        self.assertEqual(grade((100, 100), (110, 110)), "WITHIN CAP")
        self.assertEqual(grade((100, 100), (105, 110.001)), "FAIL")

    def test_first_warmup_excluded(self):
        engine, samples = parse(self.raw)
        self.assertEqual(engine, "tawc")
        self.assertEqual(len(samples["walk"]["direct"]), 30)
        self.assertEqual(grade(stats(samples["tree"]["direct"]), stats(samples["tree"][engine])), "FAIL")

    def test_incomplete_or_bad_output(self):
        for text in (self.raw[:-10], self.raw.replace('files=256', 'files=25', 1),
                     self.raw.replace('"pair":29', '"pair":28', 1),
                     self.raw.replace('"thermal":0', '"thermal":1', 1),
                     self.raw.replace('"pair":-3', '"pair":-2', 1),
                     (RESULTS / "import-no-tmpdir.txt").read_text()):
            with self.assertRaises(ValueError):
                parse(text)


if __name__ == "__main__":
    unittest.main()
