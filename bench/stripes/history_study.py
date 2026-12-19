"""Compare shared DEFLATE history with resetting at each stripe boundary."""
import argparse
import csv
from pathlib import Path
import sys
import tempfile

from key_study import cropped, deflated_size, parts
from series import invoke, run


WINDOWS = (0, 4, 8, 16, 32)
CASES = [("history", k) for k in WINDOWS] + [("majority", k) for k in (0, 4, 8)]


def images(photos, extra, unseen):
    for group, name, dims, raw in run.cases(False, photos):
        if group == "photos":
            yield group, name, dims, raw
    for group, directory in [("extra", extra), ("unseen", unseen)]:
        if directory:
            for name, dims, raw in cropped(sorted(directory.glob("*.jpg"))):
                yield group, name, dims, raw


def compare(folder, dims, raw, n):
    source, encoded = folder / "raw", folder / "png"
    source.write_bytes(raw)
    rows = run.invoke("rattle-png", "filter", dims, 6, source)[0]
    original = run.invoke("original", "encode", dims, 6, source)[0]
    baseline = run.invoke("stripes-residual20", "encode", dims, n, source)[0]
    stripes = [s for _, s in parts(baseline, dims)]
    if len(stripes) != n or min(map(len, stripes)) < 32768 + dims[0] * dims[2] + 1:
        raise ValueError("expected full history for every non-first stripe")
    sizes = []
    for codec, k in CASES:
        driver = "stripes-" + codec
        png = invoke(driver, dims, n, source, 1, k * 1024, inplace=True)[0][0]
        if codec == "history" and k == 0 and png != baseline:
            raise ValueError("reset changed the baseline")
        if png != run.invoke(driver, "encode", dims, n, source, k * 1024)[0]:
            raise ValueError("different outputs between layouts")
        encoded.write_bytes(png)
        if (run.residuals(png, dims) != rows or [s for _, s in parts(png, dims)] != stripes
                or run.invoke("image-png", "decode", dims, 6, encoded)[0] != raw):
            raise ValueError("wrong stripe, residuals or pixels")
        sizes.append(len(png))
    zlib_sizes = [deflated_size(stripes, k > 0, k * 1024 or 32768) for k in WINDOWS]
    return (len(original), *sizes, *zlib_sizes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--photos", type=Path, required=True)
    parser.add_argument("--extra", type=Path)
    parser.add_argument("--unseen", type=Path, help="JPEG directory reserved for validation")
    args = parser.parse_args()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["group", "image", "input_sha256", "workers", "original",
                     *(f"{codec}_{k}" for codec, k in CASES), *(f"zlib_{k}" for k in WINDOWS)])
    with tempfile.TemporaryDirectory() as tmp:
        for group, name, dims, raw in images(args.photos, args.extra, args.unseen):
            for n in (6, 7):
                writer.writerow([group, name, run.digest(raw), n, *compare(Path(tmp), dims, raw, n)])


if __name__ == "__main__":
    main()
