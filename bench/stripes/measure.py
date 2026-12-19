"""Time a single image across builds and thread counts. Inherits CPU affinity."""
import argparse
import csv
import os
from pathlib import Path
import sys
import tempfile
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run
from compare import order

ENCODERS = [("original", 1), ("paeth", 1), ("rattle-png", 1)] + [
    ("stripes", n) for n in (1, 2, 4, 8, 16)
]


def sample(folder, group, name, dims, pixels, rounds):
    raw, filtered, png = [folder / n for n in ("pixels", "filtered", "encoded")]
    raw.write_bytes(pixels)
    expected = {}
    for driver, workers in ENCODERS:
        arg = workers if driver == "stripes" else 6
        image = run.invoke(driver, "encode", dims, arg, raw)[0]
        if driver == "original":
            reference = image
            rows = run.residuals(image, dims)
            filtered.write_bytes(rows)
        if workers == 1 and image != reference:
            raise ValueError((driver, name, "serial bytes changed"))
        if run.residuals(image, dims) != rows:
            raise ValueError((driver, workers, name, "Paeth mismatch"))
        png.write_bytes(image)
        if run.invoke("image-png", "decode", dims, 6, png)[0] != pixels:
            raise ValueError((driver, workers, name, "wrong pixels"))
        expected[driver, workers] = run.digest(image)
    row_hash = run.digest(rows)
    raw_hash = run.digest(pixels)
    for i in range(rounds):
        for driver, workers in order(ENCODERS, i):
            arg = workers if driver == "stripes" else 6
            image, ns, base, peak = run.invoke(driver, "encode", dims, arg, raw)
            if run.digest(image) != expected[driver, workers]:
                raise ValueError((driver, workers, name, i))
            yield (group, name, "encode", driver, workers, i + 1, ns, base, peak, len(image), raw_hash)
        for driver in order(["paeth", "rattle-png"], i):
            data, ns, base, peak = run.invoke(driver, "filter", dims, 6, raw)
            if run.digest(data) != row_hash:
                raise ValueError((driver, name, "filter"))
            yield (group, name, "filter", driver, 1, i + 1, ns, base, peak, len(data), raw_hash)
        data, ns, base, peak = run.invoke("rattle-png", "compress", dims, 6, filtered)
        if zlib.decompress(data) != rows:
            raise ValueError((name, "compress"))
        yield (group, name, "compress", "rattle-png", 1, i + 1, ns, base, peak, len(data), row_hash)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    images = parser.add_mutually_exclusive_group()
    images.add_argument("--photos", type=Path)
    images.add_argument("--smoke", action="store_true")
    parser.add_argument("--rounds", type=int, default=8)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.rounds < 1 or args.output.exists():
        parser.error("use a positive round count and a new output file")
    print("CPUs", sorted(os.sched_getaffinity(0)), flush=True)
    with tempfile.TemporaryDirectory() as tmp, tempfile.NamedTemporaryFile(
        "w", dir=args.output.parent, newline=""
    ) as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["group", "image", "operation", "driver", "threads", "round", "ns",
                         "base_kib", "peak_kib", "bytes", "input_sha256"])
        for case in run.cases(args.smoke, args.photos):
            print(case[0], case[1], flush=True)
            writer.writerows(sample(Path(tmp), *case, args.rounds))
        f.flush()
        os.link(f.name, args.output)


if __name__ == "__main__":
    main()
