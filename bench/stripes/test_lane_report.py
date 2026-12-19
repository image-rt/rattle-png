"""Check diagnostic aggregation and pairing of guarded destinations."""
from contextlib import redirect_stdout
from io import StringIO
import unittest

from lane_report import noise, trace
from measure_team import GUARDED, PHOTOS, binary, command
from team_report import summarize
from test_team_report import fixtures


class Diagnostics(unittest.TestCase):
    def test_worker_medians_before_max(self):
        rows = []
        for name in PHOTOS:
            for policy in ("fixed", "eager", "selective"):
                for i in range(1, 4):
                    sample = dict(policy=policy, image=name, round=i, ns=50000, setup=5000)
                    sample.update({f"lane{j}": 20000 if j == i else 10000 for j in range(7)})
                    rows.append(sample)
        out = StringIO()
        with redirect_stdout(out):
            trace(rows)
            for broken in ([], rows[1:], rows + rows[:1]):
                with self.assertRaises(ValueError):
                    trace(broken)
        self.assertIn("fixed,all,5.0,10.0,10.0,0.0,50.0", out.getvalue())

    def test_noise_checks_duplicates_sizes_and_frames(self):
        rows = [dict(driver=d, frame=j, round=1, ns=500000, peak_kib=1024, bytes=50)
                for d in ("stripes-lanes", "stripes-majority", "stripes-guarded") for j in range(1, 5)]
        with redirect_stdout(StringIO()):
            noise(rows)
            for broken in ([], rows[1:], rows + rows[-1:], [dict(rows[0], bytes=99)] + rows[1:]):
                with self.assertRaises(ValueError):
                    noise(broken)

    def test_guarded_outputs_must_match(self):
        rows = list(fixtures(GUARDED))
        with redirect_stdout(StringIO()):
            summarize(rows)
            for code, name in enumerate(("fixed", "eager", "selective")):
                label = "inplace-guarded-" + name
                self.assertEqual(command(binary(label)), ("stripes-guarded", (code,)))
                with self.assertRaisesRegex(ValueError, "changed output"):
                    summarize(dict(r, output_sha256="changed") if r["driver"] == label else r
                              for r in rows)


if __name__ == "__main__":
    unittest.main()
