"""Exercise all worker storage combinations including direct links and the smaller bit buffer."""
from contextlib import redirect_stdout
from io import StringIO
from itertools import product
import math
from pathlib import Path
import random
import tempfile
import unittest

from measure_team import LEAN, RESERVED, WORKER_BINARIES, WORKSPACE
from series import cpu_delta, invoke, run
from team_report import summarize
from test_lanes import retry_frame
from test_team_report import fixtures
from workspace_study import LEAN as LEAN_DRIVERS, VARIANTS, batches, report


class Accounting(unittest.TestCase):
    def test_cpu_delta(self):
        self.assertEqual(cpu_delta({"1": 8, "2": 4}, {"2": 11, "1": 12}), 11)
        for after in ({"1": 10}, {"1": 9, "3": 6}, {"1": 7, "2": 12}, {"1": 8, "2": 4}):
            with self.assertRaises(ValueError):
                cpu_delta({"1": 8, "2": 4}, after)

    def test_workspace_report(self):
        rows = [dict(r, cpu_ns=9_000_000 if not r["position"] else 2_000_000)
                for r in fixtures(WORKSPACE)]
        out = StringIO()
        with redirect_stdout(out):
            summarize(rows)
            self.assertIn("| inplace-workspace15 | 2.000 | 4096 |", out.getvalue())
            rows[-1]["output_sha256"] = "changed"
            with self.assertRaisesRegex(ValueError, "changed output"):
                summarize(rows)
            del rows[-1]["cpu_ns"]
            with self.assertRaisesRegex(ValueError, "missing CPU"):
                summarize(rows)

    def test_reserved_and_lean_keep_fixed_bytes(self):
        for matrix in (RESERVED, LEAN):
            rows = [dict(r, cpu_ns=10) for r in fixtures(matrix)]
            with redirect_stdout(StringIO()):
                summarize(rows)
                rows[-1]["bytes"] += 1
                with self.assertRaisesRegex(ValueError, "changed output"):
                    summarize(rows)

    def test_memory_report_rejects_incomplete_and_changed_frames(self):
        reference = [dict(policy="fixed", image="one", group="photos",
                          input_sha256="raw", output_sha256="png", bytes=90)]
        rows = [dict(reference[0], driver=driver, mask=mask, width=6, height=2, channels=3,
                     group=group, position=0, trial=1, peak_kib=3500)
                for driver, mask in VARIANTS for group in ("photos", "noise", "mixed")]
        with redirect_stdout(StringIO()):
            report(rows, reference)
            with self.assertRaisesRegex(ValueError, "incomplete trials"):
                report(rows[:-1], reference)
            with self.assertRaisesRegex(ValueError, "changed fixed"):
                report(rows, [dict(reference[0], bytes=12)])
            with self.assertRaisesRegex(ValueError, "duplicate"):
                report(rows + rows[:1], reference)
            rows[-1]["output_sha256"] = "different"
            with self.assertRaisesRegex(ValueError, "changed frame"):
                report(rows, reference)

    def test_long_sequences_and_cross_batch_identity(self):
        dims = 768, 512, 3
        frames = {group: [name for name, _ in batch] for group, _, batch in
                  batches({("photos", dims): [("a", b"a"), ("b", b"b")]}, extended=True)}
        self.assertEqual(frames["cycle"], ["a", "black", "noise0", "b", "black", "noise1"] * 2)
        self.assertEqual(frames["reverse"], frames["cycle"][::-1])
        reference = [dict(policy="fixed", image="one", group="photos",
                          input_sha256="raw", output_sha256="png", bytes=90)]
        rows = [dict(reference[0], driver=driver, mask=mask, width=6, height=2, channels=3,
                     group=group, position=0, trial=1, peak_kib=3500)
                for driver, mask in LEAN_DRIVERS for group in frames]
        with redirect_stdout(StringIO()):
            report(rows, reference, lean=True)
            with self.assertRaisesRegex(ValueError, "incomplete trials"):
                report([r for r in rows if r["group"] != "cycle"], reference, lean=True)
            with self.assertRaisesRegex(ValueError, "same pixels"):
                report([dict(r, bytes=91) if r["group"] == "noise" else r for r in rows],
                       reference, lean=True)

    def test_transition_latency_excludes_first_frame(self):
        reference = [dict(policy="fixed", image="one", group="photos",
                          input_sha256="raw", output_sha256="png", bytes=90)]
        rows = [dict(reference[0], driver=driver, mask=mask, width=6, height=2, channels=3,
                     group=group, position=i, trial=1, peak_kib=3500, ns=ns)
                for driver, mask in LEAN_DRIVERS
                for group in ("photos", "mixed", "noise", "cycle", "reverse")
                for i, ns in enumerate((90_000_000, 1_000_000, 3_000_000))]
        out = StringIO()
        with redirect_stdout(out):
            report(rows, reference, lean=True, timed=True)
            self.assertIn("stripes-lean 15 2.000 2.000 2.000 2.000 2.000", out.getvalue())
            with self.assertRaisesRegex(ValueError, "incomplete sequence"):
                report([r for r in rows if r["position"] != 1], reference, lean=True, timed=True)
            rows[-1]["ns"] = 0
            with self.assertRaisesRegex(ValueError, "missing frame time"):
                report(rows, reference, lean=True, timed=True)

    def test_trailer_required_and_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "batch"
            path.write_bytes(bytes(3))
            with self.assertRaisesRegex(ValueError, "trailing frame"):
                invoke("stripes-workspace", (1, 1, 3), 1, path, 1, 15, cpu=True, inplace=True)
            # A one-pixel encode can finish before schedstat advances.
            dims = 768, 512, 3
            raw = random.Random(412).randbytes(math.prod(dims))
            path.write_bytes(raw + bytes(len(raw)))
            with self.assertRaisesRegex(ValueError, "trailing frame changed"):
                invoke("stripes-workspace", dims, 1, path, 2, 15, cpu=True, inplace=True)

    def test_cpu_accounting_on_full_frames(self):
        dims = 768, 512, 3
        raw = random.Random(87).randbytes(math.prod(dims))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "batch"
            path.write_bytes(raw + bytes(len(raw)) + raw)
            for driver in WORKER_BINARIES:
                calls = invoke(driver, dims, 7, path, 3, 15, cpu=True, inplace=True)
                self.assertEqual(len(calls), 2)
                self.assertTrue(all(r[4] > 0 for r in calls))


