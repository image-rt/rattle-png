"""Run after the --lanes, --guarded, --majority and standard drivers have been built."""
from pathlib import Path
import random
import tempfile
import unittest

from key_study import parts
from series import invoke, run


def baseline(height, count):
    if count == 1:
        return [height]
    half = count // 2
    cut = height * half // count
    return baseline(cut, half) + baseline(height - cut, count - half)


def predict(raw, dims, n, policy):
    """Independent model using signed shifts and full-frame row indices."""
    w, h, c = dims
    n, row = min(n, h), w * c
    sizes = baseline(h, n)
    limit = min(8, h // n // 18, max(0, h // n - (4096 + row) // (row + 1) - 1) // 2)
    if not limit or not policy:
        return sizes
    weights = []
    start = 0
    for count in sizes:
        end = start + count * row
        diffs = [abs(raw[i] - raw[i + row]) for i in range(start, end - row, 511)]
        active = sum(x > 1 for x in diffs) / len(diffs)
        rough = sum(x > 3 for x in diffs) / len(diffs)
        weights.append(72 if active < 1/6 else 120 if active < 0.4 else
                       106 if 0.5 <= rough < 0.75 else 100)
        start = end
    for i in range(n - 1):
        diff = weights[i + 1] - weights[i]
        if policy == 2 and abs(diff) < 16:
            continue
        shift = min(limit, abs(diff) // 2) * (1 if diff >= 0 else -1)
        sizes[i] += shift
        sizes[i + 1] -= shift
    return sizes


def retry_frame():
    # Put zeros at the sampled positions and all three Paeth neighbors.
    # The remaining bytes are incompressible even though the sample is flat.
    dims = 512, 160, 3
    pitch = dims[0] * dims[2]
    half = dims[1] // 2
    raw = bytearray(random.Random(23).randbytes(2 * half * pitch))
    for i in range(1, half * (pitch + 1), 512):
        y, x = divmod(i, pitch + 1)
        if x > 3:
            at = (half + y) * pitch + x - 1
            for pos in (at, at - 3, at - pitch, at - pitch - 3):
                raw[pos] = 0
    return dims, bytes(raw)


class Lanes(unittest.TestCase):
    def test_moving_cuts_and_frame_reuse(self):
        rng = random.Random(116)
        with tempfile.TemporaryDirectory() as tmp:
            batch, path, image = (Path(tmp) / f for f in ("batch", "raw", "out"))
            for w, h, c, workers in [(1, 1, 4, 7), (13, 11, 3, 16), (1, 2054, 3, 2),
                                     (768, 147, 3, 2), (513, 439, 4, 7), (128, 1024, 3, 6)]:
                dims = w, h, c
                blobs = [rng.randbytes(k * w * c) for k in baseline(h, min(workers, h))]
                frames = [b"".join(v if i % 2 == phase else bytes(len(v))
                                   for i, v in enumerate(blobs)) for phase in (0, 1)]
                frames.extend([b"".join(blobs), frames[0]])
                batch.write_bytes(b"".join(frames))
                for mode in range(3):
                    with self.subTest(dims=dims, workers=workers, mode=mode):
                        calls = invoke("stripes-lanes", dims, workers, batch, 4, mode, inplace=True)
                        for pixels, (png, *_) in zip(frames, calls, strict=True):
                            path.write_bytes(pixels)
                            serial = run.invoke("stripes-lanes", "encode", dims, workers, path, mode)[0]
                            self.assertEqual(png, serial)
                            if mode == 0:
                                full = run.invoke("stripes-majority", "encode", dims, workers, path, 4096)[0]
                                self.assertEqual(png, full)
                            rows = run.invoke("rattle-png", "filter", dims, 6, path)[0]
                            self.assertEqual(run.residuals(png, dims), rows)
                            got = [len(data) // (w*c + 1) for _, data in parts(png, dims)]
                            self.assertEqual(got, predict(pixels, dims, workers, mode))
                            if w == 768 and pixels == frames[0] and mode:
                                self.assertEqual(got, [69, 78])
                            if pixels == frames[0]:
                                image.write_bytes(png)
                                for codec in run.CODECS:
                                    result = run.invoke(codec, "decode", dims, 6, image)[0]
                                    self.assertEqual(result, pixels)

    def test_guard_can_still_retry(self):
        dims, raw = retry_frame()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "raw"
            path.write_bytes(raw)
            png = invoke("stripes-guarded", dims, 2, path, 1, 0, inplace=True)[0][0]
            self.assertEqual(png, run.invoke("stripes-majority", "encode", dims, 2, path, 4096)[0])
            (_, _), (last, rows) = parts(png, dims)
            sample = rows[1::512]
            self.assertGreater(sample.count(0), len(sample) // 12)
            self.assertGreater(len(last) - 12, len(rows) - len(rows) // 8)

    def test_small_destination_retry_and_diagnostics(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "raw"
            dims = 512, 160, 3
            path.write_bytes(random.Random(188).randbytes(512 * 160 * 3))
            result = invoke("stripes-lanes", dims, 2, path, 1, 10, inplace=True)[0]
            png, ns, _, _, setup, one, two = result
            self.assertTrue(0 < setup < ns and one > 0 and two > 0)
            self.assertEqual(png, run.invoke("stripes-majority", "encode", dims, 2, path, 4096)[0])
            (_, _), (last, rows) = parts(png, dims)
            # The emitted fragment alone exceeds the initial destination.
            self.assertGreater(len(last) - 12, len(rows) - len(rows) // 8)


if __name__ == "__main__":
    unittest.main()
