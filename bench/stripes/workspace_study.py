"""Compare exact PNG bytes and process memory across frame transitions."""
import argparse
from collections import defaultdict
import csv
import math
from pathlib import Path
import random
from statistics import mean, median
import sys
import tempfile

from history_study import images
from measure_team import (
    COST_BINARIES, LAYOUT_BINARIES, SUFFIX_BINARIES, PLACED, WORKER_BINARIES,
    binary, command, order, placement,
)
from series import invoke, run
from team_report import read


VARIANTS = [("stripes-guarded", 0), ("stripes-workspace", 0), ("stripes-workspace", 2),
            ("stripes-workspace", 15), ("stripes-reserved", 0), ("stripes-reserved", 15)]
LEAN = [(driver, 15) for driver in WORKER_BINARIES]
HANDOFF = [("stripes-lean", 15)] + [(name, command(binary(name))[1][0]) for name, _ in PLACED]
COST = [("stripes-handoff", 1)] + [(name, 1) for name in COST_BINARIES]
SUFFIX = [("stripes-handoff", 1)] + [(name, 1) for name in SUFFIX_BINARIES]
LAYOUT = [("stripes-handoff", 1)] + [(name, 1) for name in LAYOUT_BINARIES]
SYNTHETIC = {"noise", "mixed"}
LONG = {"cycle", "reverse"}


def batches(grouped, extended=False):
    for (group, dims), frames in grouped.items():
        yield group, dims, frames + frames[:1]
    dims = (768, 512, 3)
    photos = grouped["photos", dims]
    if not photos:
        raise ValueError("need landscape Kodak frames")
    rng = random.Random(817)
    noise = [(f"noise{i}", rng.randbytes(math.prod(dims))) for i in range(5)]
    black = ("black", bytes(math.prod(dims)))
    yield "noise", dims, noise
    mixed = photos + [black, noise[0], photos[0], noise[1], black, photos[0]]
    yield "mixed", dims, mixed
    if extended:
        # Use the same frames in both orders, switching source every frame.
        cycle = [frame for i, photo in enumerate(photos)
                 for frame in (photo, black, noise[i % len(noise)])]
        yield "cycle", dims, cycle * 2
        yield "reverse", dims, cycle[::-1] * 2


def measure(path, group, dims, frames, writer, rounds, variants, timed):
    path.write_bytes(b"".join(raw for _, raw in frames))
    hashes = [run.digest(raw) for _, raw in frames]
    expected = None
    for trial in range(1, rounds + 1):
        for driver, mask in (order(variants, trial - 1) if timed else variants):
            executable = "stripes-handoff" if (driver, 7) in PLACED else driver
            calls = invoke(executable, dims, 7, path, len(frames), mask, inplace=True,
                           cores=placement(driver, trial - 1))
            if expected is None:
                expected = [r[0] for r in calls]
            for i, ((name, _), (png, ns, base, peak)) in enumerate(zip(frames, calls, strict=True)):
                if png != expected[i]:
                    raise ValueError((group, name, driver, mask, "changed output"))
                row = [trial, group, *dims, driver, mask, i, name, hashes[i],
                       run.digest(png), len(png), base, peak]
                writer.writerow(row + [ns] if timed else row)


def profiles(lean, handoff, cost, suffix, layout=False):
    if layout:
        return LAYOUT
    if suffix:
        return SUFFIX
    if cost:
        return COST
    return HANDOFF if handoff else LEAN if lean else VARIANTS


