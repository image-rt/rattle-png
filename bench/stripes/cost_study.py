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

from measure_team import (
    CARRY, CARRY_DRIVERS, COMBINED, COMBINED_DRIVERS, COST, COST_BINARIES, DISPATCH, EMISSION, EMISSION_DRIVERS,
    LAYOUT, LAYOUT_BINARIES, PHOTOS, POOLS, PROBES, PROBE_BINARIES,
    RECOVERY, RECOVERY_DRIVERS, SHIFT_GROUPS, SHIFTS, SHORTEN_DRIVERS, SHORTENING,
    GRAIN, GRAIN_SMT, STEAL, STEAL_SMT, SIBLINGS, REUSE, REUSE_DRIVERS, ADJACENT, ADJACENT_DRIVERS, SETTLE, SETTLE_DRIVERS, REACH, REACH_DRIVERS,
    WRITES, WRITE_DRIVERS, SUFFIX, SUFFIX_BINARIES, TOKEN_DRIVERS, TOKENS, command, order, run,
)
from team_report import p95, pool, read, summarize

DRIVERS = ("stripes-handoff", *COST_BINARIES)
SUFFIX_DRIVERS = ("stripes-handoff", *SUFFIX_BINARIES)
LAYOUT_DRIVERS = ("stripes-handoff", *LAYOUT_BINARIES)
STABLE_DRIVERS = ("stripes-alternating", "stripes-stable")
CACHE = ("L1-dcache-loads", "L1-dcache-load-misses", "dTLB-load-misses", "cache-misses")
# Zen 5 dispatch events, including read-modify-write operations.
MEMORY_OPS = ("ls_dispatch.ld_dispatch", "ls_dispatch.store_dispatch",
              "ls_dispatch.ld_st_dispatch", "ls_dispatch.all")
EVENTS = ("cycles", "instructions", "branches", "branch-misses")
DIMS = (768, 512, 3)
FRAMES = 18 * 6


def counters(lines, events=EVENTS):
    values = {}
    for row in csv.reader(lines):
        if not row or row[0].startswith("#"):
            continue
        key = row[2].removesuffix(":u")
        if key in values or not row[2].endswith(":u") or not float(row[4]) >= 99.0:
            raise ValueError("duplicate, unfiltered or multiplexed event")
        values[key] = int(row[0])
    if set(values) != set(events) or min(values.values()) <= 0:
        raise ValueError("incomplete hardware counters")
    return [values[k] for k in events]


def count_batch(path, stats, exe, mode, dims, workers, frames, events):
    group_spec = "{" + ",".join(k + ":u" for k in events) + "}"
    cmd = ["perf", "stat", "-x", ",", "-o", stats, "-e", group_spec, "--", run.BUILD / exe,
           "inplace", *map(str, dims), str(workers), str(math.prod(dims)), path, str(mode), str(frames)]
    result = subprocess.run(cmd, input=b"12" * frames, stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE, env=dict(os.environ, LC_ALL="C"))
    markers = result.stderr.splitlines()
    if result.returncode or len(markers) != frames * 2 or markers[::2] != [b"ready"] * frames:
        raise RuntimeError((exe, result.stderr[-500:]))
    return counters(stats.read_text().splitlines(), events)


def measure(folder, photos, rounds, drivers=DRIVERS, events=EVENTS):
    path, stats = folder / "raw", folder / "stats"
    frames = [(name, raw) for group, name, dims, raw in run.cases(False, photos)
              if group == "photos" and dims == DIMS]
    if len(frames) != 18 or not {name for name, _ in frames} <= PHOTOS:
        raise ValueError("expected 18 landscape Kodak images")
    with path.open("wb") as out:
        for _ in range(FRAMES // len(frames)):
            for _, raw in frames:
                out.write(raw)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["round", "driver", "frames", *events])
    shift = drivers in SHIFT_GROUPS
    workers = 8 if shift or drivers in (STABLE_DRIVERS, PROBE_BINARIES) else 7
    for i in range(rounds):
        for driver in order(drivers, i):
            exe, (mode,) = command(driver) if shift else (driver, (1,))
            counts = count_batch(path, stats, exe, mode, DIMS, workers, FRAMES, events)
            writer.writerow([i + 1, driver, FRAMES, *counts])
            sys.stdout.flush()


def report(rows, drivers=DRIVERS, events=EVENTS):
    samples = {}
    for row in rows:
        key = int(row["round"]), row["driver"]
        values = [int(row[k]) for k in events]
        if key in samples or int(row["frames"]) != FRAMES or min(values) <= 0:
            raise ValueError("invalid counter sample")
        samples[key] = values
    rounds = len(samples) // len(drivers)
    if not rounds or set(samples) != {(i+1, d) for i in range(rounds) for d in drivers}:
        raise ValueError("incomplete counter trials")
    print("Median events per frame over", rounds, "rounds")
    print("driver", *events)
    for driver in drivers:
        columns = zip(*(samples[i+1, driver] for i in range(rounds)), strict=True)
        print(driver, *(round(median(col) / FRAMES) for col in columns))


