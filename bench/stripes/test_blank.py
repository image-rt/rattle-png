"""Compare zero-run updates with sequential DEFLATE links and independent decoding."""
import random

from measure_team import BLANK_DRIVERS, command, placement
from test_emission import ShiftOutput


class Blank(ShiftOutput):
    def test_batch_edges(self):
        # On a flat first row, filter tag 4 precedes the zero run.
        # Move nonzero residuals through the probe and chunk boundaries.
        for c in (3, 4):
            w, h = 341, 70
            frames = [bytes(w*h*c)]
            for at in (63, 64, 69, 70, 71, 255, 256, 257, 319, 325, 326, 327, 328):
                raw = bytearray(w*h*c)
                for base in (0, 4096, 65536):
                    row, pos = divmod(base+at, 1+w*c)
                    if pos:
                        raw[row*w*c+pos-1] = 255
                frames.append(bytes(raw))
            self.compare((w, h, c), 1, frames + frames[:1], BLANK_DRIVERS)

    def test_reuse_and_wrap(self):
        rng = random.Random(8490)
        for w, h, c, workers in [(21, 2, 3, 8), (1365, 131, 3, 3), (512, 520, 4, 8)]:
            size = w*h*c
            noise = rng.randbytes(size)
            flat = bytes([17])*size
            mixed = b"".join(noise[i:i+512] + flat[i+512:i+2048] for i in range(0, size, 2048))
            self.compare((w, h, c), workers, [flat, noise, mixed, bytes(size), flat], BLANK_DRIVERS)

    def test_matched_controls(self):
        assist, blank = BLANK_DRIVERS
        self.assertEqual(command(assist)[1], command(blank)[1])
        for trial in range(8):
            self.assertEqual(placement(assist, trial), placement(blank, trial))


if __name__ == "__main__":
    import unittest
    unittest.main()
