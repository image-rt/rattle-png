"""Record stripe owners separately from the uninstrumented latency sweeps."""
import argparse
from collections import Counter, defaultdict
import csv
import os
from pathlib import Path
import sys
import tempfile

from measure_team import (PHOTOS, STEAL, STEAL_CODES, STEAL_DRIVERS, STEAL_SMT,
                          assignment, check_siblings, command, order)
from series import invoke, run
from team_report import read

ROUNDS = 8
WORKERS = 8


def owners(driver, lanes):
    if len(lanes) != WORKERS or any(x not in range(WORKERS) for x in lanes):
        raise ValueError("invalid owner list")
    if driver not in STEAL_CODES:
        raise ValueError("unknown takeover policy")
    if driver != "stripes-scan" and any(x not in (i, WORKERS-1) for i, x in enumerate(lanes)):
        raise ValueError("non-caller stole a stripe")
    return sum(i != x for i, x in enumerate(lanes)), max(Counter(lanes).values())


def measure(folder, photos, limited=False):
    # In the stress run every child inherits CPUs 0-1. Eight workers
    # must time-share those two cores, increasing the chance of a late start.
    studies = [{"limited": None}] if limited else [STEAL, STEAL_SMT]
    grouped = defaultdict(list)
    for group, name, dims, pixels in run.cases(False, photos):
        if group == "photos":
            grouped[dims].append((name, pixels))
    if {name for batch in grouped.values() for name, _ in batch} != PHOTOS:
        raise ValueError("expected the Kodak corpus")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["mode", "round", "driver", "image", "input_sha256", "output_sha256", "owners"])
    batch = folder / "frames"
    for trial in range(ROUNDS):
        for dims, images in grouped.items():
            frames = [images[-1], *images]
            batch.write_bytes(b"".join(pixels for _, pixels in frames))
            fixed = invoke("stripes-plain8", dims, WORKERS, batch, len(frames), 2, inplace=True)
            for study in order(studies, trial):
                mode, = study
                for driver in order(STEAL_DRIVERS[1:], trial):
                    exe, (code,) = command(driver)
                    calls = invoke(exe, dims, WORKERS, batch, len(frames), code+10, inplace=True,
                                   cores=None if limited else assignment(study, driver, trial))
                    for i, ((name, raw), base, result) in enumerate(zip(frames, fixed, calls, strict=True)):
                        if base[0] != result[0]:
                            raise ValueError((name, driver, "changed PNG"))
                        # PNG, ns, base, peak, setup, collected, then (work, lag, owner) per lane.
                        lanes = result[8::3]
                        owners(driver, lanes)
                        if i:
                            writer.writerow([mode, trial+1, driver, name, run.digest(raw),
                                             run.digest(result[0]), "".join(map(str, lanes))])


def report(rows, limited=False):
    modes = ("limited",) if limited else ("steal", "steal-smt")
    reference = Path(__file__).resolve().parents[1] / "results/recovery-choices.csv.gz"
    expected = {r["image"]: (r["input_sha256"], r["shift_sha256"]) for r in read(str(reference))
                if r["group"] == "photos" and r["set"] == "original"}
    pending = {(mode, d, i, name) for mode in modes for d in STEAL_CODES
               for i in range(1, ROUNDS+1) for name in PHOTOS}
    groups = defaultdict(list)
    for r in rows:
        mode, d, name = r["mode"], r["driver"], r["image"]
        key = mode, d, int(r["round"]), name
        if key not in pending:
            raise ValueError("duplicate or unexpected observation")
        pending.remove(key)
        if (r["input_sha256"], r["output_sha256"]) != expected[name]:
            raise ValueError("changed image or PNG")
        groups[mode, d].append(owners(d, tuple(map(int, r["owners"]))))
    if pending:
        raise ValueError("incomplete owner trace")
    print("mode driver frames affected stripes_transferred max_per_worker")
    for mode in modes:
        for d in STEAL_CODES:
            taken, maxima = zip(*groups[mode, d], strict=True)
            print(mode, d, len(taken), sum(n > 0 for n in taken), sum(taken), max(maxima))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--report")
    mode.add_argument("--photos", type=Path)
    parser.add_argument("--limited", action="store_true", help="trace eight workers on CPUs 0 and 1")
    args = parser.parse_args()
    if args.report:
        report(read(args.report), args.limited)
    else:
        if args.limited:
            if os.sched_getaffinity(0) != {0, 1}:
                parser.error("use taskset -c 0-1 for the limited trace")
        else:
            check_siblings(os.sched_getaffinity(0))
        with tempfile.TemporaryDirectory() as tmp:
            measure(Path(tmp), args.photos, args.limited)
