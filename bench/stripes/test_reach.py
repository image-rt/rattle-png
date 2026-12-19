"""Exercise the long-match bitmap and masked backward updates on Single Write."""
from contextlib import redirect_stdout
from io import StringIO
import random
import unittest

from branch_study import CYCLE_PERIOD, FRAMES, LENGTHEN, SYMBOLS, cycle_report
from cost_study import EVENTS, windows
import reach_study
from measure_team import REACH, REACH_DRIVERS, command, placement
from team_report import summarize
from test_emission import ShiftOutput
from test_shift import lengths, patterned
from test_team_report import fixtures


class Reach(ShiftOutput):
    def test_padded_bitmap(self):
        # A single high bit must survive regrouping at every part position.
        for i in range(4096):
            def byte_and_bit(width):
                group, lane = divmod(i, width)
                bits = (1 << lane).to_bytes(width // 8, "little")
                active, = (j for j, b in enumerate(bits) if b)
                return 7 + group * (width // 8) + active, bits[active]
            self.assertEqual(byte_and_bit(16), byte_and_bit(32))
            self.assertEqual(byte_and_bit(16), (7 + i//8, 1 << (i%8)))

    def test_masked_stores(self):
        masks = [0]*16 + [-1]*16
        for behind in range(16):
            old = list(range(16))
            updated = old.copy()
            for less in ((3,) if behind < 4 else (3, 7, 11, 15)):
                for lane in range(4):
                    i = less - lane
                    updated[i] ^= (old[i] ^ (100+i)) & masks[16+behind-i]
            self.assertEqual(updated, [i+100 if i <= behind else i for i in old])

    def test_long_matches(self):
        # Invert first-row Paeth on pairs of repeated runs. Vary run
        # alignment, short backward reaches and the long cover threshold.
        rng = random.Random(8324)
        for c in (3, 4):
            width = 16384
            frames = []
            for size in (*range(7, 26), 39, 40, 41, 239, 240, 241, 257, 258, 259):
                frames.append(reach_study.pixels(str(size), rng, width, c))
            self.compare((width, 1, c), 1, frames + frames[:1], REACH_DRIVERS)

    def test_residual_pairs(self):
        for size in (7, 8, 11, 12, 24):
            row = reach_study.pixels(str(size), random.Random(9), 129, 3)
            raw = bytes((v - (row[i-3] if i >= 3 else 0)) % 256 for i, v in enumerate(row))
            stride = 2 * size + 3
            for i in range(0, len(raw)-stride+1, stride):
                repeat = raw[i:i+size]
                self.assertEqual(raw[i:i+stride], repeat + b"\x01" + repeat + b"\x02\x03")

    def test_repeat_report(self):
        rows = [dict(case=case, driver=d, round=i, frames=reach_study.FRAMES,
                     **dict.fromkeys(EVENTS, (100-j*10) * reach_study.FRAMES))
                for case in reach_study.CASES for j, d in enumerate(REACH_DRIVERS)
                for i in range(1, reach_study.ROUNDS+1)]
        out = StringIO()
        with redirect_stdout(out):
            reach_study.report(rows)
            self.assertIn("mixed stripes-reach4 80 80 80 80 -20.00% 8", out.getvalue())
            for bad in (rows[:-1], rows*2, [dict(rows[0], frames=1), *rows[1:]]):
                with self.assertRaises(ValueError):
                    reach_study.report(bad)

    def test_part_edges_and_reuse(self):
        rng = random.Random(8325)
        for w in (1364, 1365, 1366):
            row = rng.randbytes(w*3)
            self.compare((w, 17, 3), 1, [row*17, bytes(w*3*17), row*17], REACH_DRIVERS)
        for workers in (3, 8):
            frames = [patterned(389*4, lengths(513, workers), mask) for mask in ((1, 2), (), (0, 1, 2))]
            self.compare((389, 513, 4), workers, frames + frames[:1], REACH_DRIVERS)

    def test_paired_controls(self):
        for trial in range(8):
            for driver in REACH_DRIVERS:
                self.assertEqual(placement(driver, trial), placement("inplace-singlewrite", trial))
                self.assertEqual(command(driver), (driver, (2,)))
        values = {"inplace-singlewrite": 200, "inplace-flags16": 160, "inplace-reach4": 150}
        rows = [dict(r, round=i, cpu_ns=values.get(r["driver"], 120))
                for i in range(1, 13) for r in fixtures(REACH)]
        out = StringIO()
        with redirect_stdout(out):
            windows([rows], REACH)
            for driver, change in (("singlewrite", "-40.00%"), ("flags16", "-25.00%"), ("reach4", "-20.00%")):
                self.assertIn(f"inplace-{driver} inplace-flags16-reach4 cpu_ns 1 {change}", out.getvalue())
            with self.assertRaisesRegex(ValueError, "complete rotations"):
                windows([[r for r in rows if r["round"] < 12]], REACH)
            for driver, _ in REACH["reach"][3:]:
                with self.assertRaisesRegex(ValueError, "changed output"):
                    summarize([dict(r, output_sha256="different") if r["driver"] == driver else r for r in rows])

    def test_lengthen_samples_required_in_both_passes(self):
        rows = [{"pass": trial, "driver": driver, "period": CYCLE_PERIOD,
                 "frames": FRAMES, "symbol": symbol, "samples": 10}
                for trial in (1, 2) for driver in REACH_DRIVERS for symbol in (*SYMBOLS, LENGTHEN)]
        out = StringIO()
        with redirect_stdout(out):
            cycle_report(rows, REACH_DRIVERS)
            self.assertIn("stripes-singlewrite 80 20 25.00% 20 20 20 25.00%", out.getvalue())
            with self.assertRaisesRegex(ValueError, "missing lengthen"):
                cycle_report(rows[:-1], REACH_DRIVERS)


if __name__ == "__main__":
    unittest.main()
