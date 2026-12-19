"""Check index policies with both reference and persistent stripe encoders."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import random
import tempfile
import unittest

from index_study import STABLE, VARIANTS, report
from measure_team import ALTERNATING, INDEX, TUNING
from series import invoke, run
from team_report import summarize
from test_team_report import fixtures


class Index(unittest.TestCase):
    def test_persistent_and_reference_policies_agree(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw, batch, image = (Path(tmp) / name for name in ("raw", "batch", "out"))
            rng = random.Random(775)
            for w, h, c, n in [(17, 3, 3, 8), (257, 257, 4, 7), (768, 512, 3, 8)]:
                dims = w, h, c
                noise = rng.randbytes(w * h * c)
                mixed = noise.translate(bytes(i & 15 for i in range(256)))
                frames = [noise, mixed, bytes(len(noise)), mixed]
                batch.write_bytes(b"".join(frames))
                for driver in ("stripes-smallindex", "stripes-alternating", "stripes-stable"):
                    calls = invoke(driver, dims, n, batch, len(frames), 1, inplace=True)
                    for source, (png, *_) in zip(frames, calls, strict=True):
                        raw.write_bytes(source)
                        self.assertTrue(png == run.invoke(driver, "encode", dims, n, raw, 1)[0])
                        image.write_bytes(png)
                        self.assertEqual(run.invoke("image-png", "decode", dims, 6, image)[0], source)

    def test_timing_checks_worker_count_and_full_index_identity(self):
        for matrix in (INDEX, ALTERNATING):
            rows = [dict(r, cpu_ns=1100) for r in fixtures(matrix)]
            for row in rows:
                if row["driver"] in ("inplace-alternating", "inplace-smallindex"):
                    row["output_sha256"] += row["driver"]
            with redirect_stdout(StringIO()):
                summarize(rows)
                with self.assertRaisesRegex(ValueError, "changed output"):
                    summarize(dict(r, bytes=90) if r["driver"] == "inplace-packed" and r["threads"] == 8
                              else r for r in rows)

    def test_twelve_times_requires_both_thresholds(self):
        rows = [dict(r, cpu_ns=1000, ns=1_200_000 if r["threads"] == 1 else 100_000)
                for r in fixtures(TUNING)]
        for r in rows:
            if r["driver"] == "inplace-stable" and r["threads"] == 8:
                r["ns"] += int(r["image"] == "kodim01")
                r["bytes"] += int(r["image"] == "kodim02")
        out = StringIO()
        with redirect_stdout(out):
            summarize(rows)
        line = next(s for s in out.getvalue().splitlines() if s.startswith("| inplace-stable | 8 |"))
        self.assertIn("| 23 | 22 |", line)
        with redirect_stdout(StringIO()), self.assertRaisesRegex(ValueError, "incomplete"):
            report([], [], STABLE)

    def test_corpus_report_distinguishes_index_changes(self):
        ref = dict(group="photos", image="test", input_sha256="a", output_sha256="png",
                   policy="fixed", original=100, bytes=100)
        rows = [dict(ref, group=g, shape="1x1x3", position=0, driver=d, workers=n, peak_kib=7777,
                     output_sha256=d if d in ("stripes-smallindex", "stripes-alternating") else "png")
                for d, n in VARIANTS for g in ("photos", "cycle", "reverse", "mixed", "noise", "portrait")]
        with redirect_stdout(StringIO()):
            report(rows, [ref])
            with self.assertRaisesRegex(ValueError, "incomplete"):
                report(rows[:-1], [ref])
            with self.assertRaisesRegex(ValueError, "duplicate"):
                report(rows + rows[:1], [ref])
            with self.assertRaisesRegex(ValueError, "changed PNG"):
                report([dict(r, bytes=111) if r["driver"] == "stripes-packed" and r["workers"] == 8
                        else r for r in rows], [ref])


if __name__ == "__main__":
    unittest.main()
