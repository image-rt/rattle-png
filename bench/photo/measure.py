"""Compare DEFLATE policies on identical Paeth inputs and complete PNG encodes."""
import argparse
import csv
import os
from pathlib import Path
import sys
import tempfile

from build import POLICIES

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run
from compare import order

CONTROLS = {f"level-{n}": ("rattle-png", n) for n in (1, 2, 3, 6)}
# Custom drivers always use the level 6 zlib header. Search policy replaces effort.
DRIVERS = {**CONTROLS, **{p: (p, 6) for p in POLICIES}}
FIELDS = ("group", "image", "width", "height", "channels", "operation", "policy",
          "round", "ns", "base_kib", "peak_kib", "bytes", "input_sha256", "output_sha256")


def sample(folder, group, name, dims, pixels, rounds):
    raw, filtered, png = [folder / n for n in ("pixels", "rows", "encoded")]
    raw.write_bytes(pixels)
    rows = run.invoke("rattle-png", "filter", dims, 6, raw)[0]
    filtered.write_bytes(rows)
    sources = {"compress": (filtered, run.digest(rows)), "encode": (raw, run.digest(pixels))}
    expected = {}
    for policy, (driver, level) in DRIVERS.items():
        stream = run.invoke(driver, "compress", dims, level, filtered)[0]
        if len(stream) > len(rows) + 5 * (len(rows) // 65535 + 1) + 6:
            raise ValueError((name, policy, "bound exceeded"))
        image = run.invoke(driver, "encode", dims, level, raw)[0]
        if image != run.png_header(dims) + run.chunk(b"IDAT", stream) + run.chunk(b"IEND"):
            raise ValueError((name, policy, "different compressed bytes"))
        if run.residuals(image, dims) != rows:
            raise ValueError((name, policy, "different filtered rows"))
        png.write_bytes(image)
        if run.invoke("image-png", "decode", dims, 6, png)[0] != pixels:
            raise ValueError((name, policy, "different pixels"))
        expected["compress", policy] = run.digest(stream)
        expected["encode", policy] = run.digest(image)
    for i in range(rounds):
        for op in order(list(sources), i):
            source, digest = sources[op]
            for policy in order(list(DRIVERS), i):
                driver, level = DRIVERS[policy]
                data, ns, base, peak = run.invoke(driver, op, dims, level, source)
                if run.digest(data) != expected[op, policy]:
                    raise ValueError((name, policy, op, i))
                yield (group, name, *dims, op, policy, i + 1, ns, base, peak, len(data),
                       digest, expected[op, policy])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    images = parser.add_mutually_exclusive_group()
    images.add_argument("--photos", type=Path)
    images.add_argument("--smoke", action="store_true")
    parser.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    parser.add_argument("--rounds", type=int, default=len(DRIVERS))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.rounds < 1 or args.output.exists() or args.cpu not in os.sched_getaffinity(0):
        parser.error("choose a positive round count, a new file and an allowed CPU")
    os.sched_setaffinity(0, {args.cpu})
    print(f"CPU {args.cpu}, {args.rounds} rounds", flush=True)
    with tempfile.TemporaryDirectory() as tmp, tempfile.NamedTemporaryFile(
        "w", dir=args.output.parent, newline=""
    ) as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(FIELDS)
        for case in run.cases(args.smoke, args.photos):
            print(*case[:2], flush=True)
            writer.writerows(sample(Path(tmp), *case, args.rounds))
        f.flush()
        os.link(f.name, args.output)


if __name__ == "__main__":
    main()
