"""Build --layout stable, fixed3, fixed4 and fixed5 plus alternating first."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import random
import tempfile
import unittest

from stable_study import check, prefix, report


class Stable(unittest.TestCase):
    def test_exact_selector_boundaries_on_a_single_paeth_row(self):
        # The first row uses the left pixel. Integrate residuals per channel
        # to put known samples exactly 64 bytes apart after the filter tag.
        self.assertEqual(prefix(b"\x04"), 5)
        n = 1536
        cases = [
            ([5] * (n-1) + [4], 5),
            ([251] * n, 4),
            ([8] * (n-1) + [7], 4),
            ([248] * n, 3),
            ([0] * 95 + [6] * (n-95), 4),
            ([0] * 96 + [6] * (n-96), 3),
            ([128, 1, 1, 1] * (n//4), 5),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for sample, key in cases:
                raw = bytearray(b & 7 for b in random.Random(17).randbytes(64*n))
                raw[::64] = bytes(sample)
                for i in range(3, len(raw)):
                    raw[i] = (raw[i] + raw[i-3]) % 256
                observed = check(Path(tmp), (len(raw)//3, 1, 3), raw, require_distinct=True)
                self.assertEqual(observed[-1], str(key))

    def test_orientation_report_requires_pairs(self):
        row = dict(group="photos", image="a", orientation="original", keys="34534534",
                   original=100, alternating=102, stable=101)
        pair = [row, dict(row, orientation="flipped")]
        out = StringIO()
        with redirect_stdout(out):
            report(pair)
        self.assertEqual(out.getvalue().count("stable 1/1"), 2)
        for rows in ([row], [row, row], pair + [dict(row, image="b", keys="34534536")]):
            with self.assertRaises(ValueError):
                report(rows)


if __name__ == "__main__":
    unittest.main()
