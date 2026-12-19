"""Check selective match pricing and equivalence of grouped cover checks."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import random
import tempfile
import unittest

from measure_team import RECOVERY, RECOVERY_DRIVERS, command, placement
from series import invoke, run
from shortening_study import RECOVERY_PATHS, SETS, check, mirror, report, use_quarter
from team_report import summarize
from test_shift import lengths, patterned
from test_team_report import fixtures


class Recovery(unittest.TestCase):
    def test_strict_thresholds(self):
        def choose(*values):
            return use_quarter(b"\x04" + b"".join(bytes([v]) + b"\x7f"*63 for v in values))

        self.assertFalse(choose())
        self.assertTrue(choose(253, 3))
        self.assertFalse(choose(253, 4))
        self.assertFalse(choose(0, 1))
        self.assertTrue(choose(0, 1, 1))
        self.assertTrue(choose(128, 1, 1, 1, 1, 1, 1))

    def test_mirror_pixels(self):
        for c in (3, 4):
            dims = 3, 2, c
            raw = bytes(range(6*c))
            frame = mirror(dims, raw)
            self.assertEqual(frame, b"".join(raw[i*c:(i+1)*c] for i in (2, 1, 0, 5, 4, 3)))
            self.assertEqual(mirror(dims, frame), raw)

    def test_mixed_stripe_choices(self):
        rng = random.Random(8244)
        with tempfile.TemporaryDirectory() as folder:
            for c in (3, 4):
                size = 512*64*c
                smooth = rng.randbytes(size).translate(bytes(i & 7 for i in range(256)))
                raw = (smooth + rng.randbytes(size) + smooth + bytes(size))*2
                result = check(Path(folder), (512, 512, c), raw, recovery=True)
                self.assertEqual(result[-1], "WSWS"*2)

    def test_changing_cuts_and_tails(self):
        with tempfile.TemporaryDirectory() as folder:
            raw, batch, png = (Path(folder)/s for s in ("raw", "batch", "png"))
            for dims in [(1, 1, 3), (1365, 63, 3), (1024, 193, 4), (389, 513, 4), (768, 512, 3)]:
                w, h, c = dims
                sizes = lengths(h, min(h, 8))
                frames = [patterned(w*c, sizes, active) for active in [(1, 2), (), (0, 1, 2), (1, 2)]]
                frames.insert(2, random.Random(8245).randbytes(w*h*c))
                batch.write_bytes(b"".join(frames))
                for exe in ("stripes-shift4", "stripes-rebate"):
                    reference = "stripes-shift" if exe == "stripes-shift4" else exe
                    calls = invoke(exe, dims, 8, batch, len(frames), 2, inplace=True)
                    for frame, (actual, *_) in zip(frames, calls, strict=True):
                        raw.write_bytes(frame)
                        self.assertTrue(actual == run.invoke(reference, "encode", dims, 8, raw, 2)[0])
                        png.write_bytes(actual)
                        self.assertTrue(frame == run.invoke("image-png", "decode", dims, 6, png)[0])

    def test_controls(self):
        for i in range(8):
            for driver in RECOVERY_DRIVERS:
                self.assertEqual(placement(driver, i), placement("inplace-pool4", i))
                self.assertEqual(command(driver)[1], (2,))
        rows = [dict(r, cpu_ns=1100) for r in fixtures(RECOVERY)]
        with redirect_stdout(StringIO()):
            summarize(rows)
            for row in rows:
                if row["driver"] == "inplace-shift4":
                    row["output_sha256"] += "different"
            with self.assertRaisesRegex(ValueError, "changed output"):
                summarize(rows)

    def test_decision_controls(self):
        paths = (*RECOVERY_PATHS, "undiscounted")
        rows = [dict(group="photos", image="x", set=label, original=100, choices="W"*8,
                     **dict.fromkeys(paths, 101), **{d+"_sha256": "ok" for d in paths})
                for label in (*SETS, "mirrored")]
        with redirect_stdout(StringIO()):
            report(rows, recovery=True)
            for last in ([], [dict(rows[-1], quarter_sha256="bad")], [dict(rows[-1], shift4=100)],
                         [dict(rows[-1], undiscounted_sha256="bad")]):
                with self.assertRaises(ValueError):
                    report(rows[:-1] + last, recovery=True)


if __name__ == "__main__":
    unittest.main()
