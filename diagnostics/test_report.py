"""Integrity checks against completed, on-device diagnostic records."""

import unittest
from report import parse, phases, split
from cost import ROOT, sequence


def capture(stamp, suite):
    path = ROOT / f"results/phone-20261226-{stamp}Z/{suite}.txt"
    return parse(path.read_text())[1]


class Diagnostics(unittest.TestCase):
    def test_positions_and_neighbors(self):
        for size in (4, 8):
            seq = sequence(tuple(map(str, range(size))), "job", size)[size:]
            blocks = [seq[i : i + size] for i in range(0, len(seq), size)]
            self.assertTrue(all(len(set(p)) == size for p in zip(*blocks)))
            edges = [p for b in blocks for p in zip(b, b[1:])]
            self.assertEqual(len(set(edges)), size * (size - 1))

    def test_phase_order_and_sync(self):
        row = capture("190731", "spawncost")[4]
        phases(row)
        for changes in (dict(stamps=row["stamps"][::-1]), dict(endSync=row["ns"] + 1)):
            with self.assertRaises(ValueError):
                phases({**row, **changes})

    def test_batch_counts_and_warmup(self):
        rows = capture("191028", "batch")
        self.assertEqual(len(split(rows, "batch")["group.16"]), 32)
        with self.assertRaises(ValueError):
            split(rows[1:], "batch")
        rows[-1]["out"] = "verified=15"
        with self.assertRaises(ValueError):
            split(rows, "batch")

    def test_thermal_and_order(self):
        rows = capture("191227", "scratch")
        self.assertEqual(len(split(rows, "scratch")["vplain.cpu"]), 60)
        rows[4]["thermal"] = 1
        with self.assertRaises(ValueError):
            split(rows, "scratch")
        rows[4]["thermal"] = 0
        rows[4], rows[5] = rows[5], rows[4]
        with self.assertRaises(ValueError):
            split(rows, "scratch")

    def test_storage_order_and_timing(self):
        rows = capture("191323", "storage")
        self.assertEqual(len(split(rows, "storage")["storage"]), 300)
        rows[-1]["fileFirst"] = False
        with self.assertRaises(ValueError):
            split(rows, "storage")
        rows[-1]["fileFirst"] = True
        rows[-1]["marker"] = 0
        with self.assertRaises(ValueError):
            split(rows, "storage")

    def test_inner_timestamps(self):
        rows = capture("190556", "detail")
        self.assertEqual(len(split(rows, "detail")["direct"]), 32)
        rows[-1]["origin"] = 0
        with self.assertRaises(ValueError):
            split(rows, "detail")


if __name__ == "__main__":
    unittest.main()
