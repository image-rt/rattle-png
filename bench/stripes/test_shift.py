"""Check the one-sided stripe transfer, including reuse after a different cut."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import random
import tempfile
import unittest

from key_study import parts
from measure_team import SHIFTS, command
from series import invoke, run
from shift_study import repeated, report, should_move
from team_report import summarize
from test_team_report import fixtures


def lengths(h, n):
    if n == 1:
        return [h]
    left = n // 2
    cut = h * left // n
    return lengths(cut, left) + lengths(h - cut, n - left)


def patterned(pitch, sizes, active):
    # Each active row changes by two in one out of four channels/bytes.
    out = bytearray()
    for i, height in enumerate(sizes):
        for y in range(height):
            line = bytearray(pitch)
            if i in active:
                line[::4] = bytes([2 * (y % 100)]) * len(line[::4])
            out.extend(line)
    return bytes(out)


class Shift(unittest.TestCase):
    def test_repeated_rows_and_inactive_neighbor(self):
        dims = 512, 512, 3
        pitch = 1536
        raw = random.Random(121).randbytes(512*pitch)
        frame = repeated(dims, raw)
        self.assertEqual(frame[:64*pitch], raw[:pitch]*64)
        self.assertEqual(frame[64*pitch:68*pitch], raw[64*pitch:65*pitch]*4)
        self.assertEqual(frame[192*pitch:], raw[192*pitch:])
        self.assertTrue(should_move(pitch, frame))
        self.assertFalse(should_move(pitch, bytes(128*pitch)+frame[128*pitch:]))
        with self.assertRaisesRegex(ValueError, "eight full stripes"):
            repeated((512, 511, 3), raw)

    def test_repeated_report_checks_pairs_and_unmoved_output(self):
        rows = [dict(group="group", image="a", limit=n, shift=0, original=100, bytes=101,
                     input_sha256="raw", output_sha256="output") for n in (0, 8, 12, 16)]
        with redirect_stdout(StringIO()):
            report(rows)
            for invalid in (rows[1:], rows + rows[:1], rows[:-1] + [dict(rows[-1], shift=16)],
                            rows[:-1] + [dict(rows[-1], bytes=102)]):
                with self.assertRaises(ValueError):
                    report(invalid)

    def test_transfers_and_reuse(self):
        rng = random.Random(299)
        with tempfile.TemporaryDirectory() as folder:
            raw, batch, png = (Path(folder)/s for s in ("raw", "batch", "png"))
            for w, h, c, workers in [(768, 512, 3, 8), (389, 513, 4, 8), (600, 161, 3, 8),
                                     (360, 77, 4, 3), (512, 128, 4, 2), (3, 7, 3, 8)]:
                dims = w, h, c
                pitch, n = w*c, min(h, workers)
                sizes = lengths(h, n)
                active = patterned(pitch, sizes, (1, 2))
                frames = [active, patterned(pitch, sizes, (1,)), patterned(pitch, sizes, (0, 1, 2)),
                          rng.randbytes(h*pitch), bytes(h*pitch), active]
                batch.write_bytes(b"".join(frames))
                for rows in (8, 12, 16):
                    exe, (code,) = command(f"stripes-shift{rows}")
                    calls = invoke(exe, dims, workers, batch, len(frames), code, inplace=True)
                    for source, (actual, *_) in zip(frames, calls, strict=True):
                        raw.write_bytes(source)
                        reference = run.invoke(exe, "encode", dims, workers, raw, code)[0]
                        self.assertTrue(actual == reference, (dims, rows))
                        png.write_bytes(actual)
                        self.assertTrue(run.invoke("image-png", "decode", dims, 6, png)[0] == source)
                        expected = sizes.copy()
                        limit = h//n - (4096 + pitch)//(pitch + 1) - 1
                        if n >= 3 and limit > 0 and source == active:
                            shift = min(rows, h//n//4, limit)
                            expected[0] += shift
                            expected[1] -= shift - shift//2
                            expected[2] -= shift//2
                        self.assertEqual([len(data)//(pitch+1) for _, data in parts(actual, dims)], expected)
                        if sizes == expected:
                            self.assertTrue(actual == run.invoke("stripes-narrow", "encode", dims, workers, raw, 1)[0])

    def test_photo_goals_use_medians_before_rounding(self):
        rows = [dict(r, cpu_ns=1000, ns=1_300_000 if r["threads"] == 1 else
                     (108_334 if r["image"] == "kodim20" else 100_000)) for r in fixtures(SHIFTS)]
        result = StringIO()
        with redirect_stdout(result):
            summarize(rows)
        self.assertEqual(result.getvalue().count("| 24 | 23 |"), 4)
        self.assertEqual(result.getvalue().count("| kodim20 | 11.99993× | 23 |"), 4)

    def test_timing_pairs_only_matching_policies(self):
        rows = [dict(r, cpu_ns=1100, output_sha256=r["output_sha256"] +
                     (r["driver"] if r["threads"] > 1 else "")) for r in fixtures(SHIFTS)]
        with redirect_stdout(StringIO()):
            summarize(rows)
            rows[-1]["output_sha256"] = "changed"
            with self.assertRaisesRegex(ValueError, "changed output"):
                summarize(rows)


if __name__ == "__main__":
    unittest.main()
