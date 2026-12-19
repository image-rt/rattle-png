"""Build historical drivers in temporary Bazel packages without checking out another branch."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

from run import BUILD, ROOT

REVISIONS = {
    "original": "fd345f6",
    "byte": "275129b",
    "four": "4415018",
    "sliced": "4dd570e",
    "paeth": "baa2be0",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--avx512", action="store_true")
    args = parser.parse_args()
    os.chdir(ROOT)
    local = ROOT.parent / "rattle/rattle/build/bazel"
    bazel = os.environ.get("BAZEL") or (local if local.is_file() else "bazel")
    BUILD.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT, prefix="bench_history_") as tmp:
        targets = {}
        for name, revision in REVISIONS.items():
            prefix = Path(tmp).relative_to(ROOT) / name
            prefix.mkdir()
            source = subprocess.check_output(
                ["git", "archive", revision, "png", "pngcodec", "bench"]
            )
            subprocess.run(["tar", "-x", "-C", prefix], input=source, check=True)
            for package in ("pngcodec", "bench"):
                build = prefix / package / "BUILD.bazel"
                build.write_text(build.read_text().replace('"//png', f'"//{prefix}/png'))
            targets[name] = str(prefix / "bench")
        subprocess.run([bazel, "build", *[f"//{p}:driver" for p in targets.values()]], check=True)
        for name, package in targets.items():
            subprocess.run(["install", "-m", "755", Path("bazel-bin") / package / "driver",
                            BUILD / name], check=True)
        if args.avx512:
            driver = targets["paeth"]
            subprocess.run([bazel, "build", f"//{driver}:driver", "--define=variant=assembly"],
                           check=True)
            subprocess.run(["install", "-m", "755", Path("bazel-bin") / driver / "driver",
                            BUILD / "avx512"], check=True)


if __name__ == "__main__":
    main()
