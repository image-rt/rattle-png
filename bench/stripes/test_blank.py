"""Compare zero-run updates with sequential DEFLATE links and independent decoding."""
from contextlib import redirect_stdout
from io import StringIO
from itertools import permutations
import random
import unittest

from blank_study import CONTROLS, GRAPHICS, report
from measure_team import BLANK_DRIVERS, LOOK_DRIVERS, PHOTOS, command, placement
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
            self.compare((w, h, c), 1, frames + frames[:1], LOOK_DRIVERS)

    def test_reuse_and_wrap(self):
        rng = random.Random(8490)
        for w, h, c, workers in [(21, 2, 3, 8), (1365, 131, 3, 3), (512, 520, 4, 8)]:
            size = w*h*c
            noise = rng.randbytes(size)
            flat = bytes([17])*size
            mixed = b"".join(noise[i:i+512] + flat[i+512:i+2048] for i in range(0, size, 2048))
            self.compare((w, h, c), workers, [flat, noise, mixed, bytes(size), flat], LOOK_DRIVERS)

    def test_matched_controls(self):
        assist, blank, look = LOOK_DRIVERS
        self.assertEqual(command(assist)[1], command(look)[1])
        self.assertEqual(command(assist)[1], command(blank)[1])
        for trial in range(8):
            self.assertEqual(placement(assist, trial), placement(blank, trial))
            self.assertEqual(placement(assist, trial), placement(look, trial))


class Report(unittest.TestCase):
    def test_permutations_and_digest_checks(self):
        for variants in (BLANK_DRIVERS, LOOK_DRIVERS):
            rows = [dict(seed=1, round=trial, image=image, driver=driver, order=index,
                         input_sha256="raw", output_sha256="png", bytes=1, ns=2, cpu_ns=3, peak_kib=4)
                    for trial, order in enumerate(permutations(variants), 1)
                    for index, driver in enumerate(order)
                    for image in PHOTOS.union(GRAPHICS, CONTROLS)]
            output = StringIO()
            with redirect_stdout(output):
                report(rows, variants)
            self.assertIn("photos " + variants[-1], output.getvalue())
            if variants == LOOK_DRIVERS:
                self.assertIn("graphics stripes-look 0 0 1", output.getvalue())
            for bad in (rows[:-1], rows + rows[:1], [dict(rows[0], order=1), *rows[1:]],
                        [dict(rows[0], output_sha256="changed"), *rows[1:]],
                        [dict(rows[0], cpu_ns=0), *rows[1:]], [r for r in rows if r["round"] != 1]):
                with self.assertRaises(ValueError):
                    report(bad, variants)


if __name__ == "__main__":
    unittest.main()
