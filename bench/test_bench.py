"""Run after ./bench/build.sh."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
import unittest
import zlib

import report
import run
from test_png import scanlines


class Benchmark(unittest.TestCase):
    def test_rotation(self):
        for position in range(4):
            self.assertCountEqual([run.order(i)[position] for i in range(8)], run.CODECS * 2)
        for i in range(4):
            self.assertEqual(run.order(i), run.order(i + 4)[::-1])

    def test_reject_corrupt_or_unfiltered(self):
        dims = (2, 2, 3)
        start = run.png_header(dims)
        rows = scanlines(bytes(range(12)), *dims, [4])
        body = zlib.compress(rows)
        png = start + run.chunk(b"IDAT", body[:3]) + run.chunk(b"IDAT", body[3:]) + run.chunk(b"IEND")
        self.assertEqual(run.residuals(png, dims), rows)
        corrupt = bytearray(png)
        corrupt[-13] ^= 1
        for data in (corrupt, png[:-1], png + b"x", start + run.chunk(b"IDAT", zlib.compress(
                bytes(len(rows)))) + run.chunk(b"IEND")):
            with self.assertRaises(ValueError):
                run.residuals(data, dims)

    def test_real_drivers(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            samples = []
            for group, name, dims, raw in run.cases(True, None):
                expected = scanlines(raw, *dims, [4])
                for level in (1, 6):
                    rows = list(run.measure(group, name, dims, raw, level, 2, directory))
                    self.assertEqual(len(rows), 16)
                    self.assertEqual(run.residuals((directory / "shared.png").read_bytes(), dims),
                                     expected)
                    for sample in rows:
                        record = dict(zip(run.FIELDS, sample))
                        self.assertGreater(record["base_kib"], 0)
                        self.assertGreaterEqual(record["peak_kib"], record["base_kib"])
                        if level == 6:
                            samples.append(record)
            with redirect_stdout(StringIO()) as output:
                report.summarize(samples)
                for codec in run.CODECS:
                    self.assertIn(f"| small | 2 | {codec} |", output.getvalue())
                for bad in (samples[:-1], samples * 2, [dict(samples[0], input_sha256="bad"),
                                                       *samples[1:]]):
                    with self.assertRaises(ValueError):
                        report.summarize(bad)


if __name__ == "__main__":
    unittest.main()
