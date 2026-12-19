"""Exercise stripe sampling and reports on a small generated input."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
import unittest

import report as stripe_report
import measure


class Report(unittest.TestCase):
    def test_both_layouts(self):
        dims = (1, 1, 3)
        run = measure.run
        header = run.png_header(dims)
        for parts in [[b"abcd"], [b"a", b"", b"bcd"]]:
            chunks = b"".join(run.chunk(b"IDAT", data) for data in parts)
            self.assertEqual(measure.stream(header + chunks + run.chunk(b"IEND"), dims), b"abcd")

    def test_sample_validation(self):
        keys = "group image operation driver threads round ns base_kib peak_kib bytes input_sha256"
        with tempfile.TemporaryDirectory() as tmp:
            case = next(iter(measure.run.cases(True, None)))
            samples = [dict(zip(keys.split(), row)) for row in measure.sample(Path(tmp), *case, 2)]
        self.assertEqual(len(samples), 22)
        with redirect_stdout(StringIO()) as output:
            stripe_report.summarize(samples)
            self.assertIn("| small | stripes | 16 |", output.getvalue())
            for bad in (samples[:-1], samples * 2, [dict(samples[0], input_sha256="bad"), *samples[1:]],
                        [dict(samples[0], bytes=1), *samples[1:]]):
                with self.assertRaises(ValueError):
                    stripe_report.summarize(bad)


if __name__ == "__main__":
    unittest.main()
