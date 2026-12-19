"""Require proof rejection for invalid match sources and an inadequate size bound."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from build import ROOT, RATTLE, edit

MUTATIONS = (
    ("pairs", "at, at - distance, 0,", "at, at, 0,"),
    ("phased", "pos, pos - distance, 0,", "pos, pos, 0,"),
    ("deflate", "if size <= data.len() + 5 * (data.len() / 65535 + 1)", "if size <= out.len()"),
)


def main():
    os.chdir(ROOT)
    local = RATTLE / "rattle/build/bazel"
    bazel = os.environ.get("BAZEL") or (local if local.is_file() else "bazel")
    subprocess.run([bazel, "build", "//bench/photo"], check=True)
    for function, old, new in MUTATIONS:
        with tempfile.TemporaryDirectory(dir=ROOT, prefix="mutation_") as tmp:
            package = Path(tmp)
            for part in ("src", "proofs"):
                shutil.copytree(ROOT / "bench/photo" / part, package / part)
            shutil.copy(ROOT / "bench/photo/BUILD.bazel", package)
            edit(package / "src/lib.rt", old, new)
            result = subprocess.run([bazel, "build", f"//{package.name}:photo"],
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            if result.returncode == 0 or f"error: `{function}` has goals" not in result.stdout:
                raise RuntimeError(f"Unexpected result for {function}\n{result.stdout}")
            print(f"Rejected {function} mutation")


if __name__ == "__main__":
    main()
