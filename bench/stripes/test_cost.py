"""Exercise literal runs and suffix costs after building the three --cost drivers."""
from contextlib import redirect_stdout
from io import StringIO
import math
from pathlib import Path
import random
import tempfile
import unittest

from measure_team import COST, COST_BINARIES, binary, command
from series import invoke, run
from team_report import summarize
from test_lanes import retry_frame
from test_team_report import fixtures


class Cost(unittest.TestCase):
    def compare(self, dims, workers, frames):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "frames"
            png = Path(tmp) / "out.png"
            path.write_bytes(b"".join(frames))
            expected = None
            for exe in ("stripes-handoff", *COST_BINARIES):
                calls = invoke(exe, dims, workers, path, len(frames), 1, inplace=True)
                encoded = [r[0] for r in calls]
                if expected is None:
                    expected = encoded
                    for image, raw in zip(encoded, frames, strict=True):
                        png.write_bytes(image)
                        self.assertEqual(run.invoke("image-png", "decode", dims, 6, png)[0], raw)
                else:
                    for i, (actual, ref) in enumerate(zip(encoded, expected, strict=True)):
                        self.assertTrue(actual == ref, (exe, dims, workers, i))

    def test_part_boundaries_and_tails(self):
        rng = random.Random(271)
        # Filtered RGB rows straddle 4096 bytes. Exercise all four tail
        # residues as well as the long-match and no-match paths.
        for w, h, c, workers in [(1, 1, 4, 7), (1364, 17, 3, 1), (1365, 17, 3, 1),
                                  (1366, 17, 3, 1), (513, 334, 4, 7), (768, 512, 3, 7)]:
            dims = w, h, c
            noise = rng.randbytes(math.prod(dims))
            mixed = noise.translate(bytes(i & 15 for i in range(256)))
            self.compare(dims, workers, [noise, mixed, bytes(len(noise)), mixed])

    def test_retry(self):
        dims, raw = retry_frame()
        self.compare(dims, 2, [raw, bytes(len(raw)), raw])

    def test_measurement_requires_handoff_and_identical_bytes(self):
        for driver, _ in COST["cost"][2:]:
            name = binary(driver)
            exe = "stripes-handoff" if driver.endswith("-free") else name
            self.assertEqual(command(name), (exe, (1,)))
        rows = [dict(r, cpu_ns=1500) for r in fixtures(COST)]
        with redirect_stdout(StringIO()):
            summarize(rows)
            with self.assertRaisesRegex(ValueError, "missing CPU"):
                summarize(fixtures(COST))
            with self.assertRaisesRegex(ValueError, "changed output"):
                summarize(dict(r, output_sha256="bad") if r["driver"] == "inplace-handoff-free"
                          else r for r in rows)


if __name__ == "__main__":
    unittest.main()
