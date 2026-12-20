"""Measure zero-run linking on synthetic RGBA, noise and Kodak RGB."""
import argparse
from collections import defaultdict
import csv
from itertools import permutations
from math import factorial
from pathlib import Path
import random
from statistics import mean, median
import sys
import tempfile

from measure_team import BLANK_DRIVERS, LOOK_DRIVERS, PHOTOS, command, placement
from series import invoke, run
from team_report import read

DIMS = 768, 512, 4
GRAPHICS = ("flat", "bands", "tiles", "lines", "sparse")
CONTROLS = ("mixed", "gradient", "noise")


def graphics():
    w, h, c = DIMS
    rng = random.Random(8490)
    bg, ink = bytes.fromhex("f7f6f1ff"), bytes.fromhex("243041ff")
    yield "flat", bg*(w*h)
    yield "bands", b"".join(rng.randbytes(c)*(32*w) for _ in range(h//32))
    yield "tiles", b"".join((bg*24 + ink*24 if (y//24)%2 else ink*24 + bg*24)*(w//48)
                             for y in range(h))
    yield "lines", b"".join(ink*w if y%32 == 0 else (ink + bg*31)*(w//32) for y in range(h))
    sparse = bytearray(w*h*c)
    for _ in range(128):
        x, y = rng.randrange(w-16), rng.randrange(h-16)
        color = rng.randbytes(3) + b"\xff"
        for row in range(y, y+16):
            start = (w*row+x)*c
            sparse[start:start+16*c] = color*16
    yield "sparse", bytes(sparse)
    noise = rng.randbytes(w*h*c)
    yield "mixed", b"".join(bg*(w//2) + noise[i:i+w*c//2] for i in range(0, len(noise), w*c))
    yield "gradient", bytes(run.gradient(w, h))
    yield "noise", noise


def measure(folder, photos, rounds, seed, variants):
    orders = list(permutations(variants))
    batch, raw, png = (folder/name for name in ("frames", "raw", "out.png"))
    groups = defaultdict(list)
    groups[DIMS] = list(graphics())
    for group, name, dims, pixels in run.cases(False, photos):
        if group == "photos":
            groups[dims].append((name, pixels))
    reference = {}
    for dims, frames in groups.items():
        for name, pixels in frames:
            raw.write_bytes(pixels)
            data = run.invoke("stripes-plain8", "encode", dims, 8, raw, 2)[0]
            png.write_bytes(data)
            if name in reference or run.invoke("image-png", "decode", dims, 6, png)[0] != pixels:
                raise ValueError(("duplicate image or changed pixels", name))
            reference[name] = run.digest(pixels), run.digest(data), len(data)
    if reference.keys() != PHOTOS.union(GRAPHICS, CONTROLS):
        raise ValueError("expected all 24 Kodak images")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow("seed round order image driver input_sha256 output_sha256 bytes ns cpu_ns peak_kib".split())
    rng = random.Random(seed)
    for trial in range(rounds):
        for dims, images in groups.items():
            rng.shuffle(images)
            frames = [images[-1], *images, images[-1]]
            batch.write_bytes(b"".join(pixels for _, pixels in frames))
            drivers = orders[trial % len(orders)]
            for order, driver in enumerate(drivers):
                exe, args = command(driver)
                calls = invoke(exe, dims, 8, batch, len(frames), *args, inplace=True,
                               cpu=True, cores=placement(driver, trial))
                for i, ((name, _), (data, ns, _, peak, cpu)) in enumerate(zip(frames[:-1], calls, strict=True)):
                    source, digest, size = reference[name]
                    if run.digest(data) != digest or len(data) != size:
                        raise ValueError(("changed PNG", driver, name))
                    if i:
                        writer.writerow([seed, trial+1, order, name, driver, source, digest, size, ns, cpu, peak])


def report(rows, variants=BLANK_DRIVERS):
    orders = list(permutations(variants))
    seen, reference = set(), {}
    groups, rounds = defaultdict(list), defaultdict(set)
    names = PHOTOS.union(GRAPHICS, CONTROLS)
    for r in rows:
        seed, trial = int(r["seed"]), int(r["round"])
        image, driver = r["image"], r["driver"]
        key = seed, trial, image, driver
        if key in seen or trial < 1 or image not in names or driver not in variants:
            raise ValueError("duplicate or unexpected frame")
        seen.add(key)
        rounds[seed].add(trial)
        if int(r["order"]) != orders[(trial-1) % len(orders)].index(driver):
            raise ValueError("unexpected measurement order")
        identity = r["input_sha256"], r["output_sha256"], int(r["bytes"])
        if reference.setdefault(image, identity) != identity:
            raise ValueError("changed input or PNG")
        if min(int(r[f]) for f in ("bytes", "ns", "cpu_ns", "peak_kib")) <= 0:
            raise ValueError("invalid measurement")
        groups[image, driver].append(r)
    if not rounds or any(len(values) % len(orders) or max(values) != len(values) for values in rounds.values()):
        raise ValueError("expected complete permutations")
    count = sum(map(len, rounds.values()))
    if len(seen) != count*len(names)*len(variants):
        raise ValueError("missing frame")

    def summary(images, driver, data):
        calls = [row for image in images for row in data[image, driver]]
        ns = sorted(int(row["ns"]) for row in calls)
        cpu = mean(median(int(row["cpu_ns"]) for row in data[image, driver]) for image in images)
        return (mean(ns)/1e6, cpu/1e6, ns[(99*len(ns)-1)//100]/1e6,
                max(int(row["peak_kib"]) for row in calls))

    print(count, "rounds per image and driver")
    print("image driver mean_ms CPU_ms P99_ms peak_KiB mean_change CPU_change")
    cases = [(image, [image]) for image in (*GRAPHICS, *CONTROLS)]
    for label, images in [*cases, ("graphics", GRAPHICS), ("photos", sorted(PHOTOS))]:
        a = summary(images, variants[0], groups)
        for driver in variants:
            b = summary(images, driver, groups)
            print(label, driver, *(f"{x:.3f}" for x in b[:3]), b[3],
                  f"{b[0]/a[0]-1:+.2%}", f"{b[1]/a[1]-1:+.2%}")

    # Six rounds contain all six orders or three forward/reverse pairs.
    if all(len(values) % 6 == 0 for values in rounds.values()):
        windows = defaultdict(lambda: defaultdict(list))
        for key, calls in groups.items():
            for r in calls:
                windows[int(r["seed"]), (int(r["round"])-1)//6][key].append(r)
        print("group driver lower_mean lower_CPU six_round_windows")
        for label, images in (("graphics", GRAPHICS), ("photos", sorted(PHOTOS))):
            for driver in variants[1:]:
                pairs = [(summary(images, variants[0], data), summary(images, driver, data))
                         for data in windows.values()]
                wins = [sum(b[i] < a[i] for a, b in pairs) for i in (0, 1)]
                print(label, driver, *wins, len(pairs))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--photos", type=Path)
    modes.add_argument("--report", nargs="+")
    parser.add_argument("--seed", type=int, default=8490)
    parser.add_argument("--rounds", type=int, default=24)
    parser.add_argument("--look", action="store_true", help="include sampled retries")
    args = parser.parse_args()
    variants = LOOK_DRIVERS if args.look else BLANK_DRIVERS
    if args.report:
        report((r for path in args.report for r in read(path)), variants)
    else:
        if args.rounds < 1 or args.rounds % factorial(len(variants)):
            parser.error("use complete permutations of the encoders")
        with tempfile.TemporaryDirectory() as folder:
            measure(Path(folder), args.photos, args.rounds, args.seed, variants)


if __name__ == "__main__":
    main()
