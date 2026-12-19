"""Time a single image across builds and thread counts. Inherits CPU affinity."""
import argparse
import csv
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run
from compare import order

ENCODERS = [("original", 1), ("paeth", 1), ("rattle-png", 1)] + [
    ("stripes", n) for n in (1, 2, 4, 8, 16)
]


FRAMING = ENCODERS[:3] + [
    (driver, n) for n in (8, 16) for driver in ("single-idat", "stripes")
]


def stream(image, dims):
    """Concatenate the IDAT payloads of a previously validated PNG."""
    pos = len(run.png_header(dims))
    data = bytearray()
    while image[pos + 4:pos + 8] == b"IDAT":
        size = int.from_bytes(image[pos:pos + 4], "big")
        data.extend(image[pos + 8:pos + 8 + size])
        pos += size + 12
    return data


def sample(folder, group, name, dims, pixels, rounds, encoders=ENCODERS):
    raw, filtered, png = [folder / n for n in ("pixels", "filtered", "encoded")]
    raw.write_bytes(pixels)
    expected = {}
    streams = {}
    for driver, workers in encoders:
        arg = workers if driver in ("stripes", "single-idat") else 6
        image = run.invoke(driver, "encode", dims, arg, raw)[0]
        if driver == "original":
            reference = image
            rows = run.residuals(image, dims)
            filtered.write_bytes(rows)
        if workers == 1 and image != reference:
            raise ValueError((driver, name, "serial bytes changed"))
        if run.residuals(image, dims) != rows:
            raise ValueError((driver, workers, name, "Paeth mismatch"))
        if encoders == FRAMING and workers > 1:
            payload = stream(image, dims)
            if streams.setdefault(workers, payload) != payload:
                raise ValueError((workers, name, "different zlib payload"))
        png.write_bytes(image)
        if run.invoke("image-png", "decode", dims, 6, png)[0] != pixels:
            raise ValueError((driver, workers, name, "wrong pixels"))
        expected[driver, workers] = run.digest(image)
    row_hash = run.digest(rows)
    raw_hash = run.digest(pixels)
    for i in range(rounds):
        for driver, workers in order(encoders, i):
            arg = workers if driver in ("stripes", "single-idat") else 6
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


def grid_cases(directory):
    """A second run at fixed 4K resolution with and without opaque alpha."""
    tiles = []
    for n in range(1, 25):
        path = directory.resolve() / f"kodim{n:02}.png"
        with path.open("rb") as f:
            w, h = struct.unpack(">II", f.read(24)[16:])
        if sorted((w, h)) != [512, 768]:
            raise ValueError(f"unexpected dimensions {path}")
        transform = ["-transpose"] if w < h else []
        tiles.append(subprocess.check_output(["magick", path, *transform, "-depth", "8", "rgb:-"]))
    # Five 768x512 tiles per row. The bottom 112 scanlines reuse the first
    # tile in the last slot. The composite stays in temporary storage.
    rgb = bytearray()
    for y in range(2160):
        start = y % 512 * 768 * 3
        for x in range(5):
            tile = tiles[(y // 512 * 5 + x) % 24]
            rgb.extend(tile[start:start + 768 * 3])
    yield "grid-rgb", "kodak", (3840, 2160, 3), rgb
    rgba = bytearray([255]) * (3840 * 2160 * 4)
    for c in range(3):
        rgba[c::4] = rgb[c::3]
    yield "grid-rgba", "kodak", (3840, 2160, 4), rgba
    yield "2160p", "gradient", (3840, 2160, 4), run.gradient(3840, 2160)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    images = parser.add_mutually_exclusive_group()
    images.add_argument("--photos", type=Path)
    images.add_argument("--grid", type=Path)
    images.add_argument("--smoke", action="store_true")
    parser.add_argument("--framing", action="store_true",
                        help="compare single and split IDATs at 8 and 16 threads")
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
        corpus = grid_cases(args.grid) if args.grid else run.cases(args.smoke, args.photos)
        for case in corpus:
            print(case[0], case[1], flush=True)
            writer.writerows(sample(Path(tmp), *case, args.rounds, FRAMING if args.framing else ENCODERS))
        f.flush()
        os.link(f.name, args.output)


if __name__ == "__main__":
    main()
