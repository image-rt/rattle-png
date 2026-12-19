"""Verify leading literals against Shift 8 at reservation and input boundaries."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import random
import tempfile
import unittest

from cost_study import windows
from measure_team import COMBINED, COMBINED_DRIVERS, EMISSION, EMISSION_DRIVERS, command, placement
from series import invoke, run
from shortening_study import check_emission, related
from team_report import summarize
from test_lanes import retry_frame
from test_shift import lengths, patterned
from test_team_report import fixtures


class Emission(unittest.TestCase):
    def compare(self, dims, workers, frames, drivers=EMISSION_DRIVERS):
        with tempfile.TemporaryDirectory() as folder:
            batch, png = (Path(folder)/name for name in ("batch", "png"))
            batch.write_bytes(b"".join(frames))
            expected = None
            for driver in drivers:
                exe, (mode,) = command(driver)
                results = invoke(exe, dims, workers, batch, len(frames), mode, inplace=True)
                encoded = [r[0] for r in results]
                if expected is None:
                    expected = encoded
                    for image, pixels in zip(encoded, frames, strict=True):
                        png.write_bytes(image)
                        self.assertTrue(run.invoke("image-png", "decode", dims, 6, png)[0] == pixels)
                self.assertTrue(encoded == expected, (driver, dims, workers))

    def test_reservation_and_history_edges(self):
        rng = random.Random(8254)
        # Including the filter tag, each 341-pixel RGB row is one
        # reservation. Cross the 32 KiB history and 4 KiB part edges.
        for w, h, c in [(1, 1, 3), (340, 37, 3), (341, 36, 3), (342, 37, 3),
                        (1024, 32, 4), (1365, 9, 3), (1366, 10, 3)]:
            noise = rng.randbytes(w*h*c)
            mixed = noise.translate(bytes(v & 7 for v in range(256)))
            self.compare((w, h, c), 1, [mixed, noise, noise[:w*c]*h, bytes(len(noise)), mixed])

    def test_varying_matches_and_moving_cuts(self):
        rng = random.Random(8255)
        for w, h, c in [(389, 513, 4), (768, 512, 3)]:
            sizes = lengths(h, 8)
            noise = rng.randbytes(w*h*c)
            frames = [noise.translate(bytes(v & mask for v in range(256))) for mask in (1, 7, 31, 255)]
            frames.extend(patterned(w*c, sizes, active) for active in [(1, 2), (), (0, 1, 2)])
            self.compare((w, h, c), 8, frames + [frames[1]])
        dims, retry = retry_frame()
        self.compare(dims, 2, [retry, bytes(len(retry)), retry])

    def test_minimum_match_boundary(self):
        # On row zero Paeth predicts the preceding pixel's channel.
        # Invert it so repeated sequences have controlled lengths.
        rng = random.Random(8264)
        for c in (3, 4):
            dims = 16384, 1, c
            frames = []
            for length in (3, 4, 5, 7, 8, 258, 259):
                residuals = bytearray()
                while len(residuals) < dims[0]*c:
                    word = rng.randbytes(length)
                    residuals.extend(word + b"\x01" + word + b"\x02")
                pixels = residuals[:dims[0]*c]
                for i in range(c, len(pixels)):
                    pixels[i] = (pixels[i] + pixels[i-c]) & 255
                frames.append(bytes(pixels))
            self.compare(dims, 1, frames + frames[:1], COMBINED_DRIVERS)

    def test_planner_pairs(self):
        for trial in range(8):
            for driver in COMBINED_DRIVERS:
                self.assertEqual(placement(driver, trial), placement("inplace-pool4", trial))
                self.assertEqual(command(driver)[1], (2,))
        costs = {"inplace-shift4": 200, "inplace-lead-shift4": 150, "inplace-lead-min4": 120}
        rows = [dict(row, round=i, cpu_ns=costs.get(row["driver"], 100))
                for i in range(1, 17) for row in fixtures(COMBINED)]
        out = StringIO()
        with redirect_stdout(out):
            windows([rows], COMBINED)
            self.assertIn("inplace-shift4 inplace-lead-shift4 cpu_ns 1 -25.00%", out.getvalue())
            self.assertIn("inplace-lead-shift4 inplace-lead-min4 cpu_ns 1 -20.00%", out.getvalue())
            with self.assertRaisesRegex(ValueError, "complete rotations"):
                windows([[row for row in rows if row["round"] < 16]], COMBINED)
            for driver in ("inplace-lead-shift4", "inplace-min4", "inplace-lead-min4"):
                with self.assertRaisesRegex(ValueError, "changed output"):
                    summarize([dict(r, output_sha256="other") if r["driver"] == driver else r for r in rows])

    def test_archived_comparisons(self):
        dims = 342, 512, 3
        raw = random.Random(8256).randbytes(342*512*3)
        inputs = [("photos", "sample", dims, raw)]
        rows = []
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path = folder / "raw"
            for label, pixels in related(dims, raw, True):
                path.write_bytes(pixels)
                png = run.invoke("stripes-shift", "encode", dims, 8, path, 2)[0]
                rows.append(dict(group="photos", image="sample", set=label,
                                 input_sha256=run.digest(pixels), shift_sha256=run.digest(png)))
            self.assertEqual(check_emission(folder, inputs, rows), 4)
            for invalid in (rows + rows[:1], rows[:-1], [dict(rows[0], shift_sha256="bad"), *rows[1:]]):
                with self.assertRaises(ValueError):
                    check_emission(folder, inputs, invalid)
            with self.assertRaisesRegex(ValueError, "missing comparisons"):
                check_emission(folder, [], rows)

    def test_timing_and_output_identity(self):
        for trial in range(8):
            for driver in EMISSION_DRIVERS:
                self.assertEqual(placement(driver, trial), placement("inplace-pool4", trial))
                self.assertEqual(command(driver)[1], (2,))
        rows = [dict(row, cpu_ns=1100, round=i) for i in range(1, 13) for row in fixtures(EMISSION)]
        with redirect_stdout(StringIO()):
            windows([rows], EMISSION)
            for key in ("bytes", "output_sha256"):
                broken = [dict(row, **{key: 102}) if row["driver"] == "inplace-lead-tail" else row
                          for row in rows]
                with self.assertRaisesRegex(ValueError, "changed output"):
                    summarize(broken)


if __name__ == "__main__":
    unittest.main()
