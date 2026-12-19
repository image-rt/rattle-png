"""Check reverse traversal, ordinary part dispatch and cover transitions."""
from contextlib import redirect_stdout
from io import StringIO
import random
import unittest

from cost_study import EVENTS, windows
from measure_team import SETTLE, SETTLE_DRIVERS, command, placement
from reach_study import FRAMES, ROUNDS, SETTLE_CASES, pixels, report
from team_report import summarize
from test_emission import ShiftOutput
from test_lanes import retry_frame
from test_shift import lengths, patterned
from test_team_report import fixtures


class Settle(ShiftOutput):
    def test_reverse_order_and_padding(self):
        for width in (4, 8):
            places = []
            for groups in range(4096 // width, 0, -1):
                end = groups * width
                # Relative to STEPS, the last split points one word
                # before the part. Two words separate prices and STEPS.
                start = end - width - 1
                self.assertGreaterEqual(start, -2)
                for lane in range(width, 0, -1):
                    places.append(start + lane)
                    self.assertLess(start + lane + 255, 4096 + 259)
            self.assertEqual(places, list(reversed(range(4096))))

    def test_ordinary_and_cover_lengths(self):
        rng = random.Random(8344)
        for c in (3, 4):
            width = 16384
            sizes = (7, 8, 23, 24, 25, 39, 40, 41, 239, 240, 241, 257, 258, 259)
            frames = [pixels(str(size), rng, width, c) for size in sizes]
            self.compare((width, 1, c), 1, frames + frames[:2], SETTLE_DRIVERS)

    def test_markers_near_group_and_part_edges(self):
        # Place repeated sequences across all eight alignments near
        # the beginning, middle and end of filtered 4 KiB parts.
        rng = random.Random(8345)
        width = 8192
        frames = []
        for offset in range(8):
            row = bytearray(rng.randbytes(width*4))
            for part in range(1, 8):
                for pos, size in ((0, 24), (2048, 258), (4064, 24)):
                    start = part*4096 + pos + offset - 1
                    row[start:start+size] = row[start-400:start-400+size]
            for i in range(4, len(row)):
                row[i] = (row[i] + row[i-4]) & 255
            frames.append(bytes(row))
        self.compare((width, 1, 4), 1, frames, SETTLE_DRIVERS)

    def test_changes_across_reused_parts(self):
        dims, retry = retry_frame()
        self.compare(dims, 2, [retry, bytes(len(retry)), retry], SETTLE_DRIVERS)
        for workers in (3, 8):
            frames = [patterned(389*4, lengths(513, workers), mask) for mask in ((1, 2), (), (0, 1, 2))]
            self.compare((389, 513, 4), workers, frames + frames[:1], SETTLE_DRIVERS)

    def test_paired_comparisons(self):
        for trial in range(8):
            for driver in SETTLE_DRIVERS:
                self.assertEqual(placement(driver, trial), placement("inplace-singlewrite", trial))
                self.assertEqual(command(driver), (driver, (2,)))
        values = {"inplace-singlewrite": 200, "inplace-roll8": 160, "inplace-plain4": 150}
        rows = [dict(r, round=i, cpu_ns=values.get(r["driver"], 120))
                for i in range(1, 13) for r in fixtures(SETTLE)]
        out = StringIO()
        with redirect_stdout(out):
            windows([rows], SETTLE)
            for driver, change in (("singlewrite", "-40.00%"), ("roll8", "-25.00%"), ("plain4", "-20.00%")):
                self.assertIn(f"inplace-{driver} inplace-plain8 cpu_ns 1 {change}", out.getvalue())
            with self.assertRaisesRegex(ValueError, "complete rotations"):
                windows([[r for r in rows if r["round"] < 12]], SETTLE)
            for driver, _ in SETTLE["settle"][3:]:
                with self.assertRaisesRegex(ValueError, "changed output"):
                    summarize([dict(r, bytes=99) if r["driver"] == driver else r for r in rows])

    def test_repeat_controls(self):
        rows = [dict(case=case, driver=d, round=i, frames=FRAMES,
                     **dict.fromkeys(EVENTS, (100-j*10)*FRAMES))
                for case in SETTLE_CASES for j, d in enumerate(SETTLE_DRIVERS)
                for i in range(1, ROUNDS+1)]
        out = StringIO()
        with redirect_stdout(out):
            report(rows, SETTLE_DRIVERS, SETTLE_CASES)
            self.assertIn("240 stripes-plain8 70 70 70 70 -30.00% 8", out.getvalue())
            with self.assertRaisesRegex(ValueError, "incomplete"):
                report(rows)


if __name__ == "__main__":
    unittest.main()
