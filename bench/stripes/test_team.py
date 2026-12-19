"""Check that worker reuse preserves the exact output of independent calls."""
from pathlib import Path
import random
import tempfile
import unittest

from series import invoke, run


class Team(unittest.TestCase):
    def test_different_frames(self):
        rng = random.Random(685)
        with tempfile.TemporaryDirectory() as tmp:
            raw, batch = Path(tmp) / "raw", Path(tmp) / "batch"
            for dims in [(7, 1, 4), (33, 17, 3), (513, 259, 4)]:
                w, h, c = dims
                noise = rng.randbytes(w * h * c)
                frames = [noise, bytes(len(noise)), rng.randbytes(w * c) * h, noise]
                batch.write_bytes(b"".join(frames))
                for n in (1, 3, 8, 16):
                    with self.subTest(dims=dims, n=n):
                        results = invoke("stripes-wide", dims, n, batch, len(frames))
                        for pixels, (png, *_) in zip(frames, results, strict=True):
                            raw.write_bytes(pixels)
                            single = run.invoke("stripes-wide", "encode", dims, n, raw)[0]
                            self.assertEqual(png, single)

    def test_wrong_length(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "raw"
            raw.write_bytes(bytes(5))
            with self.assertRaises(ValueError):
                invoke("stripes-wide", (1, 1, 3), 1, raw, 2)


if __name__ == "__main__":
    unittest.main()
