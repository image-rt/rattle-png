"""Verify timing aggregation and reject mismatched or incomplete runs."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
import unittest

import report
import measure


class Report(unittest.TestCase):
    def test_checked_driver_matrix(self):
        for drivers in (measure.DRIVERS, measure.FOLLOWUP):
            with self.subTest(policies=list(drivers)):
                self.check_matrix(drivers)

    def check_matrix(self, drivers):
        case = next(iter(measure.run.cases(True, None)))
        with tempfile.TemporaryDirectory() as tmp:
            samples = [dict(zip(measure.FIELDS, row))
                       for row in measure.sample(Path(tmp), *case, 2, drivers)]
        self.assertEqual(len(samples), len(drivers) * 4)
        with redirect_stdout(StringIO()) as output:
            report.summarize(samples)
            for name in drivers:
                self.assertIn(f"| {name} |", output.getvalue())
            with self.assertRaises(ValueError):
                report.summarize(samples[:-1])
            with self.assertRaises(ValueError):
                report.summarize(samples * 2)
            for field in ("input_sha256", "output_sha256", "policy", "round", "bytes", "ns"):
                with self.subTest(field=field), self.assertRaises(ValueError):
                    report.summarize([dict(samples[0], **{field: 0}), *samples[1:]])


if __name__ == "__main__":
    unittest.main()
