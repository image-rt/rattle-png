"""Diagnose stripe imbalance, compressed size and the short-buffer retry."""
import argparse
from collections import defaultdict
import csv
from pathlib import Path
import random
import sys
import tempfile

from history_study import images
from key_study import parts
from measure_team import PHOTOS, POLICIES, order
from series import invoke, run


def variants():
    return [(name.removeprefix("stripes-"), code) for name, code in POLICIES.items()]


def trace(folder, photos, rounds, writer):
    rng = random.Random(188)
    groups = defaultdict(list)
    checks = {}
    for g, name, dims, pixels in images(photos, None, None):
        path = folder / name
        path.write_bytes(pixels)
        groups[dims].append(name)
        for policy, code in variants():
            png = run.invoke("stripes-lanes", "encode", dims, 7, path, code)[0]
            checks[name, policy] = run.digest(png)
    if {name for names in groups.values() for name in names} != PHOTOS:
        raise ValueError("expected the Kodak suite")
    writer.writerow(["round", "image", "policy", "ns", "setup", *(f"lane{i}" for i in range(7))])
    for i in range(rounds):
        for dims, names in order(list(groups.items()), i):
            rng.shuffle(names)
            batch = folder / "batch"
            batch.write_bytes(b"".join((folder / name).read_bytes() for name in [names[-1], *names]))
            for policy, code in order(variants(), i):
                calls = invoke("stripes-lanes", dims, 7, batch, len(names) + 1, 10 + code, inplace=True)
                for name, result in zip(names, calls[1:], strict=True):
                    png, ns, _, _, setup, *times = result
                    if run.digest(png) != checks[name, policy] or len(times) != 7 or min(times) <= 0:
                        raise ValueError((name, policy))
                    writer.writerow([i + 1, name, policy, ns, setup, *times])


def sizes(folder, args, writer):
    writer.writerow(["group", "image", "input_sha256", "original", "policy", "bytes", "output_sha256",
                     *(f"rows{i}" for i in range(7))])
    path, encoded = folder / "raw", folder / "png"
    for g, name, dims, pixels in images(args.photos, args.extra, args.unseen):
        path.write_bytes(pixels)
        baseline = run.invoke("original", "encode", dims, 6, path)[0]
        rows = run.residuals(baseline, dims)
        for policy, code in variants():
            png = invoke("stripes-lanes", dims, 7, path, 1, code, inplace=True)[0][0]
            if png != run.invoke("stripes-lanes", "encode", dims, 7, path, code)[0]:
                raise ValueError("different serial and parallel results")
            if args.guarded and png != invoke("stripes-guarded", dims, 7, path, 1, code, inplace=True)[0][0]:
                raise ValueError("noise check changed the emitted bytes")
            if code == 0 and png != run.invoke("stripes-majority", "encode", dims, 7, path, 4096)[0]:
                raise ValueError("changed fixed output")
            encoded.write_bytes(png)
            heights = [len(data) // (dims[0] * dims[2] + 1) for _, data in parts(png, dims)]
            if (len(heights) != 7 or sum(heights) != dims[1] or run.residuals(png, dims) != rows
                    or run.invoke("image-png", "decode", dims, 6, encoded)[0] != pixels):
                raise ValueError("wrong stripe, residuals or pixels")
            writer.writerow([g, name, run.digest(pixels), len(baseline), policy, len(png),
                             run.digest(png), *heights])


def noise(folder, rounds, writer, guarded):
    rng = random.Random(817)
    dims = 768, 512, 3
    batch = folder / "batch"
    drivers = [("stripes-majority", 4096), ("stripes-lanes", 0)]
    if guarded:
        drivers.append(("stripes-guarded", 0))
    writer.writerow(["round", "frame", "driver", "ns", "peak_kib", "bytes"])
    for i in range(rounds):
        frames = [rng.randbytes(768 * 512 * 3) for _ in range(5)]
        batch.write_bytes(b"".join(frames))
        controls = {}
        for driver, arg in order(drivers, i):
            calls = invoke(driver, dims, 7, batch, 5, arg, inplace=True)
            for j, (png, ns, _, peak) in enumerate(calls):
                if png != controls.setdefault(j, png):
                    raise ValueError("retry changed output")
                if j:
                    writer.writerow([i + 1, j, driver, ns, peak, len(png)])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", choices=["trace", "sizes", "noise"])
    parser.add_argument("--guarded", action="store_true", help="include the guarded driver in noise or size checks")
    parser.add_argument("--photos", type=Path)
    parser.add_argument("--extra", type=Path)
    parser.add_argument("--unseen", type=Path)
    parser.add_argument("--rounds", type=int, default=24)
    args = parser.parse_args()
    if args.rounds <= 0 or args.study != "noise" and not args.photos:
        parser.error("need positive rounds and a photo directory for trace or sizes")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    with tempfile.TemporaryDirectory() as tmp:
        if args.study == "trace":
            trace(Path(tmp), args.photos, args.rounds, writer)
        elif args.study == "noise":
            noise(Path(tmp), args.rounds, writer, args.guarded)
        else:
            sizes(Path(tmp), args, writer)


if __name__ == "__main__":
    main()
