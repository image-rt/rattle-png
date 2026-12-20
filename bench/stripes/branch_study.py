"""Sample user-space branch misses or cycles in the reverse planner studies."""
import argparse
from collections import Counter
import csv
import math
from pathlib import Path
import subprocess
import sys
import tempfile

from cost_study import DIMS, read
from measure_team import (
    REUSE_DRIVERS, ADJACENT_DRIVERS, SETTLE_DRIVERS, REACH_DRIVERS, WRITE_DRIVERS, TOKEN_DRIVERS, CARRY_DRIVERS,
    COMBINED_DRIVERS, PHOTOS, command, run,
)

PERIOD = 1009
CYCLE_PERIOD = 100003
FRAMES = 360
LENGTHEN = "deflate::wide_plan::impl-WidePlan::lengthen"
SYMBOLS = ("deflate::wide_plan::add_up", "deflate::planned::hurry", "deflate::planned::follow")


def symbol_counts(lines):
    counts = Counter()
    for line in lines:
        if not line.strip():
            continue
        address, symbol = line.split(maxsplit=1)
        int(address, 16)
        counts[symbol.strip()] += 1
    return counts


def sample_counts(lines):
    counts = symbol_counts(lines)
    if not all(counts[s] for s in SYMBOLS):
        raise ValueError("missing samples or unresolved symbols")
    return [sum(counts.values()), *(counts[s] for s in SYMBOLS)]


def cycle_report(rows, drivers=CARRY_DRIVERS):
    samples = {(i, d): Counter() for i in (1, 2) for d in drivers}
    for row in rows:
        key = int(row["pass"]), row["driver"]
        name, n = row["symbol"], int(row["samples"])
        if (key not in samples or not name or name in samples[key] or n <= 0
                or int(row["period"]) != CYCLE_PERIOD or int(row["frames"]) != FRAMES):
            raise ValueError("invalid cycle sample")
        samples[key][name] = n
    if not all(c[SYMBOLS[0]] for c in samples.values()):
        raise ValueError("missing reverse planner cycle samples")
    show_lengthen = drivers in (REACH_DRIVERS, SETTLE_DRIVERS, ADJACENT_DRIVERS, REUSE_DRIVERS)
    if show_lengthen and not all(c[LENGTHEN] for c in samples.values()):
        raise ValueError("missing lengthen cycle samples")
    print("driver samples add_up share hurry follow" + (" lengthen share" if show_lengthen else ""))
    for driver in drivers:
        counts = samples[1, driver] + samples[2, driver]
        total = sum(counts.values())
        planner, fast, tail = (counts[s] for s in SYMBOLS)
        extra = (counts[LENGTHEN], f"{counts[LENGTHEN]/total:.2%}") if show_lengthen else ()
        print(driver, total, planner, f"{planner/total:.2%}", fast, tail, *extra)


def measure(folder, photos, cycle_drivers=None):
    builds, event, period = COMBINED_DRIVERS, "branch-misses:u", PERIOD
    if cycle_drivers:
        builds, event, period = cycle_drivers, "cycles:u", CYCLE_PERIOD
    path = folder / "frames"
    frames = [(name, raw) for group, name, dims, raw in run.cases(False, photos)
              if group == "photos" and dims == DIMS]
    if len(frames) != 18 or not {name for name, _ in frames} <= PHOTOS:
        raise ValueError("expected 18 landscape Kodak images")
    with path.open("wb") as out:
        for _ in range(FRAMES // len(frames)):
            for _, raw in frames:
                out.write(raw)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    fields = ["pass", "driver", "period", "frames"]
    if cycle_drivers:
        writer.writerow([*fields, "symbol", "samples"])
    else:
        writer.writerow([*fields, "samples", "add_up", "hurry", "follow"])
    for trial, drivers in enumerate((builds, builds[::-1]), 1):
        for driver in drivers:
            exe, args = command(driver)
            data = folder / f"{driver}-{trial}.data"
            cmd = ["perf", "record", "-B", "-o", data, "-e", event, "-c", str(period),
                   "--", run.BUILD / exe, "inplace", *map(str, DIMS), "8", str(math.prod(DIMS)), path,
                   *map(str, args), str(FRAMES)]
            result = subprocess.run(cmd, input=b"12"*FRAMES, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.PIPE, check=True)
            if result.stderr.splitlines().count(b"ready") != FRAMES:
                raise RuntimeError((driver, result.stderr[-500:]))
            lines = subprocess.check_output(["perf", "script", "-i", data, "-F", "ip,sym"], text=True)
            if cycle_drivers:
                counts = symbol_counts(lines.splitlines())
                if not counts[SYMBOLS[0]]:
                    raise ValueError("missing reverse planner cycle samples")
                for symbol, n in counts.most_common():
                    writer.writerow([trial, driver, period, FRAMES, symbol, n])
            else:
                writer.writerow([trial, driver, period, FRAMES, *sample_counts(lines.splitlines())])
            sys.stdout.flush()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--photos", type=Path)
    mode.add_argument("--report", help="summarize both passes of a cycle profile")
    study = parser.add_mutually_exclusive_group()
    study.add_argument("--carry", action="store_const", dest="drivers", const=CARRY_DRIVERS,
                       help="profile cycles by symbol for suffix variants")
    study.add_argument("--reuse", action="store_const", dest="drivers", const=REUSE_DRIVERS,
                       help="profile cycles for suffix price buffers")
    study.add_argument("--adjacent", action="store_const", dest="drivers", const=ADJACENT_DRIVERS,
                       help="profile cycles for adjacent suffix calculations")
    study.add_argument("--settle", action="store_const", dest="drivers", const=SETTLE_DRIVERS,
                       help="profile cycles by symbol for reverse loops")
    study.add_argument("--reach", action="store_const", dest="drivers", const=REACH_DRIVERS,
                       help="profile cycles by symbol for long matches")
    study.add_argument("--writes", action="store_const", dest="drivers", const=WRITE_DRIVERS,
                       help="profile cycles by symbol for grouped writes")
    study.add_argument("--tokens", action="store_const", dest="drivers", const=TOKEN_DRIVERS,
                       help="profile cycles by symbol for token checks")
    args = parser.parse_args()
    if args.report:
        if not args.drivers:
            parser.error("--report requires a cycle study flag")
        cycle_report(read(args.report), args.drivers)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            measure(Path(tmp), args.photos, args.drivers)
