"""Count one-worker events on controlled pairs of repeated Paeth residuals."""
import argparse
import csv
from pathlib import Path
import random
from statistics import median
import sys
import tempfile

from cost_study import EVENTS, count_batch, read
from measure_team import REUSE_DRIVERS, ADJACENT_DRIVERS, REACH_DRIVERS, SETTLE_DRIVERS, command, order
from series import invoke, run

DIMS = (65536, 1, 3)
FRAMES = 16
ROUNDS = 2 * len(REACH_DRIVERS)
CASES = ("noise", "7", "8", "11", "12", "15", "16", "23", "24", "40", "mixed")
# Compare short runs with lengths around backward and forward cover limits.
REUSE_CASES = ("noise", "3", "4", "7", "8", "9", "10", "15", "23", "24", "258", "mixed")
ADJACENT_CASES = ("noise", "2", "3", "4", "5", "7", "8", "23", "24", "258", "mixed")
SETTLE_CASES = ("noise", "7", "8", "23", "24", "25", "239", "240", "241", "258", "mixed")


def pixels(case, rng, width=DIMS[0], channels=DIMS[2]):
    size = width * channels
    row = bytearray(rng.randbytes(size)) if case == "noise" else bytearray()
    # Distinct separators bound the duplicated run on either side.
    while len(row) < size:
        repeat = rng.randbytes(rng.randint(8, 23) if case == "mixed" else int(case))
        row.extend(repeat + b"\x01" + repeat + b"\x02\x03")
    del row[size:]
    for i in range(channels, size):
        row[i] = (row[i] + row[i-channels]) & 255
    return bytes(row)


def measure(folder, drivers=REACH_DRIVERS, cases=CASES):
    batch, stats, png = (folder / name for name in ("raw", "stats", "out.png"))
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["case", "round", "driver", "frames", *EVENTS])
    for case in cases:
        rng = random.Random(8326)
        frames = [pixels(case, rng) for _ in range(FRAMES)]
        batch.write_bytes(b"".join(frames))
        expected = None
        for driver in drivers:
            exe, (mode,) = command(driver)
            outputs = [r[0] for r in invoke(exe, DIMS, 1, batch, FRAMES, mode, inplace=True)]
            if expected is None:
                expected = outputs
                for image, raw in zip(outputs, frames, strict=True):
                    png.write_bytes(image)
                    if run.invoke("image-png", "decode", DIMS, 6, png)[0] != raw:
                        raise ValueError("changed pixels")
            elif outputs != expected:
                raise ValueError("changed output")
        for i in range(2 * len(drivers)):
            for driver in order(drivers, i):
                exe, (mode,) = command(driver)
                counts = count_batch(batch, stats, exe, mode, DIMS, 1, FRAMES, EVENTS)
                writer.writerow([case, i+1, driver, FRAMES, *counts])
            sys.stdout.flush()


def report(rows, drivers=REACH_DRIVERS, cases=CASES):
    samples = {}
    for row in rows:
        key = row["case"], row["driver"], int(row["round"])
        values = [int(row[k]) for k in EVENTS]
        if key in samples or min(values) <= 0 or int(row["frames"]) != FRAMES:
            raise ValueError("invalid repeat sample")
        samples[key] = values
    rounds = range(1, 2 * len(drivers) + 1)
    if set(samples) != {(c, d, i) for c in cases for d in drivers for i in rounds}:
        raise ValueError("incomplete repeat study")
    print("case driver", *EVENTS, "cycle_change paired_wins")
    for case in cases:
        control = [samples[case, drivers[0], i][0] for i in rounds]
        for driver in drivers:
            columns = list(zip(*(samples[case, driver, i] for i in rounds), strict=True))
            changes = [x/y-1 for x, y in zip(columns[0], control, strict=True)]
            print(case, driver, *(round(median(col)/FRAMES) for col in columns),
                  f"{median(changes):+.2%}", sum(x < 0 for x in changes))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--reuse", action="store_true", help="compare suffix price buffers on repeated strings")
    mode.add_argument("--adjacent", action="store_true", help="compare paired suffixes on repeated strings")
    mode.add_argument("--settle", action="store_true", help="compare reverse loops at cover boundaries")
    parser.add_argument("--report")
    args = parser.parse_args()
    study = (SETTLE_DRIVERS, SETTLE_CASES) if args.settle else (REACH_DRIVERS, CASES)
    if args.reuse:
        study = REUSE_DRIVERS, REUSE_CASES
    if args.adjacent:
        study = ADJACENT_DRIVERS, ADJACENT_CASES
    if args.report:
        report(read(args.report), *study)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            measure(Path(tmp), *study)
