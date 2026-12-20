"""Check the Plain 8 affinity experiment without relying on host topology."""
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cost_study import windows
from measure_team import SIBLINGS, SIBLING_MASKS, assignment, check_siblings, command, placement
from team_report import summarize
from test_team_report import fixtures


class Siblings(unittest.TestCase):
    def test_expected_topology(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            for cpu in range(32):
                core = cpu % 16
                siblings = root / f"cpu{cpu}/topology/thread_siblings_list"
                cache = root / f"cpu{cpu}/cache/index3/shared_cpu_list"
                siblings.parent.mkdir(parents=True)
                cache.parent.mkdir(parents=True)
                siblings.write_text(f"{core},{core+16}\n")
                cache.write_text("0-7,16-23\n" if core < 8 else "8-15,24-31\n")
            check_siblings(range(32), root)
            with self.assertRaisesRegex(ValueError, "taskset"):
                check_siblings(range(16), root)
            cache.write_text("0-31")
            with self.assertRaisesRegex(ValueError, "CPU 31"):
                check_siblings(range(32), root)
            cache.write_text("8-15,24-31")
            siblings.write_text("15,30")
            with self.assertRaisesRegex(ValueError, "CPU 31"):
                check_siblings(range(32), root)

    def test_rotate_same_physical_sets(self):
        for name, (width, smt) in SIBLING_MASKS.items():
            self.assertEqual(command(name), ("stripes-plain8", (2,)))
            masks = [placement(name, trial) for trial in range(24)]
            for i, assignments in enumerate(masks):
                self.assertEqual(len(assignments), 8)
                self.assertEqual(set(Counter(assignments).values()), {width // 2})
                self.assertEqual(set.union(*map(set, assignments)), set(range(32 if smt else 16)))
                for worker, mask in enumerate(assignments):
                    start = (worker+i) % 8 * 2 // width * width
                    physical = set(range(start, start+width))
                    self.assertEqual(mask, physical | ({v+16 for v in physical} if smt else set()))
                    self.assertEqual(len({(v % 16) // 8 for v in mask}), 1)
                if name == "stripes-plain8":
                    self.assertEqual(assignments, placement("inplace-singlewrite", i))
            for worker in range(8):
                self.assertEqual(set(Counter(row[worker] for row in masks).values()), {24*width//16})

    def test_offset_changes_only_parallel_placement(self):
        for trial in range(24):
            for driver, n in SIBLINGS["siblings"]:
                for offset in range(8):
                    expected = (frozenset(range(16)),) if n == 1 else placement(driver, trial+offset)
                    self.assertEqual(assignment(SIBLINGS, driver, trial, offset), expected)
        with self.assertRaisesRegex(ValueError, "sibling study"):
            assignment({}, "inplace-plain8", 0, 1)

    def test_tail_excludes_warmup_and_uses_nearest_rank(self):
        rows = [dict(r, round=i, cpu_ns=1000) for i in range(1, 6) for r in fixtures(SIBLINGS)]
        # Among 120 timed calls the 119th sorted latency determines P99.
        # Each build also has five 99 ms warmups, all excluded.
        for row in rows:
            if row["round"] == 1 and row["position"] in (1, 2, 3):
                row["ns"] = {1: 2_000_000, 2: 4_000_000, 3: 7_000_000}[row["position"]]
        out = StringIO()
        with redirect_stdout(out):
            summarize(rows)
        self.assertEqual(out.getvalue().count("| 4.000 | 2 | 1 | 120 |"), 6)
        self.assertIn("| inplace-plain8 | 0.206 | 5.26× |", out.getvalue())

    def test_output_and_rotations(self):
        costs = dict(zip(SIBLING_MASKS, (200, 150, 160, 120), strict=True))
        rows = [dict(r, round=i, cpu_ns=costs.get(r["driver"].replace("inplace-", "stripes-"), 999))
                for i in range(1, 13) for r in fixtures(SIBLINGS)]
        out = StringIO()
        with redirect_stdout(out):
            windows([rows], SIBLINGS)
            self.assertIn("inplace-plain8 inplace-plain8-smt4 cpu_ns 1 -20.00%", out.getvalue())
            self.assertIn("inplace-plain8-pair inplace-plain8-smt2 cpu_ns 1 -20.00%", out.getvalue())
            self.assertIn("inplace-plain8-smt4 inplace-plain8-smt2 cpu_ns 1 -25.00%", out.getvalue())
            self.assertNotIn("p95_wait", out.getvalue())
            waits = [dict(r, max_wait_ns=9_000_000 if not r["position"] else
                          (1000 if r["driver"] == "inplace-plain8-smt2" else 0)) for r in rows]
            windows([waits], SIBLINGS)
            self.assertIn("inplace-plain8-pair inplace-plain8-smt2 p95_wait 0 +1.00", out.getvalue())
            del waits[1]["max_wait_ns"]
            with self.assertRaisesRegex(ValueError, "run queue"):
                windows([waits], SIBLINGS)
            with self.assertRaisesRegex(ValueError, "complete rotations"):
                windows([[r for r in rows if r["round"] < 12]], SIBLINGS)
            for driver, _ in SIBLINGS["siblings"][3:]:
                with self.assertRaisesRegex(ValueError, "changed output"):
                    summarize([dict(r, output_sha256="changed") if r["driver"] == driver else r
                               for r in rows])


if __name__ == "__main__":
    unittest.main()
