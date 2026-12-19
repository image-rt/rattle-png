"""Run after bench/stripes/build.py --avx512 on a compatible CPU."""
import unittest

import test_stripes


class Wide(test_stripes.Stripes):
    driver = "stripes-wide"
    serial = "serial-wide"


if __name__ == "__main__":
    unittest.main()
