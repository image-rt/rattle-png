"""Check second-wave transfers independently of the eight-stripe control."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import random
import tempfile
import unittest

from cost_study import windows
from grain_study import transfers, report
from measure_team import GRAIN, GRAIN_SMT, GRAIN_DRIVERS, assignment, placement
from series import invoke, run
from team_report import summarize
from test_shift import lengths, patterned
from test_team_report import fixtures


class Grain(unittest.TestCase):
    def test_index_walk(self):
        for n in (2, 4, 6, 8):
            for i in range(n):
                walk = [n + (i+2*step) % n for step in range(n//2)]
                self.assertEqual(walk[0], n+i)
                self.assertEqual(sorted(walk), list(range(n+i%2, 2*n, 2)))

    def test_reference_and_forced_ownership(self):
        rng = random.Random(8479)
        with tempfile.TemporaryDirectory() as folder:
            raw, batch, png = (Path(folder)/s for s in ("raw", "frames", "out"))
            cases = [(k, 19*k+1) for k in range(1, 17)]
            cases += [(8, h) for h in (1, 7, 8, 15, 16, 17, 512, 513)]
            for workers, height in cases:
                n = min(workers, height)
                m = 2*n if n in (2, 4, 6, 8) and height >= 2*n else n
                w, c = (389, 4) if height >= 512 else (91, 3 + height % 2)
                dims = w, height, c
                noise = rng.randbytes(w*height*c)
                inputs = [noise, bytes(len(noise)), patterned(w*c, lengths(height, m), (1, 2))]
                expected = []
                for pixels in inputs:
                    raw.write_bytes(pixels)
                    data = run.invoke("stripes-plain8", "encode", dims, m, raw, 2)[0]
                    png.write_bytes(data)
                    self.assertTrue(run.invoke("image-png", "decode", dims, 6, png)[0] == pixels)
                    expected.append(data)
                batch.write_bytes(b"".join(inputs+inputs[::-1]))
                for code in (12, 112, 212):
                    calls = invoke("stripes-grain", dims, workers, batch, 6, code, inplace=True)
                    for call, data in zip(calls, expected+expected[::-1], strict=True):
                        self.assertTrue(call[0] == data, (code, workers, dims))
                        owners = call[8::3]
                        self.assertEqual(len(owners), m)
                        self.assertEqual(owners[:n], tuple(range(n)))
                        for job, owner in enumerate(owners[n:]):
                            self.assertTrue(0 <= owner < n and owner % 2 == job % 2)
                            if code != 112:
                                self.assertEqual(owner, job if code == 12 else job % 2)

    def test_owner_trace(self):
        self.assertEqual(transfers("0123456701234567"), (0, 2))
        self.assertEqual(transfers("0123456701010101"), (6, 5))
        for bad in ("01234567", "1123456701234567", "0123456701234568", "0123456710234567"):
            with self.assertRaises(ValueError):
                transfers(bad)
        with self.assertRaisesRegex(ValueError, "incomplete size reference"):
            report([], [])

    def test_controls_and_matching_outputs(self):
        for study in (GRAIN, GRAIN_SMT):
            mask = "stripes-plain8" if study is GRAIN else "stripes-plain8-smt2"
            for trial in range(8):
                for driver in GRAIN_DRIVERS:
                    self.assertEqual(assignment(study, driver, trial), placement(mask, trial))
            rows = [dict(r, round=i, cpu_ns=1000, max_wait_ns=1,
                         output_sha256="split" if r["driver"].endswith("16") else r["output_sha256"])
                    for i in range(1, 13) for r in fixtures(study)]
            out = StringIO()
            with redirect_stdout(out):
                windows([rows], study)
                self.assertIn("inplace-paired16 inplace-take16 all_mean_ns", out.getvalue())
                self.assertIn("inplace-assist inplace-take16 p95_ns", out.getvalue())
                for driver in ("inplace-take16", "inplace-assist"):
                    with self.assertRaisesRegex(ValueError, "changed output"):
                        summarize([dict(r, output_sha256="wrong") if r["driver"] == driver else r
                                   for r in rows])


if __name__ == "__main__":
    unittest.main()
