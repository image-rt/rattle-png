"""Measure one PNG encode with fixed and adaptive search at multiple thread counts."""
import argparse
import csv
import os
from pathlib import Path
import random
import tempfile

from measure import order, run, stress_cases
from stripes.measure import grid_cases

# label, worker count, binary, driver argument (level or worker count)
VARIANTS = [
    ("v0.1.0", 1, "original", 6),
    ("level-6", 1, "rattle-png", 6),
    ("level-1", 1, "rattle-png", 1),
    ("stride", 1, "stride", 6),
    ("carry", 1, "carry", 6),
    ("adaptive", 1, "adaptive", 6),
    ("adaptive", 2, "stripes-adaptive", 2),
] + [(name, n, binary, n) for n in (4, 8) for name, binary in (
    ("level-6", "stripes"), ("level-1", "stripes-one"), ("adaptive", "stripes-adaptive")
)]
AUTO = [VARIANTS[i] for i in (0, 1, 2, 5)] + [
    ("level-6", 0, "stripes", 0),
    ("level-1", 0, "stripes-one", 0),
    ("adaptive", 0, "stripes-adaptive", 0),
    ("adaptive", 4, "stripes-adaptive", 4),
]
FIELDS = ("group", "image", "width", "height", "channels", "policy", "threads",
          "round", "ns", "base_kib", "peak_kib", "bytes", "input_sha256", "output_sha256")


def workers(image, dims):
    """Infer active workers from the validated single-stream IDAT layout."""
    pos = len(run.png_header(dims))
    count = 0
    while image[pos + 4:pos + 8] == b"IDAT":
        pos += 12 + int.from_bytes(image[pos:pos + 4], "big")
        count += 1
    if count == 1:
        return 1
    if not 4 <= count <= 18:
        raise ValueError("unexpected stripe count")
    return count - 2


def sample(folder, group, name, dims, pixels, rounds, variants=VARIANTS):
    raw, png = folder / "raw", folder / "encoded"
    raw.write_bytes(pixels)
    source = run.digest(pixels)
    rows = run.invoke("rattle-png", "filter", dims, 6, raw)[0]
    expected = {}
    used = {}
    for policy, n, driver, arg in variants:
        image = run.invoke(driver, "encode", dims, arg, raw)[0]
        if run.residuals(image, dims) != rows:
            raise ValueError((name, policy, n, "different Paeth residuals"))
        actual = workers(image, dims)
        if n == 0:
            if image != run.invoke(driver, "encode", dims, actual, raw)[0]:
                raise ValueError((name, policy, "different automatic output"))
        elif actual != min(n, dims[1]):
            raise ValueError((name, policy, n, actual))
        used[policy, n] = actual
        png.write_bytes(image)
        if run.invoke("image-png", "decode", dims, 6, png)[0] != pixels:
            raise ValueError((name, policy, n, "wrong pixels"))
        expected[policy, n] = run.digest(image)
    for i in range(rounds):
        for policy, n, driver, arg in order(variants, i):
            image, ns, base, peak = run.invoke(driver, "encode", dims, arg, raw)
            digest = run.digest(image)
            if digest != expected[policy, n]:
                raise ValueError((name, policy, n, i, "changed output"))
            record = (group, name, *dims, policy, n, i + 1, ns, base, peak, len(image), source, digest)
            yield record + (used[policy, n],) if variants == AUTO else record


def extra_cases():
    """Change periodicity and distribution without using the tuning images."""
    rng = random.Random(1801)
    # Five rows have an odd number of filtered bytes.
    yield "odd", "repeat", (998, 500, 3), rng.randbytes(998 * 3 * 5) * 100
    # An incompressible section between two different textures.
    w = 960
    top = rng.randbytes(w * 4 * 3) * 60
    middle = rng.randbytes(w * 4 * 180)
    bottom = rng.randbytes(w * 4 * 7) * 26
    yield "mixed", "textures", (w, 542, 4), top + middle + bottom
    # Opaque alpha amidst high-entropy RGB values.
    rgba = bytearray(rng.randbytes(768 * 512 * 4))
    rgba[3::4] = bytes([255]) * (768 * 512)
    yield "opaque", "noise", (768, 512, 4), rgba


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    images = parser.add_mutually_exclusive_group()
    images.add_argument("--photos", type=Path)
    images.add_argument("--grid", type=Path)
    images.add_argument("--stress", action="store_true")
    images.add_argument("--smoke", action="store_true")
    parser.add_argument("--auto", action="store_true", help="compare automatic worker counts")
    parser.add_argument("--rounds", type=int)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    variants = AUTO if args.auto else VARIANTS
    if args.rounds is None:
        args.rounds = len(variants)
    if args.rounds < 1 or args.output.exists():
        parser.error("choose a positive round count and a new output file")
    print("CPUs", sorted(os.sched_getaffinity(0)), flush=True)
    if args.grid:
        cases = grid_cases(args.grid)
    elif args.stress:
        cases = [*stress_cases(), *extra_cases()]
    else:
        cases = run.cases(args.smoke, args.photos)
    with tempfile.TemporaryDirectory() as tmp, tempfile.NamedTemporaryFile(
        "w", dir=args.output.parent, newline=""
    ) as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(FIELDS + ("workers",) if args.auto else FIELDS)
        for case in cases:
            print(*case[:2], flush=True)
            writer.writerows(sample(Path(tmp), *case, args.rounds, variants))
        f.flush()
        os.link(f.name, args.output)


if __name__ == "__main__":
    main()
