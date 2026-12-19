"""Time each lane independently and estimate how long completed stripes wait."""
import argparse
from collections import defaultdict
import csv
from pathlib import Path
import random
from statistics import mean, median
import sys
import tempfile

from measure_team import PHOTOS, PLACED, binary, command, order, placement, prepare
from series import invoke, run
from team_report import read


def trace(folder, photos, rounds, writer):
    groups, sources, expected = prepare(folder, photos, {"control": [("inplace-lean15", 7)]})
    rng = random.Random(8194)
    fields = [f"{kind}{i}" for i in range(7) for kind in ("work", "lag")]
    writer.writerow(["round", "image", "driver", "input_sha256", "output_sha256",
                     "ns", "setup", "collected", *fields])
    batch = folder / "batch"
    for trial in range(rounds):
        for dims, names in order(list(groups.items()), trial):
            rng.shuffle(names)
            batch.write_bytes(b"".join((folder / name).read_bytes() for name in [names[-1], *names]))
            for driver, n in order(PLACED, trial):
                exe, (mode,) = command(binary(driver))
                calls = invoke(exe, dims, n, batch, len(names) + 1, mode + 10, inplace=True,
                               cores=placement(driver, trial))
                for i, (name, call) in enumerate(zip([names[-1], *names], calls, strict=True)):
                    png, ns, _, _, *detail = call
                    digest = run.digest(png)
                    if digest != expected[name, "stripes-lean15", n]:
                        raise ValueError("different PNG from lean build")
                    if i:
                        writer.writerow([trial + 1, name, driver, sources[name], digest, ns, *detail])


def slowest(rows):
    """Return the unique slowest lane by median work, or None for a tie."""
    typical = list(map(median, zip(*rows)))
    peak = max(typical)
    return typical.index(peak) if typical.count(peak) == 1 else None


def report(rows):
    trials, samples, identity = set(), set(), {}
    lanes = defaultdict(dict)
    measurements = defaultdict(lambda: defaultdict(list))
    for row in rows:
        trial, name, driver = int(row["round"]), row["image"], row["driver"]
        key = trial, name, driver
        if name not in PHOTOS or (driver, 7) not in PLACED or key in samples:
            raise ValueError("invalid or duplicate trace")
        digest = row["input_sha256"], row["output_sha256"]
        if identity.setdefault(name, digest) != digest:
            raise ValueError("trace input or PNG changed")
        trials.add(trial)
        samples.add(key)
        ns, setup, collected = (int(row[k]) for k in ("ns", "setup", "collected"))
        work = [int(row[f"work{i}"]) for i in range(7)]
        lag = [int(row[f"lag{i}"]) for i in range(7)]
        if (not 0 <= setup <= collected <= ns or ns == 0 or min(work + lag) < 0
                or max(work) > collected - setup or max(lag) > ns):
            raise ValueError("invalid timing")
        lanes[driver, name][trial] = work
        measurements[driver][name].append((setup, mean(work), max(work), mean(lag), min(lag),
                                            ns - collected, ns))
    if (not trials or trials != set(range(1, len(trials)+1))
            or len(samples) != len(trials) * len(PLACED) * len(PHOTOS)):
        raise ValueError("incomplete trace")
    print("driver setup_us mean_work_us max_work_us mean_lag_us last_lag_us assembly_us total_us")
    for driver, _ in PLACED:
        medians = [tuple(map(median, zip(*values))) for values in measurements[driver].values()]
        print(driver, *(f"{mean(column)/1000:.1f}" for column in zip(*medians)))

    if len(trials) % 2 == 0:
        half = len(trials) // 2
        print("driver same_slowest_across_halves")
        for driver, _ in PLACED:
            matches = 0
            for name in PHOTOS:
                ordered = [lanes[driver, name][i] for i in sorted(trials)]
                first = slowest(ordered[:half])
                matches += first is not None and first == slowest(ordered[half:])
            print(driver, matches)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--photos", type=Path)
    source.add_argument("--report")
    parser.add_argument("--rounds", type=int, default=16)
    args = parser.parse_args()
    if args.report:
        return report(read(args.report))
    if args.rounds <= 0:
        parser.error("need positive rounds")
    with tempfile.TemporaryDirectory() as tmp:
        trace(Path(tmp), args.photos, args.rounds, csv.writer(sys.stdout, lineterminator="\n"))


if __name__ == "__main__":
    main()