def report(rows, reference, lean=False, timed=False, handoff=False, cost=False, suffix=False, layout=False):
    """Check PNG identity, peak KiB and optional latency by sequence."""
    variants = profiles(lean, handoff, cost, suffix, layout)
    synthetic = SYNTHETIC | LONG if variants is not VARIANTS else SYNTHETIC
    fixed = {(r["group"], r["image"]): (r["input_sha256"], r["output_sha256"], int(r["bytes"]))
             for r in reference if r["policy"] == "fixed"}
    seen, peaks, samples, frames = set(), defaultdict(int), defaultdict(set), {}
    outputs, times = {}, defaultdict(lambda: defaultdict(list))
    for r in rows:
        group, name = r["group"], r["image"]
        variant = r["driver"], int(r["mask"])
        digest = r["input_sha256"], r["output_sha256"], int(r["bytes"])
        key = group, r["width"], r["height"], r["channels"], int(r["position"])
        if int(r["peak_kib"]) <= 0 or key[-1] < 0:
            raise ValueError("invalid peak or position")
        if frames.setdefault(key, (name, digest)) != (name, digest):
            raise ValueError("changed frame")
        if outputs.setdefault((key[1:4], digest[0]), digest[1:]) != digest[1:]:
            raise ValueError("same pixels changed output across batches")
        if group not in synthetic:
            if fixed.get((group, name)) != digest:
                raise ValueError("changed fixed-cut input or PNG")
            seen.add((group, name))
        sample = int(r["trial"]), variant
        if key in samples[sample]:
            raise ValueError("duplicate sample")
        samples[sample].add(key)
        if timed:
            if int(r.get("ns", 0)) <= 0:
                raise ValueError("missing frame time")
            if key[-1] > 0:
                times[group, variant][key].append(int(r["ns"]))
        peaks[group, variant] = max(peaks[group, variant], int(r["peak_kib"]))
    if not seen or seen != fixed.keys():
        raise ValueError("incomplete reference corpus")
    positions = defaultdict(set)
    for key in frames:
        positions[key[:-1]].add(key[-1])
    if any(p != set(range(len(p))) or (timed and len(p) < 2) for p in positions.values()):
        raise ValueError("incomplete sequence")
    groups = sorted({k[0] for k in frames})
    trials = max(i for i, _ in samples)
    if (set(samples) != {(i, v) for i in range(1, trials+1) for v in variants}
            or any(keys != frames.keys() for keys in samples.values())
            or not synthetic.issubset(groups)):
        raise ValueError("incomplete trials")
    print("driver mask", *groups)
    for variant in variants:
        print(*variant, *(peaks[g, variant] for g in groups))
    if timed:
        print("Mean of warm frame medians in ms")
        print("driver mask", *groups)
        for variant in variants:
            costs = [mean(map(median, times[g, variant].values())) for g in groups]
            print(*variant, *(f"{cost/1e6:.3f}" for cost in costs))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    study = parser.add_mutually_exclusive_group()
    study.add_argument("--layout", action="store_true",
                       help="compare planner storage layouts")
    study.add_argument("--suffix", action="store_true",
                       help="compare handoff with the suffix planners")
    study.add_argument("--cost", action="store_true",
                       help="compare handoff with the three DEFLATE loop changes")
    study.add_argument("--handoff", action="store_true",
                       help="compare handoff and CPU placement against the lean driver")
    study.add_argument("--lean", action="store_true",
                        help="compare full workspaces and alternate photos, black and noise")
    parser.add_argument("--timed", action="store_true",
                        help="rotate driver order and include latency by sequence")
    parser.add_argument("--report", metavar="CSV")
    parser.add_argument("--reference", default=str(Path(__file__).resolve().parents[1] /
                                                  "results/lanes-sizes.csv"))
    parser.add_argument("--rounds", type=int, default=6)
    parser.add_argument("--photos", type=Path)
    parser.add_argument("--extra", type=Path)
    parser.add_argument("--unseen", type=Path)
    args = parser.parse_args()
    if args.report:
        return report(read(args.report), read(args.reference), args.lean, args.timed, args.handoff,
                      args.cost, args.suffix, args.layout)
    if not args.photos or args.rounds < 1:
        parser.error("need a photo directory and positive rounds")
    grouped = defaultdict(list)
    for group, name, dims, raw in images(args.photos, args.extra, args.unseen):
        grouped[group, dims].append((name, raw))
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["trial", "group", "width", "height", "channels", "driver", "mask", "position", "image",
                     "input_sha256", "output_sha256", "bytes", "base_kib", "peak_kib"] + (["ns"] if args.timed else []))
    variants = profiles(args.lean, args.handoff, args.cost, args.suffix, args.layout)
    with tempfile.TemporaryDirectory() as tmp:
        for group, dims, frames in batches(grouped, variants is not VARIANTS):
            measure(Path(tmp) / "raw", group, dims, frames, writer, args.rounds,
                    variants, args.timed)


if __name__ == "__main__":
    main()
