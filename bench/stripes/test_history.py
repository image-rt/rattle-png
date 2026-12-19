"""Build --history and --residual20 plus standard decoders before running."""
from pathlib import Path
import random
import tempfile
import unittest
import zlib

from key_study import parts
from series import invoke, run
import test_stripes


class History(unittest.TestCase):
    def test_reconstruct_overlap_and_swap_frames(self):
        rng = random.Random(820)
        with tempfile.TemporaryDirectory() as tmp:
            raw, batch, encoded = (Path(tmp) / x for x in ("raw", "frames", "out"))
            # Single worker, narrow stripes, partial filtered rows, both sides
            # of the minimum stripe height and a width above a 4 KiB part.
            for w, h, c, n in [(1, 1, 3, 8), (1, 113, 4, 7), (1365, 4, 3, 2),
                               (1365, 3, 3, 2), (416, 223, 4, 7), (1400, 115, 3, 6)]:
                dims = w, h, c
                noise = rng.randbytes(w * h * c)
                frames = [noise, bytes(len(noise)), rng.randbytes(w * c) * h, noise]
                batch.write_bytes(b"".join(frames))
                for history in (0, 4096, 8192, 16384, 32768):
                    with self.subTest(dims=dims, history=history):
                        calls = invoke("stripes-history", dims, n, batch, len(frames), history,
                                       inplace=True)
                        for pixels, (png, *_) in zip(frames, calls, strict=True):
                            raw.write_bytes(pixels)
                            single = run.invoke("stripes-history", "encode", dims, n, raw, history)[0]
                            self.assertEqual(png, single)
                            rows = run.invoke("rattle-png", "filter", dims, 6, raw)[0]
                            self.assertEqual(run.residuals(png, dims), rows)
                            if min(h, n) > 1:
                                test_stripes.Stripes.check_boundaries(self, png, dims, min(h, n), rows)
                            if not history or h // n <= (history + w * c) // (w * c + 1):
                                plain = run.invoke("stripes-residual20", "encode", dims, n, raw)[0]
                                self.assertEqual(png, plain)
                            if pixels == frames[2]:
                                encoded.write_bytes(png)
                                for codec in run.CODECS:
                                    decoded = run.invoke(codec, "decode", dims, 6, encoded)[0]
                                    self.assertEqual(decoded, pixels, codec)

    def test_second_stripe_needs_real_history(self):
        # Repeat a random 24-row tile four times. Only the first
        # tile in each stripe benefits from a cross-boundary match.
        dims = 256, 96, 3
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "pixels"
            raw.write_bytes(random.Random(544).randbytes(256 * 24 * 3) * 4)
            plain, seeded = [run.invoke("stripes-history", "encode", dims, 2, raw, k)[0]
                             for k in (0, 24576)]
            self.assertEqual(run.residuals(plain, dims), run.residuals(seeded, dims))
            self.assertLess(len(seeded), len(plain) * 0.6)
            (_, prev), (chunk, rows) = parts(seeded, dims)
            payload = chunk[8:-4]
            with self.assertRaises(zlib.error):
                zlib.decompress(payload, -15)
            reader = zlib.decompressobj(-15, zdict=prev[-24576:])
            self.assertEqual(reader.decompress(payload), rows)
            self.assertTrue(reader.eof)


if __name__ == "__main__":
    unittest.main()
