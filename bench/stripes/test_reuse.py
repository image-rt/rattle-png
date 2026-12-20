"""Suffix buffer wrap, cutoff, reset and paired comparison controls."""
from contextlib import redirect_stdout
from io import StringIO
import random
import unittest

from cost_study import windows
from measure_team import REUSE, REUSE_DRIVERS, command, placement
from reach_study import pixels
from suffix.lengths import PART, histogram
from team_report import summarize
from test_emission import ShiftOutput
from test_lanes import retry_frame
from test_shift import lengths, patterned
from test_team_report import fixtures


class Reuse(ShiftOutput):
    def test_entry_trace(self):
        marked = bytes(PART+1)
        data = bytes([1, 3, 4, 5, 6, 7, 8, 9, 255]) + bytes(PART-8)
        self.assertEqual(histogram(marked+data), [1, 1, PART-8, 1, 1, 1, 1, 1, 1, 2, 511, 511, 511])
        for bad in (b"", data[:-1], b"\2" + data[1:], data[:1] + b"\2" + data[2:]):
            with self.assertRaises(ValueError):
                histogram(bad)

    def test_all_slots_and_zero_padding(self):
        # Unique synthetic suffix prices make any stale lane observable.
        prices = list(range(1, 4097)) + [0]*256
        for width in (8, 256):
            ring = [0]*width
            for pos in reversed(range(4096)):
                for n in range(3, min(width, 255)+1):
                    k = pos + n
                    if ring[k % width] != prices[k-1] | (prices[k] << 32):
                        self.fail((width, pos, n))
                ring[(pos+1) % width] = prices[pos] | (prices[pos+1] << 32)

    def test_short_cutoff_and_long_matches(self):
        rng = random.Random(8404)
        for channels in (3, 4):
            width = 16384
            frames = [pixels(str(n), rng, width, channels)
                      for n in (3, 7, 8, 9, 10, 23, 24, 239, 240, 254, 255, 258)]
            # Shift residual copies across slot zero and the eight-byte cutoff.
            for offset in (0, 1, 7, 8, 255, 256):
                row = bytearray(offset)
                while len(row) < width*channels:
                    part = rng.randbytes(rng.randint(7, 10))
                    row.extend(part + b"\0" + part + b"\1")
                del row[width*channels:]
                for j in range(channels, len(row)):
                    row[j] = (row[j] + row[j-channels]) & 255
                frames.append(bytes(row))
            self.compare((width, 1, channels), 1, frames + frames[:1], REUSE_DRIVERS)

    def test_reset_after_padding_and_retry(self):
        rng = random.Random(8405)
        for width in (1364, 1365, 1366):
            size = width*3*17
            noise = rng.randbytes(size)
            small = noise.translate(bytes(v & 7 for v in range(256)))
            self.compare((width, 17, 3), 1, [small, bytes(size), noise, small], REUSE_DRIVERS)
        dims, retry = retry_frame()
        self.compare(dims, 2, [retry, bytes(len(retry)), retry], REUSE_DRIVERS)
        for workers in (3, 8):
            frames = [patterned(389*4, lengths(513, workers), mask) for mask in ((1, 2), (), (0, 1, 2))]
            self.compare((389, 513, 4), workers, frames+frames[:1], REUSE_DRIVERS)

    def test_rotations_and_output_guards(self):
        for driver in REUSE_DRIVERS:
            self.assertEqual(command(driver), (driver, (2,)))
            for trial in range(8):
                self.assertEqual(placement(driver, trial), placement("inplace-plain8", trial))
        values = {"inplace-singlewrite": 200, "inplace-plain8": 160, "inplace-ring256": 150}
        rows = [dict(r, round=i, cpu_ns=values.get(r["driver"], 120))
                for i in range(1, 13) for r in fixtures(REUSE)]
        out = StringIO()
        with redirect_stdout(out):
            windows([rows], REUSE)
            self.assertIn("inplace-plain8 inplace-ring256 cpu_ns 1 -6.25%", out.getvalue())
            self.assertIn("inplace-plain8 inplace-ring8 cpu_ns 1 -25.00%", out.getvalue())
            self.assertIn("inplace-ring256 inplace-ring8 cpu_ns 1 -20.00%", out.getvalue())
            with self.assertRaisesRegex(ValueError, "complete rotations"):
                windows([[r for r in rows if r["round"] < 12]], REUSE)
            for driver, _ in REUSE["reuse"][4:]:
                with self.assertRaisesRegex(ValueError, "changed output"):
                    summarize([dict(r, output_sha256="different") if r["driver"] == driver else r for r in rows])


if __name__ == "__main__":
    unittest.main()
