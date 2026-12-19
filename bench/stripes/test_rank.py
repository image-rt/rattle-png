"""Check ranked CPU time independently of stripe completion order."""
from contextlib import redirect_stdout
from io import StringIO
import unittest

from rank_study import N, PHOTOS, report


class Rank(unittest.TestCase):
    def test_order_totals_and_halves(self):
        fields = {f"rank{i}": (i+1)*1000 for i in range(N)}
        fields.update({f"lag{i}": 0 for i in range(N)})
        fields.update({f"work{i}": (N-i)*1000 for i in range(N)})
        rows = [dict(round=t, image=name, input_sha256=name, output_sha256=name,
                     ns=11000, setup=1000, collected=10000, cpu_ns=36000, **fields)
                for t in (1, 2) for name in PHOTOS]
        out = StringIO()
        with redirect_stdout(out):
            report(rows, "kodim20")
        self.assertIn("kodim20 work_us 8.0 7.0 6.0 5.0 4.0 3.0 2.0 1.0", out.getvalue())
        self.assertIn("kodim20 mean_cpu_us max_cpu_us 4.5 8.0", out.getvalue())
        self.assertIn("11.0 4.5 8.0 4.5 8.0 1.0 24", out.getvalue())
        for bad in (rows[1:], rows + rows[:1], rows[:24], rows[:-1] + [dict(rows[-1], cpu_ns=35999)],
                    rows[:-1] + [dict(rows[-1], rank0=2000, rank1=1000)],
                    rows[:-1] + [dict(rows[-1], output_sha256="changed")]):
            with self.assertRaises(ValueError):
                report(bad)


if __name__ == "__main__":
    unittest.main()
