"""Count user-space hardware events for a fixed sequence of landscape Kodak images."""
import argparse
import csv
import math
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile

from measure_team import COST_BINARIES, PHOTOS, order, run
from team_report import read

DRIVERS = ("stripes-handoff", *COST_BINARIES)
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


def measure(folder, photos, rounds):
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
        for driver in order(DRIVERS, i):
            cmd = ["perf", "stat", "-x", ",", "-o", stats, "-e", events, "--", run.BUILD / driver,
                   "inplace", *map(str, DIMS), "7", str(math.prod(DIMS)), path, "1", str(FRAMES)]
            result = subprocess.run(cmd, input=b"12" * FRAMES, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.PIPE, env=dict(os.environ, LC_ALL="C"))
            markers = result.stderr.splitlines()
            if result.returncode or len(markers) != FRAMES * 2 or markers[::2] != [b"ready"] * FRAMES:
                raise RuntimeError((driver, result.stderr[-500:]))
            writer.writerow([i + 1, driver, FRAMES, *counters(stats.read_text().splitlines())])
            sys.stdout.flush()


def report(rows):
    samples = {}
    for row in rows:
        key = int(row["round"]), row["driver"]
        values = [int(row[k]) for k in EVENTS]
        if key in samples or int(row["frames"]) != FRAMES or min(values) <= 0:
            raise ValueError("invalid counter sample")
        samples[key] = values
    rounds = len(samples) // len(DRIVERS)
    if not rounds or set(samples) != {(i+1, d) for i in range(rounds) for d in DRIVERS}:
        raise ValueError("incomplete counter trials")
    print("Median events per frame over", rounds, "rounds")
    print("driver", *EVENTS)
    for driver in DRIVERS:
        columns = zip(*(samples[i+1, driver] for i in range(rounds)), strict=True)
        print(driver, *(round(median(col) / FRAMES) for col in columns))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--photos", type=Path)
    mode.add_argument("--report")
    parser.add_argument("--rounds", type=int, default=8)
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("need positive rounds")
    if args.report:
        return report(read(args.report))
    with tempfile.TemporaryDirectory() as tmp:
        measure(Path(tmp), args.photos, args.rounds)


if __name__ == "__main__":
    main()
