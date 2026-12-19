"""Run after building both photo and stripe drivers with --adaptive."""
import random
import unittest

import test_stripes


class LevelOne(test_stripes.Stripes):
    driver = "stripes-one"
    level = 1


class Adaptive(test_stripes.Stripes):
    driver = "stripes-adaptive"
    serial = "adaptive"

    def test_partial_and_full_matches_across_stripes(self):
        rng = random.Random(481)
        for w in (997, 998):
            raw = rng.randbytes(w * 3 * 5) * 50
            self.check_image((w, 250, 3), raw, (1, 2, 3, 4, 8))

    def test_content_changes_within_stripes(self):
        rng = random.Random(178)
        data = rng.randbytes(960 * 4 * 3) * 60
        data += rng.randbytes(960 * 4 * 180)
        data += rng.randbytes(960 * 4 * 7) * 26
        self.check_image((960, 542, 4), data, (1, 2, 5, 8))


if __name__ == "__main__":
    unittest.main()
