"""Exercise literal runs and suffix costs after building the three --cost drivers."""
from contextlib import redirect_stdout
from io import StringIO
import math
from pathlib import Path
import random
import tempfile
import unittest

from cost_study import DRIVERS, EVENTS, FRAMES, MEMORY_OPS, counters, report, windows
from measure_team import COST, COST_BINARIES, binary, command
from series import invoke, run
from team_report import summarize
from test_lanes import retry_frame
from test_team_report import fixtures


class Counters(unittest.TestCase):
    def test_perf_stat_requires_one_user_counter_per_event(self):
        lines = [f"{i+1},,{event}:u,12345,100.00,," for i, event in enumerate(EVENTS)]
        self.assertEqual(counters(lines[::-1]), [1, 2, 3, 4])
        for invalid in (lines[1:], lines * 2, [lines[0].replace("100.00", "30.00"), *lines[1:]],
                        [lines[0].replace(":u", ""), *lines[1:]]):
            with self.assertRaises(ValueError):
                counters(invalid)

    def test_memory_dispatch_events(self):
        values = (17, 7, 3, 27)
        lines = [f"{n},,{event}:u,123,100.00,," for event, n in zip(MEMORY_OPS, values, strict=True)]
        self.assertEqual(counters(lines[::-1], MEMORY_OPS), list(values))
        with self.assertRaises(ValueError):
            counters(lines, EVENTS)
        rows = [dict(driver=d, round=1, frames=FRAMES,
                     **{key: n*FRAMES for key, n in zip(MEMORY_OPS, values, strict=True)}) for d in DRIVERS]
        out = StringIO()
        with redirect_stdout(out):
            report(rows, DRIVERS, MEMORY_OPS)
            self.assertEqual(out.getvalue().count("17 7 3 27"), len(DRIVERS))
            with self.assertRaises(ValueError):
                report(rows[:-1], DRIVERS, MEMORY_OPS)

    def test_rotations_use_handoff_and_exclude_priming(self):
        rows = [dict(r, round=i, cpu_ns=1500,
                     ns=500_000 if r["driver"] == "inplace-batch" and r["position"] else r["ns"])
                for i in range(1, 13) for r in fixtures(COST)]
        out = StringIO()
        with redirect_stdout(out):
            windows([rows, rows])
            with self.assertRaisesRegex(ValueError, "complete rotations"):
                windows([[r for r in rows if r["round"] < 12]])
            with self.assertRaisesRegex(ValueError, "incomplete batch"):
                windows([rows[:-1]])
        self.assertIn("inplace-batch ns 2 -50.00%", out.getvalue())
        self.assertIn("inplace-batch p95_ns 2 -50.00%", out.getvalue())
        self.assertIn("inplace-batch cpu_ns 0 +0.00%", out.getvalue())

    def test_report_checks_samples_and_normalizes_counts(self):
        rows = [dict(driver=d, round=i, frames=FRAMES, **dict.fromkeys(EVENTS, i * FRAMES * 10))
                for i in (1, 2) for d in DRIVERS]
        out = StringIO()
        with redirect_stdout(out):
            report(rows)
            for broken in (rows[:-1], rows * 2, [dict(rows[0], frames=1), *rows[1:]]):
                with self.assertRaises(ValueError):
                    report(broken)
        self.assertIn("stripes-batch 15 15 15 15", out.getvalue())


class Cost(unittest.TestCase):
    def compare(self, dims, workers, frames):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "frames"
            png = Path(tmp) / "out.png"
            path.write_bytes(b"".join(frames))
            expected = None
            for exe in ("stripes-handoff", *COST_BINARIES):
                calls = invoke(exe, dims, workers, path, len(frames), 1, inplace=True)
                encoded = [r[0] for r in calls]
                if expected is None:
                    expected = encoded
                    for image, raw in zip(encoded, frames, strict=True):
                        png.write_bytes(image)
                        self.assertEqual(run.invoke("image-png", "decode", dims, 6, png)[0], raw)
                else:
                    for i, (actual, ref) in enumerate(zip(encoded, expected, strict=True)):
                        self.assertTrue(actual == ref, (exe, dims, workers, i))

    def test_part_boundaries_and_tails(self):
        rng = random.Random(271)
        # Filtered RGB rows straddle 4096 bytes. Exercise all four tail
        # residues as well as the long-match and no-match paths.
        for w, h, c, workers in [(1, 1, 4, 7), (1364, 17, 3, 1), (1365, 17, 3, 1),
                                  (1366, 17, 3, 1), (513, 334, 4, 7), (768, 512, 3, 7)]:
            dims = w, h, c
            noise = rng.randbytes(math.prod(dims))
            mixed = noise.translate(bytes(i & 15 for i in range(256)))
            self.compare(dims, workers, [noise, mixed, bytes(len(noise)), mixed])

    def test_retry(self):
        dims, raw = retry_frame()
        self.compare(dims, 2, [raw, bytes(len(raw)), raw])

    def test_measurement_requires_handoff_and_identical_bytes(self):
        for driver, _ in COST["cost"][2:]:
            name = binary(driver)
            exe = "stripes-handoff" if driver.endswith("-free") else name
            self.assertEqual(command(name), (exe, (1,)))
        rows = [dict(r, cpu_ns=1500) for r in fixtures(COST)]
        with redirect_stdout(StringIO()):
            summarize(rows)
            with self.assertRaisesRegex(ValueError, "missing CPU"):
                summarize(fixtures(COST))
            with self.assertRaisesRegex(ValueError, "changed output"):
                summarize(dict(r, output_sha256="bad") if r["driver"] == "inplace-handoff-free"
                          else r for r in rows)


if __name__ == "__main__":
    unittest.main()
