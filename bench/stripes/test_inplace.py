"""Run after --residual, --residual20, --avx512 and the standard drivers."""
from pathlib import Path
import random
import tempfile
import unittest

import test_compact
from series import invoke, run


class Residual20(test_compact.Compact):
    driver = "stripes-residual20"


class InPlace(unittest.TestCase):
    def test_packed_stripes(self):
        rng = random.Random(700)
        with tempfile.TemporaryDirectory() as tmp:
            raw, batch = Path(tmp) / "raw", Path(tmp) / "batch"
            for dims in [(1, 1, 3), (1, 65, 4), (17, 8, 3), (127, 53, 4),
                         (512, 257, 3), (769, 514, 4)]:
                w, h, c = dims
                noise = rng.randbytes(w * h * c)
                frames = [noise, bytes(len(noise)), rng.randbytes(w * c) * h, noise]
                batch.write_bytes(b"".join(frames))
                for driver in ("stripes-residual", "stripes-residual20"):
                    for n in (1, 2, 6, 7, 8, 16):
                        with self.subTest(driver=driver, dims=dims, n=n):
                            calls = invoke(driver, dims, n, batch, len(frames), inplace=True)
                            for pixels, (png, *_) in zip(frames, calls, strict=True):
                                raw.write_bytes(pixels)
                                reference = run.invoke(driver, "encode", dims, n, raw)[0]
                                self.assertEqual(png, reference)
                                rows = run.invoke("rattle-png", "filter", dims, 6, raw)[0]
                                self.assertEqual(run.residuals(png, dims), rows)

    def test_conflicting_modes(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "pixel"
            raw.write_bytes(bytes(3))
            with self.assertRaisesRegex(ValueError, "one buffer policy"):
                invoke("stripes-residual", (1, 1, 3), 1, raw, 1, recycle=True, inplace=True)


if __name__ == "__main__":
    unittest.main()
