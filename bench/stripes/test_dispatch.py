"""Exercise every team size and cross-check grouped starts against Shift 8."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import random
import tempfile
import unittest

from measure_team import DISPATCH, DISPATCH_CODES, command
from series import invoke
from team_report import summarize
from test_shift import lengths, patterned
from test_team_report import fixtures


class Dispatch(unittest.TestCase):
    def test_group_reuse(self):
        rng = random.Random(8210)
        with tempfile.TemporaryDirectory() as folder:
            batch = Path(folder) / "batch"
            for workers in range(1, 17):
                # Odd heights, uneven groups, singletons and repeated slot reuse.
                h = 2 * workers + 1
                dims = 19, h, 4
                count = 121 if workers == 8 else 5
                batch.write_bytes(rng.randbytes(19*h*4*count))
                expected = invoke("stripes-shift", dims, workers, batch, count, 2, inplace=True)
                for groups in (1, 2, 4, 7, 16):
                    calls = invoke("stripes-dispatch", dims, workers, batch, count,
                                   100*groups + 2, inplace=True)
                    self.assertEqual([c[0] for c in calls], [c[0] for c in expected], (workers, groups))

    def test_trace_and_change_of_cut(self):
        with tempfile.TemporaryDirectory() as folder:
            batch = Path(folder) / "batch"
            for dims, workers in [((512, 513, 3), 8), ((9, 3, 4), 16)]:
                w, h, c = dims
                n = min(h, workers)
                active = patterned(w*c, lengths(h, n), (1, 2))
                batch.write_bytes(active + bytes(w*h*c) + active)
                ref = invoke("stripes-shift", dims, workers, batch, 3, 2, inplace=True)
                for name in DISPATCH_CODES:
                    driver, (mode,) = command(name)
                    calls = invoke(driver, dims, workers, batch, 3, mode+10, inplace=True)
                    for a, b in zip(calls, ref, strict=True):
                        self.assertTrue(a[0] == b[0])
                        self.assertEqual(len(a), 6 + 2*n)
                        self.assertLessEqual(a[4], a[5])
                        self.assertLessEqual(a[5], a[1])

    def test_identical_png_required_across_group_counts(self):
        rows = [dict(r, cpu_ns=1000) for r in fixtures(DISPATCH)]
        with redirect_stdout(StringIO()):
            summarize(rows)
            for row in rows:
                if row["driver"] == "inplace-split2":
                    row["output_sha256"] += "x"
            with self.assertRaisesRegex(ValueError, "changed output"):
                summarize(rows)


if __name__ == "__main__":
    unittest.main()
