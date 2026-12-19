"""Measure eight-worker wall time per stripe and CPU time per task, ranked separately."""
import argparse
from collections import defaultdict
import csv
from pathlib import Path
import random
from statistics import mean, median
import sys
import tempfile

from handoff_study import slowest
from measure_team import PHOTOS, SHIFT_ROWS, command, order, prepare
from series import invoke, run
from team_report import read

N = 8


def trace(folder, photos, rounds, writer, narrow=False, shift=None):
    driver = "stripes-narrow" if narrow else "stripes-stable"
    control = f"stripes-shift{shift}" if shift else "stripes-stable"
    mode = 1
    if shift:
        driver, (mode,) = command(control)
    groups, sources, expected = prepare(folder, photos, {"control": [(control, N)]})
    rng = random.Random(8194)
    fields = [f"{kind}{i}" for i in range(N) for kind in ("work", "lag")]
    writer.writerow(["round", "image", "input_sha256", "output_sha256", "ns", "setup", "collected",
                     *fields, "cpu_ns", *(f"rank{i}" for i in range(N))])
    batch = folder / "batch"
    for trial in range(rounds):
        for dims, names in order(list(groups.items()), trial):
            rng.shuffle(names)
            sequence = [names[-1], *names]
            batch.write_bytes(b"".join((folder / name).read_bytes() for name in sequence + [sequence[0]]))
            calls = invoke(driver, dims, N, batch, len(sequence)+1, mode+10, inplace=True, cpu=True, ranked=True)
            for i, (name, call) in enumerate(zip(sequence, calls, strict=True)):
                png, ns, _, _, *detail = call
                digest = run.digest(png)
                if digest != expected[name, control, N]:
                    raise ValueError("different PNG from serial stripes")
                if i:
                    writer.writerow([trial+1, name, sources[name], digest, ns, *detail])


def report(rows, image=None):
    samples, identity = defaultdict(dict), {}
    rounds = set()
    for r in rows:
        name, trial = r["image"], int(r["round"])
        digest = r["input_sha256"], r["output_sha256"]
        if name not in PHOTOS or trial in samples[name] or identity.setdefault(name, digest) != digest:
            raise ValueError("invalid or duplicate trace")
        ns, setup, collected, cpu = (int(r[k]) for k in ("ns", "setup", "collected", "cpu_ns"))
        work, lag, ranks = ([int(r[f"{k}{i}"]) for i in range(N)] for k in ("work", "lag", "rank"))
        if (not 0 <= setup <= collected <= ns or min(work+ranks) <= 0 or min(lag) < 0
                or max(work) > collected-setup or max(lag) > ns or ranks != sorted(ranks) or sum(ranks) != cpu):
            raise ValueError("invalid worker timing")
        rounds.add(trial)
        samples[name][trial] = work, (ns, mean(work), max(work), mean(ranks), max(ranks), ns-collected)
    if (set(samples) != PHOTOS or rounds != set(range(1, len(rounds)+1)) or len(rounds) % 2
            or any(set(trials) != rounds for trials in samples.values())):
        raise ValueError("incomplete trace")
    if image:
        lanes, times = zip(*samples[image].values())
        print(image, "work_us", *(f"{median(v)/1000:.1f}" for v in zip(*lanes)))
        print(image, "mean_cpu_us max_cpu_us", *(f"{median(v)/1000:.1f}" for v in list(zip(*times))[3:5]))
    matches, medians = 0, []
    for trials in samples.values():
        work, times = zip(*(trials[i] for i in sorted(rounds)))
        half = len(rounds)//2
        first = slowest(work[:half])
        matches += first is not None and first == slowest(work[half:])
        medians.append(tuple(map(median, zip(*times))))
    print("total_us mean_work_us max_work_us mean_cpu_us max_cpu_us assembly_us same_slowest")
    print(*(f"{mean(column)/1000:.1f}" for column in zip(*medians)), matches)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--photos", type=Path)
    mode.add_argument("--report")
    trial = parser.add_mutually_exclusive_group()
    trial.add_argument("--shift", type=int, choices=SHIFT_ROWS, help="trace both moved cuts")
    parser.add_argument("--image", choices=sorted(PHOTOS), help="report median stripe times for this photo")
    trial.add_argument("--narrow", action="store_true", help="trace Narrow against Stable PNGs")
    parser.add_argument("--rounds", type=int, default=16)
    args = parser.parse_args()
    if args.report:
        report(read(args.report), args.image)
    else:
        if args.rounds < 2 or args.rounds % 2:
            parser.error("need a positive even number of rounds")
        with tempfile.TemporaryDirectory() as tmp:
            trace(Path(tmp), args.photos, args.rounds, csv.writer(sys.stdout, lineterminator="\n"), args.narrow, args.shift)
