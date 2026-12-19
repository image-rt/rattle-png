"""Check per-stripe decisions and isolate dictionary reuse with a zlib control."""
import argparse
import csv
from pathlib import Path
import subprocess
import sys
import tempfile
import zlib

from series import invoke, run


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


def deflated_size(stripes, reuse, window=32768):
    """Measure raw DEFLATE with identical cuts and flushes in both zlib controls."""
    if not 1 <= window <= 32768:
        raise ValueError("expected a DEFLATE window of 1 to 32768 bytes")
    history = b""
    encoded = bytearray()
    for i, rows in enumerate(stripes):
        writer = zlib.compressobj(6, zlib.DEFLATED, -15, zdict=history)
        encoded.extend(writer.compress(rows))
        encoded.extend(writer.flush(zlib.Z_FINISH if i + 1 == len(stripes) else zlib.Z_SYNC_FLUSH))
        if reuse:
            history = (history + rows)[-window:]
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


def inplace_sizes(folder, dims, pixels):
    """Check a seventh worker and the smaller queue on the same size controls."""
    raw = folder / "raw"
    raw.write_bytes(pixels)
    rows = run.invoke("rattle-png", "filter", dims, 6, raw)[0]
    sizes = []
    for driver in ("stripes-residual", "stripes-residual20"):
        for n in (6, 7):
            png = invoke(driver, dims, n, raw, 1, inplace=True)[0][0]
            if run.residuals(png, dims) != rows or png != run.invoke(driver, "encode", dims, n, raw)[0]:
                raise ValueError((driver, n, "in-place encoding changed the PNG"))
            sizes.append(len(png))
    return sizes


def cropped(paths):
    if not paths:
        raise ValueError("no JPEG images")
    for path in paths:
        raw = subprocess.check_output(["magick", path, "-resize", "768x512^", "-gravity",
                                       "center", "-extent", "768x512", "-depth", "8", "rgb:-"])
        yield path.stem, (768, 512, 3), raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--photos", type=Path, required=True)
    parser.add_argument("--holdout", type=Path, help="additional JPEGs to center-crop to 768 by 512")
    parser.add_argument("--inplace", action="store_true",
                        help="also compare both in-place token limits at six and seven workers")
    args = parser.parse_args()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    extra = ("inplace24_6", "inplace24_7", "inplace20_6", "inplace20_7") if args.inplace else ()
    writer.writerow(("group", "image", "input_sha256", "original", "balanced", "short", "sampled",
                     "choices", "zlib_reset", "zlib_history", *extra))
    with tempfile.TemporaryDirectory() as tmp:
        def record(group, name, dims, raw):
            checks = inplace_sizes(Path(tmp), dims, raw) if args.inplace else ()
            writer.writerow((group, name, *measure(Path(tmp), dims, raw), *checks))

        for group, name, dims, raw in run.cases(False, args.photos):
            if group == "photos":
                record(group, name, dims, raw)
        if args.holdout:
            paths = sorted(args.holdout.resolve().glob("*.jpg"))
            for name, dims, raw in cropped(paths):
                record("holdout", name, dims, raw)


if __name__ == "__main__":
    main()
