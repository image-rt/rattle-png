"""Measure index size tradeoffs on the full corpus and alternating input sequences."""
import argparse
from collections import defaultdict
import csv
import math
from pathlib import Path
import random
import sys
import tempfile

from history_study import images
from measure_team import (
    BLANK_DRIVERS, LOOK_DRIVERS, GRAIN_CODES, GRAIN_DRIVERS, STEAL_DRIVERS, REUSE_DRIVERS, ADJACENT_DRIVERS, SETTLE_DRIVERS, REACH_DRIVERS, WRITE_DRIVERS, TOKEN_DRIVERS, CARRY_DRIVERS, COMBINED_DRIVERS,
    DISPATCH_CODES, EMISSION_DRIVERS, INDEX, POOL_WIDTHS, PROBE_BINARIES,
    RECOVERY_DRIVERS, SHORTEN_DRIVERS, SHIFT_BUILDS, SHIFT_IDENTICAL, SHIFT_CODES, SHIFTS, TUNING, binary, command, placement,
)
from series import invoke, run
from team_report import read
from workspace_study import LONG, SYNTHETIC, batches

VARIANTS = [(command(binary(d))[0], n) for d, n in INDEX["index"][2:]] + [("stripes-alternating", 8)]
STABLE = [(binary(d), n) for d, n in TUNING["tuning"][2:]]
PROBES = [(d, 8) for d in PROBE_BINARIES]
SHIFT_VARIANTS = [(binary(d), n) for d, n in SHIFTS["shifts"][2:]]
SCHEDULES = (*DISPATCH_CODES, *POOL_WIDTHS)
REFERENCE = Path(__file__).resolve().parents[1] / "results/lanes-sizes.csv"


def sequences(grouped):
    yield from batches(grouped, extended=True)
    # Include the taller shape with a full-range random frame and
    # successively larger alphabets to exercise block and output reuse.
    dims = (512, 768, 3)
    photos = grouped["photos", dims]
    if not photos:
        raise ValueError("need portrait Kodak frames")
    size = math.prod(dims)
    noise = random.Random(16).randbytes(size)
    patterns = [("black", bytes(size)), ("noise", noise), ("period", bytes(i % 243 for i in range(size)))]
    for mask in (1, 3, 7, 15, 31, 63, 127):
        patterns.append((f"mask{mask}", noise.translate(bytes(i & mask for i in range(256)))))
    yield "portrait", dims, photos + patterns


def measure(folder, grouped, writer, variants=VARIANTS):
    batch, out = folder / "batch", folder / "out.png"
    checked = set()
    writer.writerow(["group", "image", "shape", "position", "input_sha256", "driver", "workers",
                     "output_sha256", "bytes", "peak_kib"])
    for trial, (group, dims, frames) in enumerate(sequences(grouped)):
        batch.write_bytes(b"".join(raw for _, raw in frames))
        hashes = [run.digest(raw) for _, raw in frames]
        for driver, n in variants:
            if driver in SHIFT_CODES or driver in SCHEDULES or driver in SHIFT_BUILDS or driver in GRAIN_CODES:
                exe, args = command(driver)
            else:
                exe, args = driver, (1,)
            calls = invoke(exe, dims, n, batch, len(frames), *args, inplace=True,
                           cores=placement(driver, trial))
            for i, ((name, raw), (png, _, _, peak)) in enumerate(zip(frames, calls, strict=True)):
                digest = run.digest(png)
                key = dims, hashes[i], digest
                if key not in checked:
                    out.write_bytes(png)
                    if run.invoke("image-png", "decode", dims, 6, out)[0] != raw:
                        raise ValueError((driver, n, name, "changed pixels"))
                    checked.add(key)
                writer.writerow([group, name, "x".join(map(str, dims)), i, hashes[i], driver, n, digest, len(png), peak])


