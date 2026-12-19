"""Run after bench/build.sh and bench/stripes/build.py."""
from pathlib import Path
import random
import sys
import tempfile
import unittest
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run
from test_png import scanlines


class Stripes(unittest.TestCase):
    driver = "stripes"
    serial = "rattle-png"
    level = 6

    def check_boundaries(self, image, dims, n, rows):
        # Each interior IDAT must end exactly at a complete scanline boundary
        # and leave the same zlib reader ready to continue with the next stripe.
        pos = len(run.png_header(dims))
        stride = dims[0] * dims[2] + 1
        reader = zlib.decompressobj()
        offset = 0
        for i in range(n + 2):
            size = int.from_bytes(image[pos:pos + 4], "big")
            self.assertEqual(image[pos + 4:pos + 8], b"IDAT")
            payload = image[pos + 8:pos + 8 + size]
            pos += size + 12
            chunk = reader.decompress(payload)
            if i == 0 or i == n + 1:
                self.assertEqual(size, 2 if i == 0 else 4)
                self.assertEqual(chunk, b"")
            else:
                self.assertGreater(len(chunk), 0)
                self.assertEqual(len(chunk) % stride, 0)
                self.assertEqual(chunk, rows[offset:offset + len(chunk)])
                offset += len(chunk)
            self.assertEqual(reader.eof, i == n + 1)
        self.assertEqual(offset, len(rows))
        self.assertEqual(image[pos:], run.chunk(b"IEND"))

    def check_single(self, result, serial, dims):
        self.assertEqual(result, serial)

    def check_image(self, dims, pixels, workers, reference=None):
        with tempfile.TemporaryDirectory() as tmp:
            raw, png = Path(tmp) / "pixels", Path(tmp) / "out.png"
            raw.write_bytes(pixels)
            serial = run.invoke(self.serial, "encode", dims, self.level, raw)[0]
            rows = run.residuals(serial, dims)
            self.assertEqual(run.invoke("rattle-png", "filter", dims, 6, raw)[0], rows)
            if reference is not None:
                self.assertEqual(rows, reference)
            for n in workers:
                with self.subTest(dims=dims, workers=n):
                    result = run.invoke(self.driver, "encode", dims, n, raw)[0]
                    if min(n, dims[1]) == 1:
                        self.check_single(result, serial, dims)
                    else:
                        self.check_boundaries(result, dims, min(n, dims[1]), rows)
                    self.assertEqual(run.residuals(result, dims), rows)
                    self.assertEqual(result[-20:-16], zlib.adler32(rows).to_bytes(4, "big"))
                    png.write_bytes(result)
                    for codec in run.CODECS:
                        self.assertEqual(run.invoke(codec, "decode", dims, 6, png)[0], pixels, codec)

    def test_short_images_and_uneven_splits(self):
        rng = random.Random(1218)
        for c in (3, 4):
            for w, h in [(1, 1), (1, 17), (5, 2), (6, 7), (33, 31)]:
                dims = (w, h, c)
                pixels = rng.randbytes(w * h * c)
                self.check_image(dims, pixels, (1, 2, 3, 4, 8, 16), scanlines(pixels, *dims, [4]))

    def test_repeated_rows_across_worker_boundaries(self):
        dims = (512, 256, 4)
        pixels = random.Random(59).randbytes(512 * 4) * 256
        self.check_image(dims, pixels, (1, 2, 5, 8, 16))

    def test_stored_and_dynamic_blocks(self):
        # More than 65,535 bytes per stripe, with both noise and compressible ranges.
        rng = random.Random(16)
        line = 1280 * 3
        for part in (rng.randbytes(line * 256), bytes(line * 256)):
            self.check_image((1280, 513, 3), part + rng.randbytes(line * 257), (1, 3, 8, 16))


if __name__ == "__main__":
    unittest.main()
