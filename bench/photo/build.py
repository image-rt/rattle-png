"""Build experimental single-threaded encoders against the ordinary zlib contracts."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

INITIAL = ("literals", "sampled", "sparse", "plain", "dense", "quick", "phased", "seeded", "stride")

POLICIES = INITIAL + ("carry", "adaptive")

ROOT = Path(__file__).resolve().parents[2]
RATTLE = ROOT.parent / "rattle"
REV = "3237c1496bb7566637d2bacf51c67d8c984d4e56"


def edit(path, old, new):
    source = path.read_text()
    if source.count(old) != 1:
        raise ValueError((path, old))
    path.write_text(source.replace(old, new))


def prepare(folder, policy):
    archive = subprocess.check_output([
        "git", "-C", RATTLE, "archive", REV + ":rattle/examples/zlib", "variants/faster", "zip"
    ])
    subprocess.run(["tar", "-x", "-C", folder], input=archive, check=True)
    # Keep upstream zip and codec proofs intact. Only replace the DEFLATE call.
    codec = folder / "variants/faster"
    for crate in (codec, folder / "zip"):
        build = crate / "BUILD.bazel"
        build.write_text(build.read_text().replace('"//', '"@rattle//'))
    edit(codec / "BUILD.bazel", "@rattle//examples/zlib/deflate", "//bench/photo")
    edit(codec / "src/lib.rt", "use deflate::Kernels;", "")
    edit(codec / "src/lib.rt", "deflate::deflate(data, level, Kernels::None, out)",
         f"photo::deflate(data, out, photo::Policy::{policy})")
    edit(folder / "zip/BUILD.bazel", "@rattle//examples/zlib:codec", f"//{codec}:codec")
    for name in ("pngcodec", "bench"):
        target = folder / name
        for part in ("src", "proofs"):
            shutil.copytree(ROOT / name / part, target / part)
        shutil.copy(ROOT / name / "BUILD.bazel", target)
        edit(target / "BUILD.bazel", "@rattle//examples/zlib/zip", f"//{folder}/zip")
    edit(folder / "bench/BUILD.bazel", "//pngcodec", f"//{folder}/pngcodec")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adaptive", action="store_true", help="build only the adaptive study and its controls")
    args = parser.parse_args()
    os.chdir(ROOT)
    local = RATTLE / "rattle/build/bazel"
    bazel = os.environ.get("BAZEL") or (local if local.is_file() else "bazel")
    output = ROOT / ".work/bench"
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT, prefix="photo_") as tmp:
        root = Path(tmp).relative_to(ROOT)
        drivers = {"rattle-png": Path("bench/driver")}
        policies = ("stride", "carry", "adaptive") if args.adaptive else POLICIES
        for name in policies:
            folder = root / name
            folder.mkdir()
            prepare(folder, name.title())
            drivers[name] = folder / "bench/driver"
        targets = [f"//{p.parent}:driver" for p in drivers.values()]
        subprocess.run([bazel, "build", *targets], check=True)
        for name, path in drivers.items():
            subprocess.run(["install", "-m", "755", Path("bazel-bin") / path, output / name],
                           check=True)


if __name__ == "__main__":
    main()
