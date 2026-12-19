"""Count one-worker events on controlled pairs of repeated Paeth residuals."""
import argparse
import csv
from pathlib import Path
import random
from statistics import median
import sys
import tempfile

from cost_study import EVENTS, count_batch, read
from measure_team import REACH_DRIVERS, command, order
from series import invoke, run

DIMS = (65536, 1, 3)
FRAMES = 16
ROUNDS = 2 * len(REACH_DRIVERS)
CASES = ("noise", "7", "8", "11", "12", "15", "16", "23", "24", "40", "mixed")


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


def measure(folder):
    batch, stats, png = (folder / name for name in ("raw", "stats", "out.png"))
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["case", "round", "driver", "frames", *EVENTS])
    for case in CASES:
        rng = random.Random(8326)
        frames = [pixels(case, rng) for _ in range(FRAMES)]
        batch.write_bytes(b"".join(frames))
        expected = None
        for driver in REACH_DRIVERS:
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
        for i in range(ROUNDS):
            for driver in order(REACH_DRIVERS, i):
                exe, (mode,) = command(driver)
                counts = count_batch(batch, stats, exe, mode, DIMS, 1, FRAMES, EVENTS)
                writer.writerow([case, i+1, driver, FRAMES, *counts])
            sys.stdout.flush()


def report(rows):
    samples = {}
    for row in rows:
        key = row["case"], row["driver"], int(row["round"])
        values = [int(row[k]) for k in EVENTS]
        if key in samples or min(values) <= 0 or int(row["frames"]) != FRAMES:
            raise ValueError("invalid repeat sample")
        samples[key] = values
    rounds = range(1, ROUNDS+1)
    if set(samples) != {(c, d, i) for c in CASES for d in REACH_DRIVERS for i in rounds}:
        raise ValueError("incomplete repeat study")
    print("case driver", *EVENTS, "cycle_change paired_wins")
    for case in CASES:
        control = [samples[case, REACH_DRIVERS[0], i][0] for i in rounds]
        for driver in REACH_DRIVERS:
            columns = list(zip(*(samples[case, driver, i] for i in rounds), strict=True))
            changes = [x/y-1 for x, y in zip(columns[0], control, strict=True)]
            print(case, driver, *(round(median(col)/FRAMES) for col in columns),
                  f"{median(changes):+.2%}", sum(x < 0 for x in changes))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report")
    args = parser.parse_args()
    if args.report:
        report(read(args.report))
    else:
        with tempfile.TemporaryDirectory() as tmp:
            measure(Path(tmp))
