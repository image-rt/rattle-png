"""Check per-stripe decisions and isolate dictionary reuse with a zlib control."""
import argparse
import csv
from pathlib import Path
import subprocess
import sys
import tempfile
import zlib

from series import run


def short_key(rows):
    """Sample one byte per cache line, starting after the first filter tag."""
    sample = rows[1::64]
    return bool(sample) and sum(min(b, 256 - b) for b in sample) >= 8 * len(sample)


def parts(image, dims):
    """Yield each complete stripe IDAT and the filtered bytes it emits."""
    pos = len(run.png_header(dims))
    reader = zlib.decompressobj()
    while image[pos + 4:pos + 8] == b"IDAT":
        size = int.from_bytes(image[pos:pos + 4], "big")
        chunk = image[pos:pos + size + 12]
        rows = reader.decompress(chunk[8:-4])
        if rows:
            yield chunk, rows
        pos += len(chunk)


def verify(dims, n, balanced, short, sampled):
    """Predict the sampled encoder's output using two independently encoded controls."""
    expected, decisions = [], []
    for (a, rows), (b, other) in zip(parts(balanced, dims), parts(short, dims), strict=True):
        if rows != other:
            raise ValueError("different stripe boundaries")
        use_short = short_key(rows)
        decisions.append("S" if use_short else "B")
        expected.append(b if use_short else a)
    header = len(run.png_header(dims)) + 14  # Two-byte zlib header in its own IDAT.
    trailer = 16 + 12  # Adler-32 IDAT and IEND.
    if len(expected) != n or sampled != balanced[:header] + b"".join(expected) + balanced[-trailer:]:
        raise ValueError("sampled output disagrees with per-stripe controls")
    return "".join(decisions)


def deflated_size(stripes, reuse):
    """Measure raw DEFLATE with identical cuts and flushes in both zlib controls."""
    history = b""
    encoded = bytearray()
    for i, rows in enumerate(stripes):
        writer = zlib.compressobj(6, zlib.DEFLATED, -15, zdict=history)
        encoded.extend(writer.compress(rows))
        encoded.extend(writer.flush(zlib.Z_FINISH if i + 1 == len(stripes) else zlib.Z_SYNC_FLUSH))
        if reuse:
            history = (history + rows)[-32768:]
    reader = zlib.decompressobj(-15)
    if reader.decompress(encoded) != b"".join(stripes) or not reader.eof or reader.unused_data:
        raise ValueError("incorrect zlib control")
    return len(encoded)


def measure(folder, dims, pixels, workers=6):
    raw, png = folder / "raw", folder / "encoded"
    raw.write_bytes(pixels)
    rows = run.invoke("rattle-png", "filter", dims, 6, raw)[0]
    images = []
    for driver in ("original", "stripes-balanced", "stripes-short", "stripes-residual"):
        arg = 6 if driver == "original" else workers
        image = run.invoke(driver, "encode", dims, arg, raw)[0]
        png.write_bytes(image)
        if run.residuals(image, dims) != rows or run.invoke("image-png", "decode", dims, 6, png)[0] != pixels:
            raise ValueError(f"wrong output from {driver}")
        images.append(image)
    decisions = verify(dims, workers, *images[1:])
    stripes = [block for _, block in parts(images[1], dims)]
    return (run.digest(pixels), *map(len, images), decisions, deflated_size(stripes, False),
            deflated_size(stripes, True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--photos", type=Path, required=True)
    parser.add_argument("--holdout", type=Path, help="additional JPEGs to center-crop to 768 by 512")
    args = parser.parse_args()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("group", "image", "input_sha256", "original", "balanced", "short", "sampled",
                     "choices", "zlib_reset", "zlib_history"))
    with tempfile.TemporaryDirectory() as tmp:
        for group, name, dims, raw in run.cases(False, args.photos):
            if group == "photos":
                writer.writerow((group, name, *measure(Path(tmp), dims, raw)))
        if args.holdout:
            paths = sorted(args.holdout.resolve().glob("*.jpg"))
            if not paths:
                raise ValueError("no holdout images")
            for path in paths:
                raw = subprocess.check_output(["magick", path, "-resize", "768x512^", "-gravity",
                                               "center", "-extent", "768x512", "-depth", "8", "rgb:-"])
                writer.writerow(("holdout", path.stem, *measure(Path(tmp), (768, 512, 3), raw)))


if __name__ == "__main__":
    main()
