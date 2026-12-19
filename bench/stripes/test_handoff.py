"""Exercise the two completion protocols after the lean and handoff builds."""
import math
import os
from pathlib import Path
import random
import tempfile
import unittest

from series import invoke
from test_lanes import retry_frame


class Handoff(unittest.TestCase):
    def test_order_and_restarts(self):
        rng = random.Random(845)
        dims, retry = retry_frame()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "frames"
            for shape, n, count in [((1, 1, 3), 7, 1), ((7, 5, 4), 16, 121),
                                    (dims, 2, 9), ((129, 177, 4), 7, 16),
                                    ((512, 512, 3), 16, 7)]:
                size = math.prod(shape)
                frames = [rng.randbytes(size) for _ in range(count)]
                if shape == dims:
                    frames[1:4] = [retry, bytes(size), retry]
                path.write_bytes(b"".join(frames))
                baseline = invoke("stripes-lean", shape, n, path, count, 15, inplace=True)
                for code in (0, 1, 10, 11):
                    with self.subTest(shape=shape, n=n, code=code):
                        calls = invoke("stripes-handoff", shape, n, path, count, code, inplace=True)
                        for prior, call in zip(baseline, calls, strict=True):
                            self.assertEqual(prior[0], call[0])
                            if code >= 10:
                                self.assertEqual(len(call), 6 + 2 * min(shape[1], n))
                                self.assertTrue(0 <= call[4] <= call[5] <= call[1])
                                self.assertTrue(all(0 <= t <= call[1] for t in call[6:]))

    def test_child_affinity_only(self):
        before = os.sched_getaffinity(0)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "frames"
            path.write_bytes(bytes(3 * 3 * 4))
            for cores in ((min(before),) * 2, (min(before),), (max(before) + 1, min(before))):
                with self.assertRaises(ValueError):
                    invoke("stripes-handoff", (1, 3, 3), 2, path, 4, 1, inplace=True, cores=cores)
            n = min(3, len(before))
            calls = invoke("stripes-handoff", (1, 3, 3), n, path, 4, 1,
                           inplace=True, cores=sorted(before)[:n])
            self.assertEqual(len(calls), 4)
            self.assertEqual(before, os.sched_getaffinity(0))


if __name__ == "__main__":
    unittest.main()
