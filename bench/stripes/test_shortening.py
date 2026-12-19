"""Exercise literal and match paths in the wide DEFLATE planner."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import random
import tempfile
import unittest

from measure_team import SHORTEN_DRIVERS, SHORTENING, command, placement
from series import invoke, run
from shortening_study import DRIVERS, SETS, by_choices, check, report, use_whole
from team_report import summarize
from test_team_report import fixtures


class Shortening(unittest.TestCase):
    def test_sample_boundaries(self):
        self.assertFalse(use_whole(b"\x04"))
        self.assertTrue(use_whole(b"\x04\xfd"))
        self.assertFalse(use_whole(b"\x04\xfc"))
        self.assertFalse(use_whole(b"\x04\x04"))
        # Sample the first residual and then every 64th byte.
        self.assertTrue(use_whole(b"\x04" + bytes(64) + b"\x07"))
        self.assertFalse(use_whole(b"\x04" + bytes(64) + b"\x08"))
        self.assertTrue(use_whole(b"\x04\x80" + bytes(256)))

    def test_match_choices_and_pixel_recovery(self):
        rng = random.Random(8230)
        with tempfile.TemporaryDirectory() as tmp:
            for c in (3, 4):
                dims = 512, 512, c
                size = 512*64*c
                smooth = rng.randbytes(size).translate(bytes(i & 3 for i in range(256)))
                rough = rng.randbytes(size)
                result = check(Path(tmp), dims, (smooth + rough)*4)
                self.assertEqual(result[-1], "WS"*4)

    def test_long_matches_tails_and_workspace_reuse(self):
        rng = random.Random(8231)
        with tempfile.TemporaryDirectory() as tmp:
            raw, batch, png = (Path(tmp)/name for name in ("raw", "batch", "png"))
            for dims, n in [((1, 1, 3), 8), ((1365, 15, 3), 1), ((1366, 63, 3), 3),
                            ((1024, 193, 4), 8), ((768, 512, 3), 8)]:
                w, h, c = dims
                noise = rng.randbytes(w*h*c)
                same = noise[:w*c] * h
                mixture = noise.translate(bytes(v & 15 for v in range(256)))
                frames = [mixture, same, noise, bytes(len(noise)), mixture]
                batch.write_bytes(b"".join(frames))
                outputs = {}
                for driver in SHORTEN_DRIVERS:
                    exe, (mode,) = command(driver)
                    calls = invoke(exe, dims, n, batch, len(frames), mode, inplace=True)
                    outputs[driver] = [call[0] for call in calls]
                    for source, encoded in zip(frames, outputs[driver], strict=True):
                        raw.write_bytes(source)
                        self.assertTrue(run.invoke(exe, "encode", dims, n, raw, mode)[0] == encoded)
                        png.write_bytes(encoded)
                        self.assertTrue(run.invoke("image-png", "decode", dims, 6, png)[0] == source)
                self.assertTrue(outputs["stripes-whole"] == outputs["stripes-whole4"])

    def test_timing_controls(self):
        for i in range(8):
            for driver in SHORTEN_DRIVERS:
                self.assertEqual(placement(driver, i), placement("inplace-pool4", i))
                self.assertEqual(command(driver)[1], (2,))
        rows = [dict(r, cpu_ns=1100) for r in fixtures(SHORTENING)]
        with redirect_stdout(StringIO()):
            summarize(rows)
            for row in rows:
                if row["driver"] == "inplace-whole4":
                    row["output_sha256"] += "different"
            with self.assertRaisesRegex(ValueError, "changed output"):
                summarize(rows)

    def test_cpu_groups_require_the_observed_png(self):
        rows = [dict(r, cpu_ns=90 if r["driver"] == "inplace-smooth" else 100) for r in fixtures(SHORTENING)]
        decisions = [dict(group="photos", image=r["image"], set="original", choices="WWWWSSSS",
                          input_sha256=r["image"], smooth=101, shift=101, shift_sha256=r["output_sha256"],
                          smooth_sha256=r["output_sha256"]) for r in rows
                     if r["driver"] == "inplace-smooth" and r["position"]]
        out = StringIO()
        with redirect_stdout(out):
            by_choices(decisions, rows)
            self.assertIn("1-4 24 24 -10.00%", out.getvalue())
            decisions[-1]["smooth_sha256"] = "different"
            with self.assertRaisesRegex(ValueError, "different choices"):
                by_choices(decisions, rows)

    def test_uniform_decisions_and_missing_rows(self):
        rows = [dict(group="photos", image="x", set=label, original=100, choices="W"*8,
                     **dict.fromkeys(DRIVERS, 101), **{d+"_sha256": "ok" for d in DRIVERS}) for label in SETS]
        with redirect_stdout(StringIO()):
            report(rows)
            for invalid in ([], rows[:-1], rows+rows[:1], rows[:-1]+[dict(rows[-1], choices="S"*7)],
                            rows[:-1]+[dict(rows[-1], whole_sha256="bad")]):
                with self.assertRaises(ValueError):
                    report(invalid)


if __name__ == "__main__":
    unittest.main()
