"""Exercise the two completion protocols after the lean and handoff builds."""
from contextlib import redirect_stdout
from io import StringIO
import math
import os
from pathlib import Path
import random
import tempfile
import unittest

from handoff_study import report, slowest
from measure_team import HANDOFF, PHOTOS, PLACED, PLACEMENT, placement
from series import invoke
from team_report import summarize
from test_team_report import fixtures
from test_lanes import retry_frame


class Reports(unittest.TestCase):
    def test_placement_rotation(self):
        for protocol in ("barrier", "handoff"):
            prefix = "inplace-" + protocol
            self.assertIsNone(placement(prefix + "-free", 0))
            for layout in ("local", "split"):
                cores = [placement(prefix + "-" + layout, i) for i in range(16)]
                for i, assigned in enumerate(cores):
                    self.assertEqual(assigned[0], i)
                    self.assertEqual(len(set(assigned)), 7)
                    self.assertEqual(len({cpu // 8 for cpu in assigned}), 1 if layout == "local" else 2)
                for column in zip(*cores):
                    self.assertEqual(sorted(column), list(range(16)))

    def test_all_layouts_keep_lean_bytes(self):
        with redirect_stdout(StringIO()):
            for matrix in (HANDOFF, PLACEMENT):
                rows = [dict(r, cpu_ns=100) for r in fixtures(matrix)]
                summarize(rows)
                rows[-1]["output_sha256"] = "different"
                with self.assertRaisesRegex(ValueError, "changed output"):
                    summarize(rows)

    def test_slowest_by_median_ignores_outlier_and_ties(self):
        self.assertEqual(slowest([(1, 3), (2, 3), (99, 3)]), 1)
        self.assertIsNone(slowest([(1, 2), (2, 1)]))

    def test_trace_completeness_and_units(self):
        work = {f"work{i}": 1000 for i in range(7)}
        lag = {f"lag{i}": 1000 * i for i in range(7)}
        rows = [dict(driver=driver, round=1, image=name, ns=9000, setup=1000, collected=8000,
                     input_sha256=name, output_sha256=name, **work, **lag)
                for driver, _ in PLACED for name in PHOTOS]
        out = StringIO()
        with redirect_stdout(out):
            report(rows)
            self.assertIn("inplace-handoff-free 1.0 1.0 1.0 3.0 0.0 1.0 9.0", out.getvalue())
            for bad in (rows[1:], rows + rows[:1], rows[:-1] + [dict(rows[-1], collected=100)],
                        rows[:-1] + [dict(rows[-1], output_sha256="changed")]):
                with self.assertRaises(ValueError):
                    report(bad)


class Handoff(unittest.TestCase):
    def test_order_and_restarts(self):
        rng = random.Random(845)
        dims, retry = retry_frame()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "frames"
            for shape, n, count in [((1, 1, 3), 7, 1), ((7, 5, 4), 16, 121),
                                    (dims, 2, 9), ((129, 177, 4), 7, 16),
                                    ((512, 512, 3), 16, 7)]:
                size = math.prod(shape)
                frames = [rng.randbytes(size) for _ in range(count)]
                if shape == dims:
                    frames[1:4] = [retry, bytes(size), retry]
                path.write_bytes(b"".join(frames))
                baseline = invoke("stripes-lean", shape, n, path, count, 15, inplace=True)
                for code in (0, 1, 10, 11):
                    with self.subTest(shape=shape, n=n, code=code):
                        calls = invoke("stripes-handoff", shape, n, path, count, code, inplace=True)
                        for prior, call in zip(baseline, calls, strict=True):
                            self.assertEqual(prior[0], call[0])
                            if code >= 10:
                                self.assertEqual(len(call), 6 + 2 * min(shape[1], n))
                                self.assertTrue(0 <= call[4] <= call[5] <= call[1])
                                self.assertTrue(all(0 <= t <= call[1] for t in call[6:]))

    def test_child_affinity_only(self):
        before = os.sched_getaffinity(0)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "frames"
            path.write_bytes(bytes(3 * 3 * 4))
            for cores in ((min(before),) * 2, (min(before),), (max(before) + 1, min(before))):
                with self.assertRaises(ValueError):
                    invoke("stripes-handoff", (1, 3, 3), 2, path, 4, 1, inplace=True, cores=cores)
            n = min(3, len(before))
            calls = invoke("stripes-handoff", (1, 3, 3), n, path, 4, 1,
                           inplace=True, cores=sorted(before)[:n])
            self.assertEqual(len(calls), 4)
            self.assertEqual(before, os.sched_getaffinity(0))


if __name__ == "__main__":
    unittest.main()
