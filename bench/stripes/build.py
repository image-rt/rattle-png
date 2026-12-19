"""Build the stripe experiment against an isolated copy of two pinned Rattle crates."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RATTLE = ROOT.parent / "rattle"
REV = "3237c1496bb7566637d2bacf51c67d8c984d4e56"


def git(*args):
    return subprocess.check_output(["git", "-C", RATTLE, *args])


def prepare(folder):
    archive = git("archive", REV + ":rattle/examples/zlib", "blocks", "deflate")
    subprocess.run(["tar", "-x", "-C", folder], input=archive, check=True)
    # Four implementation files are links to Rattle's third_party tree.
    for file in folder.rglob("*.rt"):
        if file.is_symlink():
            path = Path("rattle/examples/zlib") / file.relative_to(folder)
            target = os.path.normpath(path.parent / os.readlink(file))
            if not target.startswith("rattle/third_party/"):
                raise ValueError(target)
            file.unlink()
            file.write_bytes(git("show", REV + ":" + target))
    subprocess.run(["git", "apply", "--directory", folder, HERE / "fragment.patch"], check=True)
    for crate in ("blocks", "deflate"):
        build = folder / crate / "BUILD.bazel"
        text = "".join(line for line in build.read_text().splitlines(True) if "PROCESSOR" not in line)
        text = text.replace('"//', '"@rattle//')
        build.write_text(text.replace('"@rattle//examples/zlib/blocks"', f'"//{folder}/blocks"'))


def check_final_flag(folder, bazel):
    """The open-prefix proof must reject a final stored block."""
    path = folder / "blocks/src/lib.rt"
    text = path.read_text()
    marker = "write_stored(input, input.len(), input.len(), false, &mut sink)"
    if text.count(marker) != 1:
        raise RuntimeError("missing unique sync block")
    path.write_text(text.replace(marker, marker.replace("false", "true")))
    result = subprocess.run([bazel, "build", f"//{folder}/blocks"], stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    if result.returncode == 0 or f"{folder}/blocks/proofs/Blocks.antt:" not in result.stdout:
        raise RuntimeError(result.stdout)
    print("Rejected premature BFINAL in the stripe proof")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-proof", action="store_true")
    parser.add_argument("--single-idat", action="store_true",
                        help="build the original stripe framing control from git")
    args = parser.parse_args()
    os.chdir(ROOT)
    local = RATTLE / "rattle/build/bazel"
    bazel = os.environ.get("BAZEL") or (local if local.is_file() else "bazel")
    with tempfile.TemporaryDirectory(dir=ROOT, prefix="stripe_") as tmp:
        folder = Path(tmp).relative_to(ROOT)
        prepare(folder)
        driver = folder / "driver"
        for name in ("src", "proofs"):
            shutil.copytree(HERE / name, driver / name)
        shutil.copy(ROOT / "pngcodec/src/frame.rt", driver / "src")
        binary = "stripes"
        if args.single_idat:
            binary = "single-idat"
            for path in ("bench/stripes/src/main.rt", "pngcodec/src/frame.rt"):
                content = subprocess.check_output(["git", "show", "15fabfd:" + path])
                (driver / "src" / Path(path).name).write_bytes(content)
        template = (HERE / "BUILD.template").read_text()
        (driver / "BUILD.bazel").write_text(template.replace("PREFIX", str(folder)))
        subprocess.run([bazel, "build", f"//{driver}:stripes", "//bench:driver"], check=True)
        output = ROOT / ".work/bench"
        output.mkdir(parents=True, exist_ok=True)
        for path, name in [(driver / "stripes", binary), ("bench/driver", "rattle-png")]:
            subprocess.run(["install", "-m", "755", Path("bazel-bin") / path, output / name],
                           check=True)
        if args.check_proof:
            check_final_flag(folder, bazel)


if __name__ == "__main__":
    main()