def report(rows, reference, variants=VARIANTS):
    fixed = {(r["group"], r["image"]): r for r in reference if r["policy"] == "fixed"}
    frames, seen, outputs = {}, defaultdict(set), {}
    peaks, sizes = defaultdict(int), defaultdict(dict)
    for r in rows:
        group, image = r["group"], r["image"]
        source = r["input_sha256"]
        variant = driver, n = r["driver"], int(r["workers"])
        sample = group, r["shape"], int(r["position"])
        size, peak = int(r["bytes"]), int(r["peak_kib"])
        if min(size, peak) <= 0 or sample in seen[variant] or sample[-1] < 0:
            raise ValueError("invalid or duplicate measurement")
        seen[variant].add(sample)
        if frames.setdefault(sample, (image, source)) != (image, source):
            raise ValueError("changed frame")
        output = r["output_sha256"], size
        full = driver in ("stripes-packed", "stripes-handoff")
        policy = "stable" if driver in PROBE_BINARIES else driver
        if driver == "stripes-whole4":
            policy = "stripes-whole"
        if driver in GRAIN_CODES:
            policy = "stripes-paired16"
        if driver in SCHEDULES or driver in SHIFT_IDENTICAL:
            policy = "stripes-shift8"
        key = r["shape"], source, n, "full" if full else policy
        if outputs.setdefault(key, output) != output:
            raise ValueError("changed PNG for the same index and stripe count")
        peaks[variant] = max(peaks[variant], peak)
        if group in SYNTHETIC | LONG | {"portrait"}:
            continue
        item = group, image
        ref = fixed[item]
        if ref["input_sha256"] != source:
            raise ValueError("changed input")
        if n == 7 and full and output != (ref["output_sha256"], int(ref["bytes"])):
            raise ValueError("changed fixed PNG")
        sizes[variant][item] = size
    if (set(seen) != set(variants) or not fixed or not (SYNTHETIC | LONG | {"portrait"}) <= {k[0] for k in frames}
            or any(seen[v] != frames.keys() or sizes[v].keys() != fixed.keys() for v in variants)):
        raise ValueError("incomplete measurements")
    print("driver workers peak_KiB within_1% aggregate_growth exceptions")
    for v in variants:
        original = sum(int(r["original"]) for r in fixed.values())
        bad = [k[1] for k, size in sizes[v].items() if 100 * size > 101 * int(fixed[k]["original"])]
        print(*v, peaks[v], len(fixed) - len(bad), f"{sum(sizes[v].values()) / original - 1:+.3%}", *bad)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--look", action="store_true", help="also check sampled zero-run retries")
    mode.add_argument("--blank", action="store_true", help="compare zero runs against Assist")
    mode.add_argument("--grain", action="store_true", help="compare eight versus sixteen stripes")
    mode.add_argument("--steal", action="store_true", help="compare stripe takeover policies")
    mode.add_argument("--reuse", action="store_true", help="compare suffix price buffers")
    mode.add_argument("--adjacent", action="store_true", help="compare adjacent suffix calculations")
    mode.add_argument("--settle", action="store_true", help="compare reverse loops")
    mode.add_argument("--reach", action="store_true", help="compare long-match variants")
    mode.add_argument("--writes", action="store_true", help="compare grouped token writes")
    mode.add_argument("--tokens", action="store_true", help="compare deferred checks with Lead Fast")
    mode.add_argument("--carry", action="store_true", help="compare suffix prices with Lead Fast")
    mode.add_argument("--combined", action="store_true", help="check all planner and token loop pairs")
    mode.add_argument("--emission", action="store_true", help="require identical PNGs across token loops")
    mode.add_argument("--recovery", action="store_true", help="check recovery drivers against Shift 8")
    mode.add_argument("--shortening", action="store_true", help="compare full and shortened wide matches")
    mode.add_argument("--pools", action="store_true", help="check Shift 8 under different CPU assignments")
    mode.add_argument("--dispatch", action="store_true", help="require identical PNGs across wakeup groups")
    mode.add_argument("--shifts", action="store_true", help="test partial transfers from stripes two and three")
    mode.add_argument("--probes", action="store_true", help="require identical PNGs for all match probes")
    mode.add_argument("--tuning", action="store_true", help="measure the stable stripe keys")
    for name in ("photos", "extra", "unseen"):
        parser.add_argument("--" + name, type=Path)
    args = parser.parse_args()
    variants = PROBES if args.probes else STABLE if args.tuning else VARIANTS
    if args.look:
        variants = [(d, 8) for d in LOOK_DRIVERS]
    elif args.blank:
        variants = [(d, 8) for d in BLANK_DRIVERS]
    elif args.grain:
        variants = [(d, 8) for d in GRAIN_DRIVERS]
    elif args.steal:
        variants = [(d, 8) for d in STEAL_DRIVERS]
    elif args.reuse:
        variants = [(d, 8) for d in REUSE_DRIVERS]
    elif args.adjacent:
        variants = [(d, 8) for d in ADJACENT_DRIVERS]
    elif args.settle:
        variants = [(d, 8) for d in SETTLE_DRIVERS]
    elif args.reach:
        variants = [(d, 8) for d in REACH_DRIVERS]
    elif args.writes:
        variants = [(d, 8) for d in WRITE_DRIVERS]
    elif args.tokens:
        variants = [(d, 8) for d in TOKEN_DRIVERS]
    elif args.carry:
        variants = [(d, 8) for d in CARRY_DRIVERS]
    elif args.combined:
        variants = [(d, 8) for d in COMBINED_DRIVERS]
    if args.emission:
        variants = [(d, 8) for d in EMISSION_DRIVERS]
    if args.recovery:
        variants = [(d, 8) for d in RECOVERY_DRIVERS]
    if args.shortening:
        variants = [(d, 8) for d in SHORTEN_DRIVERS]
    if args.pools:
        variants = [(d, 8) for d in ("stripes-shift8", *POOL_WIDTHS)]
    if args.dispatch:
        variants = [(d, 8) for d in ("stripes-shift8", *DISPATCH_CODES)]
    if args.shifts:
        variants = SHIFT_VARIANTS
    if args.report:
        return report(read(args.report), read(str(REFERENCE)), variants)
    if not all((args.photos, args.extra, args.unseen)):
        parser.error("supply all three image directories")
    grouped = defaultdict(list)
    for group, name, dims, raw in images(args.photos, args.extra, args.unseen):
        grouped[group, dims].append((name, raw))
    with tempfile.TemporaryDirectory() as tmp:
        measure(Path(tmp), grouped, csv.writer(sys.stdout, lineterminator="\n"), variants)


if __name__ == "__main__":
    main()
