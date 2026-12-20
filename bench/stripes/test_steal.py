"""Exercise stripe ownership changes, late probes and comparison controls."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import random
import tempfile
import unittest

from cost_study import windows
from measure_team import STEAL, STEAL_SMT, STEAL_DRIVERS, assignment, command, placement
from series import invoke
from steal_study import owners, report
from team_report import summarize
from test_emission import ShiftOutput
from test_lanes import retry_frame
from test_shift import lengths, patterned
from test_team_report import fixtures


class Steal(ShiftOutput):
    def test_force_takeover_and_reuse(self):
        rng = random.Random(8459)
        with tempfile.TemporaryDirectory() as folder:
            batch = Path(folder) / "frames"
            for requested in range(1, 17):
                h = 3 if requested == 15 else 17 * requested + 1
                n = min(requested, h)
                dims = 91, h, 3 + n % 2
                size = dims[0]*dims[1]*dims[2]
                raw = rng.randbytes(size)
                batch.write_bytes(raw + bytes(size) + raw)
                fixed = invoke("stripes-plain8", dims, requested, batch, 3, 2, inplace=True)
                # Only the last lane (the caller) may touch these jobs.
                calls = invoke("stripes-steal", dims, requested, batch, 3, 312, inplace=True)
                for expected, result in zip(fixed, calls, strict=True):
                    self.assertTrue(result[0] == expected[0])
                    self.assertEqual(result[8::3], (n-1,)*n)
                self.assertTrue(calls[0][0] == calls[2][0])

    def test_dragged_boundaries_and_retries(self):
        for n in (1, 2, 3, 7, 8, 16):
            dims = 225, 513, 4
            frames = [patterned(225*4, lengths(513, n), active) for active in ((), (0,), (1, 2), (0, 1, 2))]
            self.compare(dims, n, frames + frames[::-1], STEAL_DRIVERS)
        dims, raw = retry_frame()
        self.compare(dims, 2, [raw, bytes(len(raw)), raw], STEAL_DRIVERS)

    def test_owner_accounting(self):
        self.assertEqual(owners("stripes-collect", tuple(range(8))), (0, 1))
        self.assertEqual(owners("stripes-assist", (7,)*8), (7, 8))
        self.assertEqual(owners("stripes-scan", (0, 0, 2, 3, 4, 5, 6, 7)), (1, 2))
        with self.assertRaisesRegex(ValueError, "non-caller"):
            owners("stripes-assist", (0,)*8)
        for bad in ((0,)*7, (8,)*8, (-1,)*8):
            with self.assertRaisesRegex(ValueError, "invalid owner"):
                owners("stripes-scan", bad)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            report([])

    def test_profiles_and_masks(self):
        for i, driver in enumerate(STEAL_DRIVERS):
            if i:
                self.assertEqual(command(driver), ("stripes-steal", (100*(i-1)+2,)))
            for trial in range(8):
                self.assertEqual(assignment(STEAL, driver, trial), placement("stripes-plain8", trial))
                self.assertEqual(assignment(STEAL_SMT, driver, trial), placement("stripes-plain8-smt2", trial))
        self.assertEqual(assignment(STEAL_SMT, "series-current", 1), (frozenset(range(16)),))

    def test_paired_reports_reject_changes(self):
        for study in (STEAL, STEAL_SMT):
            rows = [dict(r, round=i, cpu_ns=123, max_wait_ns=0)
                    for i in range(1, 13) for r in fixtures(study)]
            out = StringIO()
            with redirect_stdout(out):
                windows([rows], study)
                self.assertIn("inplace-plain8 inplace-scan p95_wait 0", out.getvalue())
                self.assertIn("inplace-collect inplace-assist ns 0", out.getvalue())
                skew = [dict(r, ns=200_000) if r["driver"] == "inplace-plain8" and r["position"] == 1
                        else r for r in rows]
                windows([skew], study)
                self.assertIn("inplace-plain8 inplace-assist all_mean_ns 1 -4.00%", out.getvalue())
                self.assertIn("inplace-plain8 inplace-assist p99_ns 1 -50.00%", out.getvalue())
                with self.assertRaisesRegex(ValueError, "changed output"):
                    summarize([dict(r, output_sha256="wrong") if r["driver"] == "inplace-scan" else r
                               for r in rows])


if __name__ == "__main__":
    unittest.main()
