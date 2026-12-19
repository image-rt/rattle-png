"""Count user-space hardware events for a fixed sequence of landscape Kodak images."""
import argparse
from collections import defaultdict
from contextlib import redirect_stdout
from io import StringIO
import csv
import math
import os
from pathlib import Path
from statistics import mean, median
import subprocess
import sys
import tempfile

from measure_team import COST, COST_BINARIES, SUFFIX, SUFFIX_BINARIES, PHOTOS, order, run
from team_report import pool, read, summarize

DRIVERS = ("stripes-handoff", *COST_BINARIES)
SUFFIX_DRIVERS = ("stripes-handoff", *SUFFIX_BINARIES)
EVENTS = ("cycles", "instructions", "branches", "branch-misses")
DIMS = (768, 512, 3)
FRAMES = 18 * 6


def counters(lines):
    values = {}
    for row in csv.reader(lines):
        if not row or row[0].startswith("#"):
            continue
        key = row[2].removesuffix(":u")
        if key in values or not row[2].endswith(":u") or not float(row[4]) >= 99.0:
            raise ValueError("duplicate, unfiltered or multiplexed event")
        values[key] = int(row[0])
    if set(values) != set(EVENTS) or min(values.values()) <= 0:
        raise ValueError("incomplete hardware counters")
    return [values[k] for k in EVENTS]


def measure(folder, photos, rounds, drivers=DRIVERS):
    path, stats = folder / "raw", folder / "stats"
    frames = [(name, raw) for group, name, dims, raw in run.cases(False, photos)
              if group == "photos" and dims == DIMS]
    if len(frames) != 18 or not {name for name, _ in frames} <= PHOTOS:
        raise ValueError("expected 18 landscape Kodak images")
    with path.open("wb") as out:
        for _ in range(FRAMES // len(frames)):
            for _, raw in frames:
                out.write(raw)
    events = "{" + ",".join(k + ":u" for k in EVENTS) + "}"
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["round", "driver", "frames", *EVENTS])
    for i in range(rounds):
        for driver in order(drivers, i):
            cmd = ["perf", "stat", "-x", ",", "-o", stats, "-e", events, "--", run.BUILD / driver,
                   "inplace", *map(str, DIMS), "7", str(math.prod(DIMS)), path, "1", str(FRAMES)]
            result = subprocess.run(cmd, input=b"12" * FRAMES, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.PIPE, env=dict(os.environ, LC_ALL="C"))
            markers = result.stderr.splitlines()
            if result.returncode or len(markers) != FRAMES * 2 or markers[::2] != [b"ready"] * FRAMES:
                raise RuntimeError((driver, result.stderr[-500:]))
            writer.writerow([i + 1, driver, FRAMES, *counters(stats.read_text().splitlines())])
            sys.stdout.flush()


def report(rows, drivers=DRIVERS):
    samples = {}
    for row in rows:
        key = int(row["round"]), row["driver"]
        values = [int(row[k]) for k in EVENTS]
        if key in samples or int(row["frames"]) != FRAMES or min(values) <= 0:
            raise ValueError("invalid counter sample")
        samples[key] = values
    rounds = len(samples) // len(drivers)
    if not rounds or set(samples) != {(i+1, d) for i in range(rounds) for d in drivers}:
        raise ValueError("incomplete counter trials")
    print("Median events per frame over", rounds, "rounds")
    print("driver", *EVENTS)
    for driver in drivers:
        columns = zip(*(samples[i+1, driver] for i in range(rounds)), strict=True)
        print(driver, *(round(median(col) / FRAMES) for col in columns))


def windows(sweeps, study=COST):
    """Compare each complete forward and reverse rotation against handoff."""
    mode, = study
    drivers = [name for name, _ in study[mode]]
    width = 2 * len(drivers)
    samples = defaultdict(lambda: defaultdict(list))
    for sweep in sweeps:
        if not sweep or any(r["mode"] != mode for r in sweep):
            raise ValueError(f"expected {mode} measurements")
        if max(int(r["round"]) for r in sweep) % width:
            raise ValueError("expected complete rotations")
    rows = list(pool(sweeps))
    # Validate images, output hashes, order, warmup and coverage across files.
    with redirect_stdout(StringIO()):
        summarize(rows)
    for r in rows:
        if int(r["position"]):
            block = (int(r["round"]) - 1) // width
            for metric in ("ns", "cpu_ns"):
                samples[metric, block, r["driver"]][r["image"]].append(int(r[metric]))
    total = max(int(r["round"]) for r in rows) // width
    print(total, "paired rotations of", width, "rounds each")
    print("driver metric faster median_change min_change max_change")
    for metric in ("ns", "cpu_ns"):
        def costs(driver):
            return [mean(map(median, samples[metric, i, driver].values())) for i in range(total)]
        control = costs(drivers[2])
        for driver in drivers[3:]:
            changes = [value / base - 1 for value, base in zip(costs(driver), control, strict=True)]
            print(driver, metric, sum(d < 0 for d in changes), f"{median(changes):+.2%}",
                  f"{min(changes):+.2%}", f"{max(changes):+.2%}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--photos", type=Path)
    mode.add_argument("--report")
    mode.add_argument("--windows", nargs="+", help="analyze measured Kodak sweeps by rotation")
    parser.add_argument("--suffix", action="store_true", help="use the paired suffix study drivers")
    parser.add_argument("--rounds", type=int, default=8)
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("need positive rounds")
    drivers = SUFFIX_DRIVERS if args.suffix else DRIVERS
    if args.windows:
        return windows([list(read(path)) for path in args.windows], SUFFIX if args.suffix else COST)
    if args.report:
        return report(read(args.report), drivers)
    with tempfile.TemporaryDirectory() as tmp:
        measure(Path(tmp), args.photos, args.rounds, drivers)


if __name__ == "__main__":
    main()
