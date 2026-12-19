"""Compare DEFLATE policies on identical Paeth inputs and complete PNG encodes."""
import argparse
import csv
import os
import random
from pathlib import Path
import sys
import tempfile

from build import INITIAL

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run
from compare import order

CONTROLS = {f"level-{n}": ("rattle-png", n) for n in (1, 2, 3, 6)}
# Custom drivers always use the level 6 zlib header. Search policy replaces effort.
DRIVERS = {**CONTROLS, **{p: (p, 6) for p in INITIAL}}
FOLLOWUP = {p: DRIVERS[p] for p in ("level-1", "level-6", "stride", "seeded")}
FOLLOWUP["carry"] = ("carry", 6)
FIELDS = ("group", "image", "width", "height", "channels", "operation", "policy",
          "round", "ns", "base_kib", "peak_kib", "bytes", "input_sha256", "output_sha256")


def sample(folder, group, name, dims, pixels, rounds, drivers=DRIVERS):
    raw, filtered, png = [folder / n for n in ("pixels", "rows", "encoded")]
    raw.write_bytes(pixels)
    rows = run.invoke("rattle-png", "filter", dims, 6, raw)[0]
    filtered.write_bytes(rows)
    sources = {"compress": (filtered, run.digest(rows)), "encode": (raw, run.digest(pixels))}
    expected = {}
    for policy, (driver, level) in drivers.items():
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
            for policy in order(list(drivers), i):
                driver, level = drivers[policy]
                data, ns, base, peak = run.invoke(driver, op, dims, level, source)
                if run.digest(data) != expected[op, policy]:
                    raise ValueError((name, policy, op, i))
                yield (group, name, *dims, op, policy, i + 1, ns, base, peak, len(data),
                       digest, expected[op, policy])


def stress_cases():
    """Check the cost of missed matches on inputs outside the tuning set."""
    rng = random.Random(635)
    # The same random RGB scanline repeated, with filtered strides either
    # divisible by eight or one byte out of phase. Vary the first byte of
    # each pixel between rows to avoid a trivial all-zero Paeth residual.
    for width in (1021, 1024):
        row = bytearray(rng.randbytes(width * 3))
        data = bytearray()
        for i in range(512):
            row[0::3] = bytes([i % 256]) * width
            data.extend(row)
        yield f"bands-{width}", "bands", (width, 512, 3), data
    w, h = 1024, 512
    tile = rng.randbytes(64 * 64 * 4)
    rgba = bytearray()
    for y in range(h):
        start = (y % 64) * 64 * 4
        line = tile[start:start + 64 * 4]
        for x in range(w // 64):
            rgba.extend(line if (x + y // 64) % 3 else bytes(64 * 4))
    yield "tiles", "transparent", (w, h, 4), rgba
    # Each filtered row is 2,992 bytes. A full match advances by 258,
    # changing the sampling phase even when the row size is divisible by eight.
    rgb = rng.randbytes(997 * 3 * 5)
    yield "periodic", "five-rows", (997, 500, 3), rgb * 100


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    images = parser.add_mutually_exclusive_group()
    images.add_argument("--photos", type=Path)
    images.add_argument("--stress", action="store_true")
    images.add_argument("--smoke", action="store_true")
    parser.add_argument("--carry", action="store_true", help="repeat with distance reuse and controls")
    parser.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    parser.add_argument("--rounds", type=int)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    drivers = FOLLOWUP if args.carry else DRIVERS
    if args.rounds is None:
        args.rounds = 2 * len(drivers) if args.carry else len(drivers)
    if args.rounds < 1 or args.output.exists() or args.cpu not in os.sched_getaffinity(0):
        parser.error("choose a positive round count, a new file and an allowed CPU")
    os.sched_setaffinity(0, {args.cpu})
    print(f"CPU {args.cpu}, {args.rounds} rounds", flush=True)
    with tempfile.TemporaryDirectory() as tmp, tempfile.NamedTemporaryFile(
        "w", dir=args.output.parent, newline=""
    ) as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(FIELDS)
        cases = stress_cases() if args.stress else run.cases(args.smoke, args.photos)
        for case in cases:
            print(*case[:2], flush=True)
            writer.writerows(sample(Path(tmp), *case, args.rounds, drivers))
        f.flush()
        os.link(f.name, args.output)


if __name__ == "__main__":
    main()
