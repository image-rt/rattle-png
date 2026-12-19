"""Exercise the built CLI and its stdout/exit status contract."""
from pathlib import Path
import subprocess
import unittest

BIN = Path(__file__).resolve().parents[1] / "bazel-bin/cli/rpng"


def run(*args, data=b"", status=0):
    p = subprocess.run([BIN, *map(str, args)], input=data, capture_output=True, timeout=10)
    if p.returncode != status or (status and p.stdout):
        raise AssertionError((args, p.returncode, len(p.stdout), p.stderr[:200]))
    return p.stdout


class CLI(unittest.TestCase):
    def test_help(self):
        self.assertIn(b"encode", run("--help"))

    def test_pipe(self):
        red = bytes([255, 0, 0])
        image = run("encode", 1, 1, 3, 4, 6, data=red)
        self.assertEqual(run("decode", data=image), red)

    def test_invalid_arguments(self):
        for args in [(), ("bad",), ("encode",), ("decode", "extra"),
                     ("encode", -1, 1, 3, 4, 6), ("encode", 1, 1, 3, 4, 256),
                     ("encode", 1, 1, 3, 4, 6, "extra")]:
            with self.subTest(args=args):
                run(*args, status=2)

    def test_rejects_unsupported_settings_and_wrong_buffers(self):
        for w, h, c, f, level, n in [
            (1, 1, 3, 4, 6, 2), (1, 1, 3, 4, 6, 4), (0, 1, 3, 0, 0, 0),
            (1, 0, 3, 0, 0, 0), (1, 1, 2, 1, 1, 2), (1, 1, 4, 5, 6, 4),
            (1, 1, 4, 0, 11, 4), (1 << 31, 1, 3, 0, 0, 0),
        ]:
            with self.subTest(w=w, h=h, c=c, f=f, level=level, n=n):
                run("encode", w, h, c, f, level, data=bytes(n), status=2)
