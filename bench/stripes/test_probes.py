"""Compare planned match validation with the stable encoder on the same pixels."""
from contextlib import redirect_stdout
from io import StringIO
import random
import unittest

from cost_study import windows
from index_study import PROBES as INDEX_PROBES, report
from measure_team import PROBES, PROBE_BINARIES
from team_report import summarize
from test_lanes import retry_frame
from test_suffix import CompareFrames
from test_team_report import fixtures


class Probes(CompareFrames, unittest.TestCase):
    drivers = PROBE_BINARIES

    def test_prefix_and_window_boundaries(self):
        # Invert the first-row Paeth prediction so the planned input has
        # copies spanning the initial window, probe and block boundaries.
        rng = random.Random(191)
        for channels in (3, 4):
            size = 16384 * channels
            frames = []
            for delta in (-1, 0, 1):
                row = bytearray(rng.randbytes(size))
                for j, length in enumerate((7, 8, 9, 15, 16, 17, 31, 32, 33, 257, 258, 259), 1):
                    end = min(4096 * j + delta - 1, size)
                    row[end-length:end] = row[end-length-1024:end-1024]
                for i in range(channels, size):
                    row[i] = (row[i] + row[i-channels]) % 256
                frames.append(bytes(row))
            self.compare((16384, 1, channels), 1, frames)

    def test_tails_and_overlapping_matches(self):
        for channels in (3, 4):
            for length in (7, 8, 9, 16, 32, 258):
                width = 12000 + length
                # Repeated residuals force overlapping copies.
                pixels = bytes(i % 17 for i in range(width * channels))
                self.compare((width, 1, channels), 1, [pixels, bytes(len(pixels)), pixels])
        dims, raw = retry_frame()
        self.compare(dims, 2, [raw, bytes(len(raw)), raw])

    def test_near_miss_is_visible_in_report(self):
        out = StringIO()
        rows = [dict(r, cpu_ns=1000, ns=1_199_999 if r["threads"] == 1 else 100_000)
                for r in fixtures(PROBES)]
        with redirect_stdout(out):
            summarize(rows)
        self.assertIn("11.99999×", out.getvalue())
        self.assertIn("| 24 | 0 |", out.getvalue())

    def test_timing_rejects_a_divergent_probe(self):
        sweep = [dict(r, round=i, cpu_ns=1000) for i in range(1, 13) for r in fixtures(PROBES)]
        with redirect_stdout(StringIO()):
            windows([sweep], PROBES)
            sweep[-1]["output_sha256"] = "changed"
            with self.assertRaisesRegex(ValueError, "changed output"):
                windows([sweep], PROBES)

    def test_stress_rejects_a_divergent_probe(self):
        ref = dict(group="photos", image="example", input_sha256="raw", output_sha256="png",
                   policy="fixed", original=100, bytes=100)
        rows = [dict(ref, group=g, shape="1x1x3", position=0, driver=d, workers=n, peak_kib=7777)
                for d, n in INDEX_PROBES for g in ("photos", "cycle", "reverse", "mixed", "noise", "portrait")]
        with redirect_stdout(StringIO()):
            report(rows, [ref], INDEX_PROBES)
            rows[-1]["output_sha256"] = "changed"
            with self.assertRaisesRegex(ValueError, "changed PNG"):
                report(rows, [ref], INDEX_PROBES)


if __name__ == "__main__":
    unittest.main()
