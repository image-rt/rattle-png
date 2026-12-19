"""Check deferred validation at history, reservation and input boundaries."""
from contextlib import redirect_stdout
from io import StringIO
import random
import unittest

from branch_study import CYCLE_PERIOD, FRAMES, SYMBOLS, cycle_report
from cost_study import windows
from measure_team import TOKEN_DRIVERS, TOKENS, command, placement
from team_report import summarize
from test_emission import ShiftOutput
from test_lanes import retry_frame
from test_shift import lengths, patterned
from test_team_report import fixtures


class Deferred(ShiftOutput):
    def test_guard_equivalence(self):
        # A leading literal may consume the penultimate byte. The
        # ordinary step can move past stop by up to 510 bytes.
        for stop in (0, 1, 2, 1023, 1024, 1025, 32768):
            for at in range(max(0, stop-4), stop+511):
                self.assertEqual(at < stop and stop-at >= 2, at < max(0, stop-1))
        for length in range(512):
            self.assertEqual(length & 0x1fd == 0, length in (0, 2))

    def test_short_history_and_final_lookahead(self):
        rng = random.Random(8284)
        # With a filter tag each RGB row is exactly 1024 bytes. Exercise
        # parts on both sides of the 32 KiB fast-path threshold.
        for h in (4, 5, 9, 31, 32, 33, 37):
            w, c = 341, 3
            raw = rng.randbytes(w*h*c)
            varied = raw.translate(bytes(i & 7 for i in range(256)))
            repeated = b"".join(varied[:w*c] if i % 2 else varied[i*w*c:(i+1)*w*c]
                                for i in range(h))
            self.compare((w, h, c), 1, [varied, repeated, raw, bytes(len(raw)), varied], TOKEN_DRIVERS)

    def test_two_step_reservation_end(self):
        rng = random.Random(8285)
        # One RGBA row per frame, with the filter byte preceding the
        # residuals. Vary the first repeated byte around a reservation.
        for w in (1151, 1152, 9343, 9344):
            frames = []
            for offset in (-2, -1, 0, 1):
                row = bytearray(rng.randrange(8) for _ in range(w*4))
                for end in range(1024, len(row)-260, 1024):
                    start = end-1+offset
                    row[start:start+258] = row[start-511:start-253]
                for i in range(4, len(row)):
                    row[i] = (row[i]+row[i-4]) & 255
                frames.append(bytes(row))
            self.compare((w, 1, 4), 1, frames, TOKEN_DRIVERS)

    def test_worker_restart_and_retry(self):
        dims, retry = retry_frame()
        self.compare(dims, 2, [retry, bytes(len(retry)), retry], TOKEN_DRIVERS)
        for n in (3, 8):
            frames = [patterned(389*4, lengths(513, n), mask) for mask in ((1, 2), (), (0, 1, 2))]
            self.compare((389, 513, 4), n, frames + frames[:1], TOKEN_DRIVERS)

    def test_paired_controls(self):
        for trial in range(8):
            for driver in TOKEN_DRIVERS:
                self.assertEqual(placement(driver, trial), placement("inplace-lead-fast", trial))
                self.assertEqual(command(driver), (driver, (2,)))
        costs = {"inplace-lead-fast": 200, "inplace-late": 150}
        rows = [dict(r, round=i, cpu_ns=costs.get(r["driver"], 120))
                for i in range(1, 15) for r in fixtures(TOKENS)]
        out = StringIO()
        with redirect_stdout(out):
            windows([rows], TOKENS)
            self.assertIn("inplace-lead-fast inplace-late cpu_ns 1 -25.00%", out.getvalue())
            self.assertIn("inplace-late inplace-late-limit cpu_ns 1 -20.00%", out.getvalue())
            self.assertIn("inplace-late-early inplace-late-both cpu_ns 0 +0.00%", out.getvalue())
            self.assertIn("inplace-late-limit inplace-late-both cpu_ns 0 +0.00%", out.getvalue())
            with self.assertRaisesRegex(ValueError, "complete rotations"):
                windows([[r for r in rows if r["round"] < 14]], TOKENS)
            for driver, _ in TOKENS["tokens"][3:]:
                with self.assertRaisesRegex(ValueError, "changed output"):
                    summarize([dict(r, output_sha256="changed") if r["driver"] == driver else r for r in rows])

    def test_profile_driver_set(self):
        rows = [{"pass": i, "driver": d, "symbol": s, "samples": 2,
                 "period": CYCLE_PERIOD, "frames": FRAMES}
                for i in (1, 2) for d in TOKEN_DRIVERS for s in SYMBOLS]
        with redirect_stdout(StringIO()):
            cycle_report(rows, TOKEN_DRIVERS)
            with self.assertRaisesRegex(ValueError, "invalid cycle sample"):
                cycle_report(rows)


if __name__ == "__main__":
    unittest.main()
