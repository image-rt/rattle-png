"""Run after building --short, --residual and the compact study controls."""
from pathlib import Path
import random
import tempfile
import unittest

import key_study
import test_compact


class Short(test_compact.Compact):
    driver = "stripes-short"


class Residual(test_compact.Compact):
    driver = "stripes-residual"


class Keys(unittest.TestCase):
    def test_signed_mean_and_tail(self):
        self.assertFalse(key_study.short_key(b"\x04"))
        for a, b, expected in [(7, 9, True), (249, 8, False), (248, 248, True), (0, 128, True)]:
            data = bytes([4, a]) + bytes(63) + bytes([b])
            self.assertEqual(key_study.short_key(data), expected)

    def test_mixed_stripes(self):
        rng = random.Random(548)
        with tempfile.TemporaryDirectory() as tmp:
            for c in (3, 4):
                dims = (512, 192, c)
                pixels = bytearray()
                for limit in (8, 44, 8, 44, 8, 44):
                    pixels.extend(rng.choices(range(limit), k=512 * 32 * c))
                result = key_study.measure(Path(tmp), dims, pixels)
                self.assertEqual(result[5], "BSBSBS")

    def test_window_limit(self):
        raw = random.Random(910).randbytes(16384)
        stripes = [raw, raw[:4096]]
        self.assertLess(key_study.deflated_size(stripes, True, 16384),
                        key_study.deflated_size(stripes, True, 4096))
        for invalid in (0, 32769):
            with self.assertRaises(ValueError):
                key_study.deflated_size(stripes, True, invalid)

    def test_dictionary_crosses_multiple_boundaries(self):
        rows = random.Random(56).randbytes(7000)
        stripes = [rows, rows[:1024], rows[1024:], rows]
        self.assertLess(key_study.deflated_size(stripes, True),
                        key_study.deflated_size(stripes, False))


if __name__ == "__main__":
    unittest.main()
