"""Run after --compact, --balanced, --avx512 and the standard benchmark drivers."""
import random
import unittest

import test_stripes
import test_team
from series import run


class Compact(test_stripes.Stripes, test_team.Frames):
    driver = "stripes-compact"
    serial = "serial-wide"

    def check_single(self, result, serial, dims):
        # Shorter token queues can change the byte stream. The shared
        # tests still check every residual and decode with four readers.
        pos = len(run.png_header(dims))
        length = int.from_bytes(result[pos:pos + 4], "big")
        self.assertEqual(result[pos + 4:pos + 8], b"IDAT")
        self.assertEqual(result[pos + 12 + length:], run.chunk(b"IEND"))

    def test_ring_wrap_and_token_flush(self):
        rng = random.Random(334)
        for width in (1364, 1365, 1366):
            # Filtered rows immediately below, at and above 4096 bytes.
            # Multiple wraps and more than 16384 literals per worker.
            row = width * 3
            raw = rng.randbytes(48 * row)
            raw += raw[-7 * row:] * 8
            self.check_image((width, 104, 3), raw, (1, 6, 7, 8))


class Balanced(Compact):
    driver = "stripes-balanced"


if __name__ == "__main__":
    unittest.main()
