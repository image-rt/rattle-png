"""Validate the two interleaved experiment matrices and worker dispatch."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import random
import tempfile
import unittest

import adaptive_report
import adaptive
from adaptive import run


class AdaptiveStudy(unittest.TestCase):
    def test_matrix(self):
        case = next(iter(run.cases(True, None)))
        for variants in (adaptive.VARIANTS, adaptive.AUTO):
            fields = adaptive.FIELDS + (("workers",) if variants == adaptive.AUTO else ())
            with tempfile.TemporaryDirectory() as tmp:
                rows = [dict(zip(fields, row)) for row in
                        adaptive.sample(Path(tmp), *case, 2, variants)]
            self.assertEqual(len(rows), len(variants) * 2)
            with redirect_stdout(StringIO()) as output:
                adaptive_report.summarize(rows)
                self.assertIn("| adaptive | 1 |", output.getvalue())
                if variants == adaptive.AUTO:
                    self.assertIn("| adaptive | auto 1 |", output.getvalue())
                for broken in (rows[:-1], rows * 2, [dict(rows[0], workers=90), *rows[1:]],
                               [dict(rows[0], input_sha256="bad"), *rows[1:]],
                               [dict(rows[0], output_sha256="bad"), *rows[1:]]):
                    with self.assertRaises(ValueError):
                        adaptive_report.summarize(broken)

    def check_dispatch(self, width, height, raw, count):
        dims = width, height, 4
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pixels"
            path.write_bytes(raw)
            result = run.invoke("stripes-adaptive", "encode", dims, 0, path)[0]
            self.assertEqual(run.residuals(result, dims),
                             run.invoke("rattle-png", "filter", dims, 6, path)[0])
            self.assertEqual(adaptive.workers(result, dims), count)
            fixed = run.invoke("stripes-adaptive", "encode", dims, count, path)[0]
            self.assertEqual(result, fixed)

    def test_worker_thresholds(self):
        for height, count in [(127, 1), (128, 2), (255, 2), (256, 3), (511, 3),
                              (512, 4), (4095, 4), (4096, 8)]:
            with self.subTest(height=height):
                # Distinct row prefixes avoid the periodicity override.
                raw = bytearray(height * 4096)
                for i in range(height):
                    raw[i * 4096:i * 4096 + 2] = i.to_bytes(2, "big")
                self.check_dispatch(1024, height, raw, count)

    def test_periodicity_and_row_cap(self):
        rng = random.Random(614)
        tile = rng.randbytes(768 * 4 * 5)
        self.check_dispatch(768, 500, tile * 100, 1)
        # The same prefix alone cannot trigger the periodic override.
        self.check_dispatch(768, 500, tile * 20 + rng.randbytes(len(tile) * 80), 3)
        self.check_dispatch(262144, 1, bytes(1048576), 1)


if __name__ == "__main__":
    unittest.main()
