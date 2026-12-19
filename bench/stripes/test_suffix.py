"""Check the --suffix drivers against handoff and the independent PNG decoder."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import random
import tempfile
import unittest

from cost_study import EVENTS, FRAMES, SUFFIX_DRIVERS, report, windows
from measure_team import SUFFIX, binary, command
from series import invoke, run
from test_lanes import retry_frame
from test_team_report import fixtures


class CompareFrames:
    """Compare all encoders with handoff and decode the matching PNG once."""

    def compare(self, dims, workers, frames):
        with tempfile.TemporaryDirectory() as tmp:
            batch, png = Path(tmp) / "batch", Path(tmp) / "out.png"
            batch.write_bytes(b"".join(frames))
            expected = None
            for driver in self.drivers:
                calls = invoke(driver, dims, workers, batch, len(frames), 1, inplace=True)
                for i, ((actual, *_), raw) in enumerate(zip(calls, frames, strict=True)):
                    if expected is None:
                        png.write_bytes(actual)
                        self.assertEqual(run.invoke("image-png", "decode", dims, 6, png)[0], raw)
                    else:
                        self.assertTrue(actual == expected[i], (dims, workers, driver, i))
                if expected is None:
                    expected = [r[0] for r in calls]


class Suffix(CompareFrames, unittest.TestCase):
    drivers = SUFFIX_DRIVERS

    def test_matches_across_parts_and_cover_lanes(self):
        # On a single row Paeth predicts the previous pixel. Construct
        # prescribed residuals around planner boundaries and invert them.
        rng = random.Random(317)
        for channels in (3, 4):
            frames = []
            for offset in range(8):
                row = bytearray(rng.randrange(8) for _ in range(16384 * channels))
                for k, size in enumerate((3, 4, 7, 8, 15, 16, 239, 240, 257, 258, 519), 1):
                    start = 4096 * k - 1 - size // 2 + offset
                    row[start:start + size] = row[start - 1024:start - 1024 + size]
                for i in range(channels, len(row)):
                    row[i] = (row[i] + row[i - channels]) & 255
                frames.append(bytes(row))
            self.compare((16384, 1, channels), 1, frames)

    def test_retry_and_parallel_reuse(self):
        dims, raw = retry_frame()
        self.compare(dims, 2, [raw, bytes(len(raw)), raw])
        self.compare((513, 334, 4), 7, [random.Random(i).randbytes(513 * 334 * 4) for i in range(3)])

    def test_rotation_and_byte_identity(self):
        for (name, _), driver in zip(SUFFIX["suffix"][2:], SUFFIX_DRIVERS, strict=True):
            self.assertEqual(command(binary(name)), (driver, (1,)))
        rows = [dict(r, round=i, cpu_ns=1100) for i in range(1, 17) for r in fixtures(SUFFIX)]
        out = StringIO()
        with redirect_stdout(out):
            windows([rows], SUFFIX)
            with self.assertRaisesRegex(ValueError, "complete rotations"):
                windows([[r for r in rows if r["round"] < 16]], SUFFIX)
            rows[-1]["output_sha256"] = "bad"
            with self.assertRaisesRegex(ValueError, "changed output"):
                windows([rows], SUFFIX)
        self.assertIn("inplace-guards cpu_ns 0 +0.00%", out.getvalue())

    def test_counters_require_every_suffix_driver(self):
        rows = [dict(driver=d, round=1, frames=FRAMES, **dict.fromkeys(EVENTS, FRAMES))
                for d in SUFFIX_DRIVERS]
        with redirect_stdout(StringIO()):
            report(rows, SUFFIX_DRIVERS)
            with self.assertRaisesRegex(ValueError, "incomplete"):
                report(rows[:-1], SUFFIX_DRIVERS)


if __name__ == "__main__":
    unittest.main()
