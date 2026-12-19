"""Test packed price propagation, including the reset after a covering match."""
from contextlib import redirect_stdout
from io import StringIO
from itertools import product
import random
import unittest

from branch_study import CYCLE_PERIOD, FRAMES, SYMBOLS, cycle_report, symbol_counts
from cost_study import windows
from measure_team import CARRY, CARRY_DRIVERS, command, placement
from team_report import summarize
from test_emission import ShiftOutput
from test_shift import lengths, patterned
from test_team_report import fixtures


class Carry(ShiftOutput):
    def test_packed_ties_and_wrapping_prices(self):
        # Reference arithmetic for the three rewrites. Only the price
        # propagates, even if the low half breaks a tie between tokens.
        mod = 1 << 64
        high = mod - (1 << 32)
        edges = (0, 1, 2, 2**31 - 1, 2**31, 2**32 - 1)
        for tail, match, delta in product(edges, repeat=3):
            rest = tail << 32
            for tag in (0, 1, 3, 258, 0xffffffff):
                best = (match << 32) | tag
                cost = (delta << 32) | 1
                literal = (rest + cost) % mod
                expected = min(best, literal) & high
                self.assertEqual(min(best & high, (rest + (cost & high)) % mod), expected)
                self.assertEqual((best & high) if best < literal else (literal & high), expected)
                self.assertEqual(min(match, literal >> 32) << 32, expected)

    def test_resume_after_long_runs(self):
        rng = random.Random(8274)
        for w, c in ((1364, 3), (1365, 3), (1366, 3), (1024, 4)):
            # 1365 RGB pixels plus the filter byte fill one 4 KiB part.
            # Alternate literals, short repeats and spans well over 258.
            frames = []
            for period in (3, 4, 257, 258, 259):
                row = (rng.randbytes(113) + rng.randbytes(period)*(1 + w*c//period))[:w*c]
                frames.append((row*4 + rng.randbytes(w*c))*3)
            self.compare((w, 15, c), 1, frames + frames[:1], CARRY_DRIVERS)

    def test_worker_reuse(self):
        dims = 521, 513, 4
        noise = random.Random(8275).randbytes(521*513*4)
        for workers in (3, 8):
            frames = [patterned(521*4, lengths(513, workers), mask)
                      for mask in ((), (1, 2), (0, 1, 2))]
            self.compare(dims, workers, [noise, *frames, noise], CARRY_DRIVERS)

    def test_cycles_include_unresolved_samples(self):
        counts = symbol_counts(["a0 " + SYMBOLS[0], "b0 [unknown]", "fc [unknown]"])
        rows = [{"pass": i, "driver": d, "symbol": s, "samples": n,
                 "period": CYCLE_PERIOD, "frames": FRAMES}
                for i in (1, 2) for d in CARRY_DRIVERS for s, n in counts.items()]
        out = StringIO()
        with redirect_stdout(out):
            cycle_report(rows)
            self.assertEqual(out.getvalue().count("6 2 33.33%"), len(CARRY_DRIVERS))
            for invalid in (rows[1:], rows + rows[:1], [dict(rows[0], period=1)] + rows[1:]):
                with self.assertRaises(ValueError):
                    cycle_report(invalid)

    def test_rotation_and_identity(self):
        for trial in range(8):
            for driver in CARRY_DRIVERS:
                self.assertEqual(placement(driver, trial), placement("inplace-pool4", trial))
                self.assertEqual(command(driver), (driver, (2,)))
        rows = [dict(row, round=i, cpu_ns=200 if row["driver"] == "inplace-lead-fast" else 150)
                for i in range(1, 13) for row in fixtures(CARRY)]
        out = StringIO()
        with redirect_stdout(out):
            windows([rows], CARRY)
            self.assertEqual(out.getvalue().count("cpu_ns 1 -25.00%"), 3)
            with self.assertRaisesRegex(ValueError, "complete rotations"):
                windows([[row for row in rows if row["round"] < 12]], CARRY)
            for driver, _ in CARRY["carry"][3:]:
                for change in (dict(bytes=102), dict(output_sha256="different")):
                    with self.assertRaisesRegex(ValueError, "changed output"):
                        summarize([dict(r, **change) if r["driver"] == driver else r for r in rows])


if __name__ == "__main__":
    unittest.main()