def windows(sweeps, study=COST):
    """Compare drivers within complete forward and reverse rotations."""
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
    track_wait = study in (SIBLINGS, STEAL, STEAL_SMT, GRAIN, GRAIN_SMT) and "max_wait_ns" in rows[0]
    metrics = ("ns", "cpu_ns", "max_wait_ns") if track_wait else ("ns", "cpu_ns")
    for r in rows:
        if int(r["position"]):
            block = (int(r["round"]) - 1) // width
            for metric in metrics:
                samples[metric, block, r["driver"]][r["image"]].append(int(r[metric]))
    total = max(int(r["round"]) for r in rows) // width
    print(total, "paired rotations of", width, "rounds each")
    comparisons = [(drivers[2], d) for d in drivers[3:]]
    if study == SIBLINGS:
        pair, smt4, smt2 = drivers[3:]
        comparisons.extend([(pair, smt2), (smt4, smt2)])
    if study in (ADJACENT, REUSE, STEAL, STEAL_SMT, GRAIN, GRAIN_SMT):
        plain, first, second = drivers[3:]
        comparisons.extend([(plain, first), (plain, second), (first, second)])
    if study in (REACH, SETTLE):
        first, second, combined = drivers[3:]
        comparisons.extend([(first, combined), (second, combined)])
    if study == WRITES:
        both, delay, group, cached, single = drivers[3:]
        comparisons.extend((both, d) for d in drivers[4:])
        comparisons.extend([(delay, group), (group, cached), (group, single), (cached, single)])
    if study == TOKENS:
        late, limit, early, both = drivers[3:]
        comparisons.extend([(late, limit), (late, early), (late, both), (limit, both), (early, both)])
    if study == COMBINED:
        # Compare emission within each planner, then each planning
        # change while holding the token loop fixed.
        fast, grouped, grouped_fast, minimum, minimum_fast = drivers[3:]
        comparisons.extend([(grouped, grouped_fast), (minimum, minimum_fast),
                            (fast, grouped_fast), (grouped, minimum),
                            (grouped_fast, minimum_fast), (fast, minimum_fast)])
    show_control = study in (COMBINED, TOKENS, WRITES, REACH, SETTLE, ADJACENT, REUSE, SIBLINGS, STEAL, STEAL_SMT, GRAIN, GRAIN_SMT)
    if show_control:
        print("control", end=" ")
    print("driver metric faster median_change min_change max_change")
    summaries = ("ns", "cpu_ns", "p95_ns")
    if study in (STEAL, STEAL_SMT, GRAIN, GRAIN_SMT):
        summaries += ("all_mean_ns", "p99_ns")
    for metric in summaries:
        def costs(driver):
            if metric in ("all_mean_ns", "p99_ns"):
                values = []
                for i in range(total):
                    calls = sorted(x for group in samples["ns", i, driver].values() for x in group)
                    values.append(mean(calls) if metric == "all_mean_ns" else calls[(99*len(calls)-1)//100])
                return values
            if metric == "p95_ns":
                return [p95(x for group in samples["ns", i, driver].values() for x in group)
                        for i in range(total)]
            return [mean(map(median, samples[metric, i, driver].values())) for i in range(total)]
        measured = {d: costs(d) for d in drivers[2:]}
        for control, driver in comparisons:
            changes = [value / ref - 1 for value, ref in zip(measured[driver], measured[control], strict=True)]
            if show_control:
                print(control, end=" ")
            print(driver, metric, sum(d < 0 for d in changes), f"{median(changes):+.2%}",
                  f"{min(changes):+.2%}", f"{max(changes):+.2%}")

    if track_wait:
        # A rotation can have zero wait, so compare absolute differences.
        waits = {d: [p95(x for group in samples["max_wait_ns", i, d].values() for x in group)
                     for i in range(total)] for d in drivers[2:]}
        print("control driver metric lower median_delta_us min_delta_us max_delta_us")
        for control, driver in comparisons:
            changes = [(v-b)/1000 for v, b in zip(waits[driver], waits[control], strict=True)]
            print(control, driver, "p95_wait", sum(d < 0 for d in changes),
                  f"{median(changes):+.2f}", f"{min(changes):+.2f}", f"{max(changes):+.2f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--photos", type=Path)
    mode.add_argument("--report")
    mode.add_argument("--windows", nargs="+", help="analyze measured Kodak sweeps by rotation")
    study = parser.add_mutually_exclusive_group()
    study.add_argument("--grain", action="store_true", help="compare stripe counts")
    study.add_argument("--grain-smt", action="store_true", help="compare stripe counts on SMT pairs")
    study.add_argument("--steal", action="store_true", help="compare pending stripe takeover")
    study.add_argument("--steal-smt", action="store_true", help="compare takeover on SMT pairs")
    study.add_argument("--siblings", action="store_true", help="compare SMT placements by rotation")
    study.add_argument("--reuse", action="store_true", help="compare suffix price buffers")
    study.add_argument("--adjacent", action="store_true", help="compare adjacent suffix calculations")
    study.add_argument("--settle", action="store_true", help="compare reverse loops")
    study.add_argument("--reach", action="store_true", help="compare long-match variants")
    study.add_argument("--writes", action="store_true", help="compare grouped token writes")
    study.add_argument("--tokens", action="store_true", help="compare deferred checks with Lead Fast")
    study.add_argument("--carry", action="store_true", help="compare suffix prices with Lead Fast")
    study.add_argument("--combined", action="store_true", help="compare planners and token loops")
    study.add_argument("--emission", action="store_true", help="compare leading literals in token loops")
    study.add_argument("--recovery", action="store_true", help="compare four-position cover checks")
    study.add_argument("--shortening", action="store_true", help="compare wide match alternatives")
    study.add_argument("--pools", action="store_true", help="compare rotations with CPU sets")
    study.add_argument("--dispatch", action="store_true", help="compare rotations with grouped dispatch")
    study.add_argument("--shifts", action="store_true", help="analyze full timing rotations with boundary shifts")
    study.add_argument("--probes", action="store_true", help="compare eight-worker match probes")
    study.add_argument("--tuning", action="store_true", help="compare eight-worker stripe keys")
    study.add_argument("--layout", action="store_true", help="compare planner storage layouts")
    metrics = parser.add_mutually_exclusive_group()
    metrics.add_argument("--cache", action="store_true", help="count cache events in a separate pass")
    metrics.add_argument("--memory-ops", action="store_true", help="count Zen 5 load/store dispatch events")
    study.add_argument("--suffix", action="store_true", help="use the paired suffix study drivers")
    parser.add_argument("--rounds", type=int, default=8)
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("need positive rounds")
    drivers = LAYOUT_DRIVERS if args.layout else SUFFIX_DRIVERS if args.suffix else DRIVERS
    if args.combined:
        drivers = COMBINED_DRIVERS
    if args.carry:
        drivers = CARRY_DRIVERS
    if args.tokens:
        drivers = TOKEN_DRIVERS
    if args.writes:
        drivers = WRITE_DRIVERS
    if args.reach:
        drivers = REACH_DRIVERS
    if args.settle:
        drivers = SETTLE_DRIVERS
    if args.reuse:
        drivers = REUSE_DRIVERS
    if args.adjacent:
        drivers = ADJACENT_DRIVERS
    if args.emission:
        drivers = EMISSION_DRIVERS
    if args.recovery:
        drivers = RECOVERY_DRIVERS
    if args.shortening:
        drivers = SHORTEN_DRIVERS
    if (args.steal or args.steal_smt or args.grain or args.grain_smt) and not args.windows:
        parser.error("takeover comparisons require --windows")
    if args.siblings and not args.windows:
        parser.error("--siblings requires --windows")
    if args.pools and not args.windows:
        parser.error("--pools requires --windows")
    if args.dispatch and not args.windows:
        parser.error("--dispatch requires --windows")
    if args.shifts and not args.windows:
        parser.error("--shifts requires --windows")
    if args.probes:
        drivers = PROBE_BINARIES
    if args.tuning:
        if args.windows:
            parser.error("use team_report.py for the multi-worker tuning study")
        drivers = STABLE_DRIVERS
    events = MEMORY_OPS if args.memory_ops else CACHE if args.cache else EVENTS
    if args.windows:
        if args.cache or args.memory_ops:
            parser.error("--windows takes timing data")
        matrix = LAYOUT if args.layout else SUFFIX if args.suffix else COST
        if args.probes or args.shifts:
            matrix = SHIFTS if args.shifts else PROBES
        if args.dispatch:
            matrix = DISPATCH
        if args.combined:
            matrix = COMBINED
        if args.carry:
            matrix = CARRY
        if args.tokens:
            matrix = TOKENS
        if args.writes:
            matrix = WRITES
        if args.reach:
            matrix = REACH
        if args.settle:
            matrix = SETTLE
        if args.reuse:
            matrix = REUSE
        if args.adjacent:
            matrix = ADJACENT
        if args.emission:
            matrix = EMISSION
        if args.recovery:
            matrix = RECOVERY
        if args.shortening:
            matrix = SHORTENING
        if args.pools:
            matrix = POOLS
        if args.grain or args.grain_smt:
            matrix = GRAIN if args.grain else GRAIN_SMT
        if args.steal or args.steal_smt:
            matrix = STEAL if args.steal else STEAL_SMT
        if args.siblings:
            matrix = SIBLINGS
        return windows([list(read(path)) for path in args.windows], matrix)
    if args.report:
        return report(read(args.report), drivers, events)
    with tempfile.TemporaryDirectory() as tmp:
        measure(Path(tmp), args.photos, args.rounds, drivers, events)


if __name__ == "__main__":
    main()
