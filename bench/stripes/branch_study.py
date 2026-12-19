"""Locate user-space branch miss samples in the paired planner builds."""
import argparse
from collections import Counter
import csv
import math
from pathlib import Path
import subprocess
import sys
import tempfile

from cost_study import DIMS
from measure_team import COMBINED_DRIVERS, PHOTOS, command, run

PERIOD = 1009
FRAMES = 360
SYMBOLS = ("deflate::wide_plan::add_up", "deflate::planned::hurry", "deflate::planned::follow")


def sample_counts(lines):
    counts = Counter()
    for line in lines:
        if not line.strip():
            continue
        address, symbol = line.split(maxsplit=1)
        int(address, 16)
        counts[symbol.strip()] += 1
    if not all(counts[s] for s in SYMBOLS):
        raise ValueError("missing samples or unresolved symbols")
    return [sum(counts.values()), *(counts[s] for s in SYMBOLS)]


def measure(folder, photos):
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
    writer.writerow(["pass", "driver", "period", "frames", "samples", "add_up", "hurry", "follow"])
    for trial, drivers in enumerate((COMBINED_DRIVERS, COMBINED_DRIVERS[::-1]), 1):
        for driver in drivers:
            exe, args = command(driver)
            data = folder / f"{driver}-{trial}.data"
            cmd = ["perf", "record", "-B", "-o", data, "-e", "branch-misses:u", "-c", str(PERIOD),
                   "--", run.BUILD / exe, "inplace", *map(str, DIMS), "8", str(math.prod(DIMS)), path,
                   *map(str, args), str(FRAMES)]
            result = subprocess.run(cmd, input=b"12"*FRAMES, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.PIPE, check=True)
            if result.stderr.splitlines().count(b"ready") != FRAMES:
                raise RuntimeError((driver, result.stderr[-500:]))
            lines = subprocess.check_output(["perf", "script", "-i", data, "-F", "ip,sym"], text=True)
            writer.writerow([trial, driver, PERIOD, FRAMES, *sample_counts(lines.splitlines())])
            sys.stdout.flush()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--photos", type=Path, required=True)
    with tempfile.TemporaryDirectory() as tmp:
        measure(Path(tmp), parser.parse_args().photos)
