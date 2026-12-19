"""Build --history, --majority and --residual20 plus standard decoders before running."""
from pathlib import Path
import random
import tempfile
import unittest
import zlib

from key_study import parts
from series import invoke, run
import test_stripes


class History(unittest.TestCase):
    driver = "stripes-history"
    reset = "stripes-residual20"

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
                        calls = invoke(self.driver, dims, n, batch, len(frames), history,
                                       inplace=True)
                        for pixels, (png, *_) in zip(frames, calls, strict=True):
                            raw.write_bytes(pixels)
                            single = run.invoke(self.driver, "encode", dims, n, raw, history)[0]
                            self.assertEqual(png, single)
                            rows = run.invoke("rattle-png", "filter", dims, 6, raw)[0]
                            self.assertEqual(run.residuals(png, dims), rows)
                            if min(h, n) > 1:
                                test_stripes.Stripes.check_boundaries(self, png, dims, min(h, n), rows)
                            if not history or h // n <= (history + w * c) // (w * c + 1):
                                plain = run.invoke(self.reset, "encode", dims, n, raw,
                                                   *((0,) if self.reset == self.driver else ()))[0]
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
            plain, seeded = [run.invoke(self.driver, "encode", dims, 2, raw, k)[0]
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


class Majority(History):
    driver = "stripes-majority"
    reset = driver

    def test_matching_decisions_keep_the_same_chunks(self):
        rng = random.Random(1019)
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "pixels"
            dims = (512, 224, 3)
            # Alternate concentrated, intermediate and broad distributions.
            raw.write_bytes(b"".join(bytes(rng.choices(range(k), k=512 * 32 * 3))
                                     for k in (4, 12, 18, 20, 22, 44, 8)))
            a, b = [run.invoke(exe, "encode", dims, 7, raw, 4096)[0]
                    for exe in ("stripes-history", self.driver)]
            agreed = changed = 0
            for (one, rows), (two, same) in zip(parts(a, dims), parts(b, dims), strict=True):
                self.assertEqual(rows, same)
                sample = [min(x, 256 - x) for x in rows[1::64]]
                old = sum(sample) >= 8 * len(sample)
                new = 2 * sum(x < 4 for x in sample) <= len(sample)
                if old == new:
                    self.assertEqual(one, two)
                    agreed += 1
                elif one != two:
                    changed += 1
            self.assertGreater(agreed, 0)
            self.assertGreater(changed, 0)


if __name__ == "__main__":
    unittest.main()
