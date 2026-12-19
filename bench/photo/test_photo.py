"""Exercise the experimental DEFLATE policies through the zlib and PNG interfaces."""
from pathlib import Path
import random
import sys
import tempfile
import unittest
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run
from test_png import scanlines

from build import POLICIES


class Photo(unittest.TestCase):
    def check_stream(self, raw):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bytes"
            path.write_bytes(raw)
            for policy in POLICIES:
                with self.subTest(length=len(raw), policy=policy):
                    data = run.invoke(policy, "compress", (1, 1, 3), 6, path)[0]
                    self.assertLessEqual(len(data), len(raw) + 5 * (len(raw) // 65535 + 1) + 6)
                    reader = zlib.decompressobj()
                    self.assertEqual(reader.decompress(data), raw)
                    self.assertTrue(reader.eof)
                    self.assertFalse(reader.unused_data)

    def test_boundaries(self):
        rng = random.Random(914)
        for size in [*range(18), 257, 258, 259, 1023, 1024, 1025, 1031, 1032,
                     32767, 32768, 32769, 65534, 65535, 65536, 131071]:
            self.check_stream(rng.randbytes(size))

    def test_repeats(self):
        rng = random.Random(88)
        for distance in [1, 2, 5, 6, 7, 8, 13, 256, 32767, 32768, 32769]:
            pattern = rng.randbytes(distance)
            self.check_stream((pattern * (131072 // distance + 1))[:131072])
        self.check_stream((rng.randbytes(8192) + bytes(8192)) * 16)

    def test_distance_reuse_across_full_matches(self):
        # Five 997-pixel RGB scanlines including filter bytes, and an
        # unaligned period to make sure this works off the sample grid.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "period"
            for length in (14960, 14961):
                raw = random.Random(98).randbytes(length) * 20
                path.write_bytes(raw)
                size = {}
                for policy in ("seeded", "carry"):
                    data = run.invoke(policy, "compress", (1, 1, 3), 6, path)[0]
                    self.assertEqual(zlib.decompress(data), raw)
                    size[policy] = len(data)
                self.assertLess(size["carry"], size["seeded"])
                self.assertLess(size["carry"], length * 2)

    def test_adaptive_recovery_across_sample_alignments(self):
        # Cover every alignment relative to an eight-byte step, plus large
        # periods that cannot be reached by sampling only two adjacent keys.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "period"
            for length in (*range(14960, 14968), 16010, 32011, 32768):
                raw = random.Random(length).randbytes(length) * 8
                path.write_bytes(raw)
                with self.subTest(length=length):
                    data = run.invoke("adaptive", "compress", (1, 1, 3), 6, path)[0]
                    self.assertEqual(zlib.decompress(data), raw)
                    self.assertLess(len(data), 2 * length)

    def test_adaptive_transitions(self):
        rng = random.Random(383)
        # Leave dense probing, cross a token-buffer flush, then encounter
        # another period after the original window has expired.
        prefix, suffix = rng.randbytes(5101), rng.randbytes(14961)
        self.check_stream(prefix * 20 + rng.randbytes(98304) + suffix * 10)

    def test_short_distances_on_flat_regions(self):
        # These ramps have long runs of zero residuals. A probe at the last
        # matched byte should avoid reusing a long distance on every copy.
        dims = (256, 192, 4)
        pixels = run.gradient(*dims[:2])
        expected = scanlines(pixels, *dims, [4])
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "pixels"
            raw.write_bytes(pixels)
            sizes = {}
            for policy in ("quick", "stride", "phased", "seeded"):
                image = run.invoke(policy, "encode", dims, 6, raw)[0]
                self.assertEqual(run.residuals(image, dims), expected)
                sizes[policy] = len(image)
            self.assertLess(sizes["stride"], sizes["quick"])
            self.assertLess(sizes["seeded"], sizes["phased"])

    def test_png(self):
        rng = random.Random(92)
        with tempfile.TemporaryDirectory() as tmp:
            raw, png = [Path(tmp) / name for name in ("rgb", "out.png")]
            for c in (3, 4):
                for w, h in [(1, 1), (3, 17), (256, 128), (769, 257)]:
                    dims = (w, h, c)
                    line = rng.randbytes(w * c)
                    pixels = (line + bytes(w * c) + line * 2) * (h // 4) + line * (h % 4)
                    raw.write_bytes(pixels)
                    rows = scanlines(pixels, *dims, [4])
                    for policy in POLICIES:
                        with self.subTest(dims=dims, policy=policy):
                            result = run.invoke(policy, "encode", dims, 6, raw)[0]
                            self.assertEqual(run.residuals(result, dims), rows)
                            png.write_bytes(result)
                            for codec in run.CODECS:
                                decoded = run.invoke(codec, "decode", dims, 6, png)[0]
                                self.assertEqual(decoded, pixels, codec)


if __name__ == "__main__":
    unittest.main()