class Workspace(unittest.TestCase):
    def test_retry_and_reuse(self):
        dims, raw = retry_frame()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "raw"
            # A short destination returns the workspace for the retry. Exercise
            # both that path and the next frame with very different input.
            path.write_bytes(raw + bytes(len(raw)) + raw)
            expected = invoke("stripes-guarded", dims, 2, path, 3, 0, inplace=True)
            for driver in WORKER_BINARIES:
                reused = invoke(driver, dims, 2, path, 3, 15, inplace=True)
                self.assertEqual([r[0] for r in reused], [r[0] for r in expected])

    def test_scalar_tails_after_link_wrap(self):
        # Width 1365 makes a 4096-byte filtered row. Test both sides
        # of that boundary and restart after a 16-bit wrap.
        with tempfile.TemporaryDirectory() as tmp:
            batch = Path(tmp) / "batch"
            for w, h, workers in [(1365, 17, 1), (1365, 55, 3), (1364, 55, 3), (1366, 55, 3)]:
                dims = w, h, 3
                n = math.prod(dims)
                rng = random.Random(97)
                pattern = rng.randbytes(32767)
                mixed = (pattern * (1 + n // len(pattern)))[:n]
                batch.write_bytes(mixed + bytes(n) + rng.randbytes(n) + mixed)
                expected = invoke("stripes-reserved", dims, workers, batch, 4, 15, inplace=True)
                for driver in ("stripes-direct", "stripes-lean"):
                    calls = invoke(driver, dims, workers, batch, 4, 15, inplace=True)
                    for actual, prior in zip(calls, expected, strict=True):
                        self.assertEqual(actual[0], prior[0])

    def test_restarting_all_buffers(self):
        rng = random.Random(837)
        with tempfile.TemporaryDirectory() as tmp:
            path, batch, image = (Path(tmp) / f for f in ("raw", "batch", "png"))
            for dims, workers in [((1, 1, 3), 7), ((32, 15, 4), 1),
                                  ((301, 175, 3), 3), ((513, 229, 4), 7)]:
                size = math.prod(dims)
                noise = rng.randbytes(size)
                frames = [noise, bytes(size), bytes(i % 239 for i in range(size)), noise]
                expected = []
                for raw in frames:
                    path.write_bytes(raw)
                    png = run.invoke("stripes-guarded", "encode", dims, workers, path, 0)[0]
                    rows = run.invoke("rattle-png", "filter", dims, 6, path)[0]
                    self.assertEqual(run.residuals(png, dims), rows)
                    image.write_bytes(png)
                    self.assertEqual(run.invoke("image-png", "decode", dims, 6, image)[0], raw)
                    expected.append(png)
                batch.write_bytes(b"".join(frames))
                for driver, mask in product(WORKER_BINARIES, range(16)):
                    with self.subTest(driver=driver, dims=dims, workers=workers, mask=mask):
                        calls = invoke(driver, dims, workers, batch, len(frames), mask, inplace=True)
                        self.assertEqual([r[0] for r in calls], expected)


if __name__ == "__main__":
    unittest.main()
