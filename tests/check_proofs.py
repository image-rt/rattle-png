"""The unchanged library must build and each isolated mutation must fail its own proof."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT.parent / "rattle/rattle/build/bazel"
BAZEL = os.environ.get("BAZEL") or (LOCAL if LOCAL.is_file() else "bazel")
MUTATIONS = (
    ("crc.rt", "0xedb88320", "0xedb88321", "crc-bit"),
    ("crc.rt", "t0, 0, state >> 24, d", "t0, 0, state >> 23, d", "crc-four"),
    ("predict.rt", "corner <= sum", "corner < sum", "predict-paeth"),
    ("wide.rt", "simd_le(sum", "simd_lt(sum", "wide-predictors"),
    ("rows.rt", "wrapping_sub(p)", "wrapping_add(p)", "rows-filter_row"),
    ("rows.rt", "wrapping_add(p)", "wrapping_sub(p)", "rows-unfilter_row"),
)


def main():
    subprocess.run([BAZEL, "build", "//png"], cwd=ROOT, check=True)
    for file, old, new, function in MUTATIONS:
        with tempfile.TemporaryDirectory(prefix="mutation_", dir=ROOT) as tmp:
            package = Path(tmp)
            shutil.copytree(ROOT / "png", package, dirs_exist_ok=True)
            source = package / "src" / file
            code = source.read_text()
            if code.count(old) != 1:
                raise ValueError(f"Update the mutation for {function}")
            source.write_text(code.replace(old, new))
            proc = subprocess.run(
                [BAZEL, "build", f"//{package.name}:png"], cwd=ROOT,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            )
            # Automatic goals name the function. Explicit loop proofs point to
            # the failing tactic and the changed arithmetic in its context.
            diagnostic = f"error: `{function}` has goals" in proc.stdout
            if function == "crc-four":
                diagnostic = (f"{package.name}/proofs/Lib.antt:" in proc.stdout
                              and "word k.args.state" in proc.stdout
                              and "2 ^ 23" in proc.stdout)
            if file == "wide.rt":
                diagnostic = (f"{package.name}/proofs/Lib.antt:" in proc.stdout
                              and "paeth (get_or k.args.left" in proc.stdout
                              and "get_or k.cast.result" in proc.stdout)
            if file == "rows.rt":
                step = "wrapping_add-coded" if function == "rows-filter_row" else "wrapping_sub-raw"
                diagnostic |= all(s in proc.stdout for s in (
                    f"{package.name}/proofs/Lib.antt:", "goal fails", f"known.{step}.result"
                ))
            if proc.returncode == 0 or not diagnostic:
                raise RuntimeError(f"Expected proof failure for {function}\n{proc.stdout}")
            print(f"Rejected {function} mutation")


if __name__ == "__main__":
    main()
