"""Check paired lookups, literal tie breaks and the adjacent timing controls."""
from contextlib import redirect_stdout
from io import StringIO
from itertools import product
import random
import unittest

from cost_study import EVENTS, windows
from measure_team import ADJACENT, ADJACENT_DRIVERS, command, placement
from reach_study import ADJACENT_CASES, FRAMES, pixels, report
from team_report import summarize
from test_emission import ShiftOutput
from test_lanes import retry_frame
from test_shift import lengths, patterned
from test_team_report import fixtures


class Adjacent(ShiftOutput):
    def test_neighbor_reads(self):
        # Only lengths 1 and 2 could observe the newly settled neighbor.
        # Neither can occur in the low byte of an ordinary candidate.
        for i in (2, 4, 6, 8):
            left = i - 1
            overlaps = [n for n in range(256) if i in (left+n-1, left+n)]
            self.assertEqual(overlaps, [1, 2])
            for n in (0, *range(3, 256)):
                self.assertGreaterEqual(left+n-1, 0)
                self.assertLess(left+n, i+255)

    def test_equal_prices_preserve_first_tag(self):
        unit = 1 << 32
        mask = ~(unit-1)
        for a, b, r in product((0, 1, 2, 3, 4), repeat=3):
            for x, y in product((0, 1, 3, 0x7fff00ff), repeat=2):
                first = last = unit + 1
                left, right, rest = a*unit+x, b*unit+y, r*unit
                high = min(right, rest + last)
                expected = min(left, (high & mask) + first)
                local = min(left, (right & mask) + first)
                self.assertEqual(min(local, rest + (last & mask) + first), expected)

    def test_pair_alignment_and_minimum_match_lengths(self):
        rng = random.Random(8374)
        for c in (3, 4):
            width = 16384
            frames = [pixels(str(n), rng, width, c) for n in (1, 2, 3, 4, 5, 7, 8, 23, 24, 240, 258)]
            # Move the same residual runs through all four pair boundaries.
            residuals = bytearray()
            while len(residuals) < width*c:
                run = rng.randbytes(rng.randint(3, 7))
                residuals.extend(run + b"\x00" + run + b"\x01")
            for offset in range(8):
                row = (bytearray(offset) + residuals)[:width*c]
                for j in range(c, len(row)):
                    row[j] = (row[j] + row[j-c]) & 255
                frames.append(bytes(row))
            self.compare((width, 1, c), 1, frames + frames[:1], ADJACENT_DRIVERS)

    def test_part_padding_and_reuse(self):
        rng = random.Random(8375)
        for width in (1364, 1365, 1366):
            size = width*3*17
            noise = rng.randbytes(size)
            small = noise.translate(bytes(v & 7 for v in range(256)))
            self.compare((width, 17, 3), 1, [small, bytes(size), noise, small], ADJACENT_DRIVERS)
        dims, retry = retry_frame()
        self.compare(dims, 2, [retry, bytes(len(retry)), retry], ADJACENT_DRIVERS)
        for workers in (3, 8):
            frames = [patterned(389*4, lengths(513, workers), mask) for mask in ((1, 2), (), (0, 1, 2))]
            self.compare((389, 513, 4), workers, frames+frames[:1], ADJACENT_DRIVERS)

    def test_control_comparisons(self):
        for trial in range(8):
            for driver in ADJACENT_DRIVERS:
                self.assertEqual(placement(driver, trial), placement("inplace-singlewrite", trial))
                self.assertEqual(command(driver), (driver, (2,)))
        values = {"inplace-singlewrite": 200, "inplace-plain8": 160, "inplace-staged": 150}
        rows = [dict(r, round=i, cpu_ns=values.get(r["driver"], 120))
                for i in range(1, 13) for r in fixtures(ADJACENT)]
        out = StringIO()
        with redirect_stdout(out):
            windows([rows], ADJACENT)
            self.assertIn("inplace-plain8 inplace-staged cpu_ns 1 -6.25%", out.getvalue())
            for driver, change in (("singlewrite", "-40.00%"), ("plain8", "-25.00%"), ("staged", "-20.00%")):
                self.assertIn(f"inplace-{driver} inplace-expanded cpu_ns 1 {change}", out.getvalue())
            with self.assertRaisesRegex(ValueError, "complete rotations"):
                windows([[r for r in rows if r["round"] < 12]], ADJACENT)
            for driver, _ in ADJACENT["adjacent"][3:]:
                with self.assertRaisesRegex(ValueError, "changed output"):
                    summarize([dict(r, output_sha256="different") if r["driver"] == driver else r for r in rows])

    def test_single_worker_report(self):
        rows = [dict(case=case, driver=d, round=i, frames=FRAMES, **dict.fromkeys(EVENTS, 100*FRAMES))
                for case in ADJACENT_CASES for d in ADJACENT_DRIVERS for i in range(1, 9)]
        with redirect_stdout(StringIO()):
            report(rows, ADJACENT_DRIVERS, ADJACENT_CASES)
            with self.assertRaisesRegex(ValueError, "incomplete"):
                report(rows[:-1], ADJACENT_DRIVERS, ADJACENT_CASES)


if __name__ == "__main__":
    unittest.main()
