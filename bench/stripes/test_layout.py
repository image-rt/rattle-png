"""Run after building the three --layout drivers and their handoff controls."""
from contextlib import redirect_stdout
from io import StringIO
import random
import unittest

from cost_study import CACHE, FRAMES, LAYOUT_DRIVERS, counters, report, windows
from measure_team import LAYOUT, binary, command
from test_suffix import CompareFrames
from test_lanes import retry_frame
from test_team_report import fixtures
from workspace_study import profiles


class Layout(CompareFrames, unittest.TestCase):
    drivers = LAYOUT_DRIVERS

    def test_scalar_tail_after_wide_and_long_matches(self):
        rng = random.Random(429)
        for channels in (3, 4):
            for delta in (-1, 0, 1):
                w = 4096 * 3 + delta
                row = bytearray(rng.randrange(16) for _ in range(w * channels))
                # Repeated residuals across part boundaries include matches
                # beyond LONGEST, where cover must propagate cost and tag.
                for k, length in enumerate((3, 4, 254, 255, 256, 258, 259, 1040), 1):
                    i = 4096 * k - 1 - length // 2
                    row[i:i+length] = row[i-1536:i-1536+length]
                for i in range(channels, len(row)):
                    row[i] = (row[i] + row[i - channels]) & 255
                self.compare((w, 1, channels), 1, [bytes(row), bytes(len(row)), bytes(row)])

    def test_reused_offsets_after_noise_flat_and_retry(self):
        dims, raw = retry_frame()
        self.compare(dims, 2, [raw, bytes(len(raw)), raw])
        rng = random.Random(951)
        noise = rng.randbytes(513 * 380 * 4)
        mixed = noise.translate(bytes(i & 7 for i in range(256)))
        self.compare((513, 380, 4), 7, [mixed, noise, bytes(len(noise)), mixed, noise, mixed])

    def test_timing_and_memory_controls(self):
        self.assertEqual(profiles(False, False, False, False, True), [(d, 1) for d in LAYOUT_DRIVERS])
        for (name, _), driver in zip(LAYOUT["layout"][2:], LAYOUT_DRIVERS, strict=True):
            self.assertEqual(command(binary(name)), (driver, (1,)))
        rows = [dict(r, round=i, cpu_ns=1100) for i in range(1, 17) for r in fixtures(LAYOUT)]
        with redirect_stdout(StringIO()):
            windows([rows], LAYOUT)
            rows[-1]["output_sha256"] = "changed"
            with self.assertRaisesRegex(ValueError, "changed output"):
                windows([rows], LAYOUT)

    def test_cache_counters_are_a_separate_pass(self):
        lines = [f"{i+1},,{key}:u,1234,100,," for i, key in enumerate(CACHE)]
        self.assertEqual(counters(lines[::-1], CACHE), [1, 2, 3, 4])
        with self.assertRaisesRegex(ValueError, "incomplete"):
            counters(lines)
        rows = [dict(driver=d, round=1, frames=FRAMES, **dict.fromkeys(CACHE, FRAMES))
                for d in LAYOUT_DRIVERS]
        with redirect_stdout(StringIO()):
            report(rows, LAYOUT_DRIVERS, CACHE)
            with self.assertRaisesRegex(ValueError, "incomplete"):
                report(rows[1:], LAYOUT_DRIVERS, CACHE)


if __name__ == "__main__":
    unittest.main()
