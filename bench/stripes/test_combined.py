"""Test the shortest matches and the paired planner measurements."""
from contextlib import redirect_stdout
from io import StringIO
import random
import unittest

from branch_study import SYMBOLS, sample_counts
from cost_study import windows
from measure_team import COMBINED, COMBINED_DRIVERS, command, placement
from team_report import summarize
from test_emission import ShiftOutput
from test_team_report import fixtures


class Combined(ShiftOutput):
    def test_branch_samples(self):
        lines = [f"    01af {symbol}" for symbol in SYMBOLS] + ["ff00 [unknown]", ""]
        self.assertEqual(sample_counts(lines + lines[:1]), [5, 2, 1, 1])
        for invalid in ([], lines[1:], lines + ["no address"], lines + ["badrow"]):
            with self.assertRaises(ValueError):
                sample_counts(invalid)

    def test_minimum_match_boundary(self):
        # On row zero Paeth predicts the preceding pixel's channel.
        # Invert it so repeated sequences have controlled lengths.
        rng = random.Random(8264)
        for c in (3, 4):
            dims = 16384, 1, c
            frames = []
            for length in (3, 4, 5, 7, 8, 258, 259):
                residuals = bytearray()
                while len(residuals) < dims[0]*c:
                    word = rng.randbytes(length)
                    residuals.extend(word + b"\x01" + word + b"\x02")
                pixels = residuals[:dims[0]*c]
                for i in range(c, len(pixels)):
                    pixels[i] = (pixels[i] + pixels[i-c]) & 255
                frames.append(bytes(pixels))
            self.compare(dims, 1, frames + frames[:1], COMBINED_DRIVERS)

    def test_planner_pairs(self):
        for trial in range(8):
            for driver in COMBINED_DRIVERS:
                self.assertEqual(placement(driver, trial), placement("inplace-pool4", trial))
                self.assertEqual(command(driver)[1], (2,))
        costs = {"inplace-shift4": 200, "inplace-lead-shift4": 150, "inplace-lead-min4": 120}
        rows = [dict(row, round=i, cpu_ns=costs.get(row["driver"], 100))
                for i in range(1, 17) for row in fixtures(COMBINED)]
        out = StringIO()
        with redirect_stdout(out):
            windows([rows], COMBINED)
            self.assertIn("inplace-shift4 inplace-lead-shift4 cpu_ns 1 -25.00%", out.getvalue())
            self.assertIn("inplace-lead-shift4 inplace-lead-min4 cpu_ns 1 -20.00%", out.getvalue())
            with self.assertRaisesRegex(ValueError, "complete rotations"):
                windows([[row for row in rows if row["round"] < 16]], COMBINED)
            for driver in ("inplace-lead-shift4", "inplace-min4", "inplace-lead-min4"):
                with self.assertRaisesRegex(ValueError, "changed output"):
                    summarize([dict(r, output_sha256="other") if r["driver"] == driver else r for r in rows])


if __name__ == "__main__":
    unittest.main()
