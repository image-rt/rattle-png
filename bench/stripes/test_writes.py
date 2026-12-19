"""Check grouped token stores, histogram collisions and matched timing controls."""
from contextlib import redirect_stdout
from io import StringIO
import random
import unittest

from cost_study import windows
from measure_team import WRITES, WRITE_DRIVERS, command, placement
from team_report import summarize
from test_emission import ShiftOutput
from test_lanes import retry_frame
from test_shift import lengths, patterned
from test_team_report import fixtures


class Writes(ShiftOutput):
    def test_literal_overwrite_and_coincident_counts(self):
        # Invert the first Paeth row. Include double literals with equal
        # values, isolated bytes before a repeat and long matches.
        rng = random.Random(8304)
        for c in (3, 4):
            width = 16384
            frames = []
            for size in (3, 4, 7, 8, 9, 257, 258, 259):
                residuals = bytearray()
                while len(residuals) < width*c:
                    key = rng.randbytes(size)
                    value = rng.randrange(256)
                    residuals.extend(key + bytes([value, value]) + key + bytes([value ^ 255]))
                row = residuals[:width*c]
                for i in range(c, len(row)):
                    row[i] = (row[i]+row[i-c]) & 255
                frames.append(bytes(row))
            self.compare((width, 1, c), 1, frames + frames[:1], WRITE_DRIVERS)

    def test_reservation_and_input_edges(self):
        # A 341-pixel RGB row including its tag is one 1024-byte
        # reservation. Vary the alignment within successive parts.
        rng = random.Random(8305)
        for w, h, c in ((1, 1, 3), (340, 33, 3), (341, 37, 3), (342, 39, 3),
                        (1151, 1, 4), (1152, 1, 4), (1024, 33, 4)):
            noise = rng.randbytes(w*h*c)
            varied = noise.translate(bytes(i & 7 for i in range(256)))
            frames = [varied, noise, bytes(len(noise)), noise[:w*c]*h, varied]
            self.compare((w, h, c), 1, frames, WRITE_DRIVERS)

    def test_reuse_after_cut_changes_and_retry(self):
        dims, retry = retry_frame()
        self.compare(dims, 2, [retry, bytes(len(retry)), retry], WRITE_DRIVERS)
        for workers in (3, 8):
            frames = [patterned(389*4, lengths(513, workers), mask) for mask in ((1, 2), (), (0, 1, 2))]
            self.compare((389, 513, 4), workers, frames + frames[:1], WRITE_DRIVERS)

    def test_controls_and_output_identity(self):
        for trial in range(8):
            for driver in WRITE_DRIVERS:
                self.assertEqual(placement(driver, trial), placement("inplace-lead-fast", trial))
                self.assertEqual(command(driver), (driver, (2,)))
        values = {"inplace-lead-fast": 200, "inplace-late-both": 160, "inplace-group": 150}
        rows = [dict(r, round=i, cpu_ns=values.get(r["driver"], 120))
                for i in range(1, 17) for r in fixtures(WRITES)]
        out = StringIO()
        with redirect_stdout(out):
            windows([rows], WRITES)
            for driver, change in (("lead-fast", "-40.00%"), ("late-both", "-25.00%"), ("group", "-20.00%")):
                self.assertIn(f"inplace-{driver} inplace-singlewrite cpu_ns 1 {change}", out.getvalue())
            with self.assertRaisesRegex(ValueError, "complete rotations"):
                windows([[r for r in rows if r["round"] < 16]], WRITES)
            for driver, _ in WRITES["writes"][4:]:
                with self.assertRaisesRegex(ValueError, "changed output"):
                    summarize([dict(r, output_sha256="different") if r["driver"] == driver else r for r in rows])


if __name__ == "__main__":
    unittest.main()
