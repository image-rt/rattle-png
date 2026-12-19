"""Exercise every team size and cross-check grouped starts against Shift 8."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import os
import random
import tempfile
import unittest

from index_study import SCHEDULES, report
from measure_team import DISPATCH, DISPATCH_CODES, POOLS, POOL_WIDTHS, command, placement
from series import invoke, max_wait
from team_report import p95, summarize
from test_shift import lengths, patterned
from test_team_report import fixtures


class Dispatch(unittest.TestCase):
    def test_pool_rotation(self):
        for name, width in POOL_WIDTHS.items():
            self.assertEqual(command(name), command("stripes-shift8"))
            layouts = [placement(name.replace("stripes-", "inplace-"), i) for i in range(8)]
            for masks in layouts:
                self.assertEqual(len(masks), 8)
                self.assertEqual(set.union(set(), *masks), set(range(16)))
                for mask in masks:
                    self.assertEqual(len(mask), width)
                    self.assertEqual(masks.count(mask), width//2)
                    self.assertEqual(min(mask)//8, max(mask)//8)
            for masks in zip(*layouts):
                self.assertEqual(len(set(masks)), 16//width)

    def test_pool_scope(self):
        before = os.sched_getaffinity(0)
        with tempfile.TemporaryDirectory() as folder:
            batch = Path(folder) / "batch"
            batch.write_bytes(bytes(12))
            for mask in (frozenset(), frozenset([max(before)+1])):
                with self.assertRaises(ValueError):
                    invoke("stripes-shift", (1, 2, 3), 2, batch, 2, 2, inplace=True, cores=(mask, mask))
            pool = frozenset(sorted(before)[:2])
            calls = invoke("stripes-shift", (1, 2, 3), 2, batch, 2, 2, inplace=True, cores=(pool, pool))
            self.assertEqual(calls[0][0], calls[1][0])
        self.assertEqual(os.sched_getaffinity(0), before)

    def test_run_queue_delay(self):
        self.assertEqual(max_wait({"a": 30, "b": 2}, {"b": 12, "a": 31}), 10)
        self.assertEqual(max_wait({"a": 4}, {"a": 4}), 0)
        for after in ({"b": 5}, {"a": 3}, {}):
            with self.assertRaises(ValueError):
                max_wait({"a": 4}, after)
        with tempfile.TemporaryDirectory() as folder:
            batch = Path(folder) / "batch"
            batch.write_bytes(bytes(18))
            calls = invoke("stripes-shift", (1, 2, 3), 2, batch, 3, 2, inplace=True, cpu=True, waits=True)
            self.assertEqual(len(calls), 2)
            for _, _, _, _, runtime, wait in calls:
                self.assertGreater(runtime, 0)
                self.assertGreaterEqual(wait, 0)

    def test_delay_report_requires_complete_samples(self):
        self.assertEqual(p95(reversed(range(1, 21))), 19)
        rows = [dict(r, cpu_ns=1000, max_wait_ns=7_000_000 if r["position"] else 99_000_000)
                for r in fixtures(POOLS)]
        out = StringIO()
        with redirect_stdout(out):
            summarize(rows)
            self.assertEqual(out.getvalue().count("| 7.000 | 7.000 |"), 6)
            for invalid in (dict(rows[-1], max_wait_ns=-1), {k: v for k, v in rows[-1].items() if k != "max_wait_ns"}):
                with self.assertRaisesRegex(ValueError, "run queue"):
                    summarize(rows[:-1] + [invalid])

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

    def test_stress_report_checks_all_schedules(self):
        ref = dict(group="photos", image="sample", input_sha256="a", output_sha256="png",
                   policy="fixed", original=100, bytes=100)
        variants = [(d, 8) for d in ("stripes-shift8", *SCHEDULES)]
        rows = [dict(ref, group=g, shape="9x8x3", position=0, driver=d, workers=n, peak_kib=8000)
                for d, n in variants for g in ("photos", "cycle", "reverse", "mixed", "noise", "portrait")]
        with redirect_stdout(StringIO()):
            report(rows, [ref], variants)
            for driver in SCHEDULES:
                changed = [dict(row, bytes=101) if row["driver"] == driver else row for row in rows]
                with self.assertRaisesRegex(ValueError, "changed PNG"):
                    report(changed, [ref], variants)

    def test_identical_png_required_across_schedules(self):
        for matrix in (DISPATCH, POOLS):
            rows = [dict(r, cpu_ns=1000) for r in fixtures(matrix)]
            with redirect_stdout(StringIO()):
                summarize(rows)
                for row in rows:
                    if row["driver"].endswith("2"):
                        row["output_sha256"] += "x"
                with self.assertRaisesRegex(ValueError, "changed output"):
                    summarize(rows)


if __name__ == "__main__":
    unittest.main()
