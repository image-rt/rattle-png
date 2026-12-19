"""Check Smooth decisions against independently encoded Shift and Whole IDATs."""
import argparse
from collections import defaultdict
from contextlib import redirect_stdout
from io import StringIO
from statistics import median
import csv
from pathlib import Path
import sys
import tempfile

from history_study import images
from key_study import parts
from series import run
from shift_study import repeated
from team_report import pool, read, summarize

SETS = ("original", "flipped", "repeated")
DRIVERS = ("shift", "whole", "smooth")


def use_whole(rows):
    sample = rows[1::64]
    return bool(sample) and sum(min(b, 256-b, 16) for b in sample) < 4 * len(sample)


def check(folder, dims, raw):
    source, png = folder / "raw", folder / "check.png"
    source.write_bytes(raw)
    original = run.invoke("original", "encode", dims, 6, source)[0]
    encoded = [run.invoke("stripes-" + d, "encode", dims, 8, source, 2)[0] for d in DRIVERS]
    choices = []
    for shift, whole, smooth in zip(*(parts(image, dims) for image in encoded), strict=True):
        take = use_whole(shift[1])
        if shift[1] != whole[1] or smooth != (whole if take else shift):
            raise ValueError("unexpected residual rows or stripe IDAT")
        choices.append("W" if take else "S")
    if len(choices) != 8:
        raise ValueError("expected eight stripes")
    for image in encoded:
        png.write_bytes(image)
        if run.invoke("image-png", "decode", dims, 6, png)[0] != raw:
            raise ValueError("changed pixels")
    return [len(original), *map(len, encoded), *map(run.digest, encoded), "".join(choices)]


def report(rows):
    groups = defaultdict(dict)
    for row in rows:
        group = row["set"]
        key = row["group"], row["image"]
        choices = row["choices"]
        if group not in SETS or key in groups[group] or len(choices) != 8 or set(choices) - set("SW"):
            raise ValueError("invalid or duplicate decision")
        if min(int(row[d]) for d in ("original", *DRIVERS)) <= 0:
            raise ValueError("invalid size")
        for flag, name in (("W", "whole"), ("S", "shift")):
            if choices == flag * 8 and any(row[name+s] != row["smooth"+s] for s in ("", "_sha256")):
                raise ValueError("inconsistent uniform choice")
        groups[group][key] = row
    if not groups or any(groups[k].keys() != groups["original"].keys() for k in SETS):
        raise ValueError("missing comparison")
    print("set driver images within_1% total_growth worst_growth exceptions")
    for group in SETS:
        items = groups[group].values()
        print(group, "whole choices", sum(row["choices"].count("W") for row in items), "of", 8*len(items))
        for d in DRIVERS:
            original = sum(int(row["original"]) for row in items)
            bad = [r["image"] for r in items if 100 * int(r[d]) > 101 * int(r["original"])]
            worst = max(int(r[d])/int(r["original"]) - 1 for r in items)
            print(group, d, len(items), len(items)-len(bad),
                  f"{sum(int(r[d]) for r in items)/original-1:+.3%}", f"{worst:+.3%}", *bad)


def by_choices(decisions, timings):
    """Compare each photo with itself, grouping by the number of simplified stripes."""
    rows = list(timings)
    with redirect_stdout(StringIO()):
        summarize(rows)
    control = {r["image"]: r for r in decisions if r["set"] == "original" and r["group"] == "photos"}
    costs = defaultdict(list)
    for r in rows:
        if r["mode"] != "shortening":
            raise ValueError("expected shortening timings")
        if r["driver"] not in ("inplace-pool4", "inplace-smooth") or not int(r["position"]):
            continue
        d = "shift" if r["driver"] == "inplace-pool4" else "smooth"
        name = r["image"]
        decision = control.get(name)
        if (not decision or r["input_sha256"] != decision["input_sha256"]
                or decision[d+"_sha256"] != r["output_sha256"] or int(decision[d]) != int(r["bytes"])):
            raise ValueError("different choices or timing inputs")
        costs[name, d].append(int(r["cpu_ns"]))
    print("whole_stripes photos lower_cpu median_cpu_change")
    for lo, hi in ((0, 0), (1, 4), (5, 8)):
        changes = [median(costs[name, "smooth"])/median(costs[name, "shift"])-1
                   for name, row in control.items() if lo <= row["choices"].count("W") <= hi]
        if changes:
            print(f"{lo}-{hi}", len(changes), sum(x < 0 for x in changes), f"{median(changes):+.2%}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report")
    parser.add_argument("--timings", nargs="+", help="group matched CPU observations by stripe decisions")
    for name in ("photos", "extra", "unseen"):
        parser.add_argument("--" + name, type=Path)
    args = parser.parse_args()
    if args.report:
        rows = list(read(args.report))
        report(rows)
        if args.timings:
            by_choices(rows, pool(read(path) for path in args.timings))
        return
    if args.timings:
        parser.error("--timings requires a decision report")
    if not all((args.photos, args.extra, args.unseen)):
        parser.error("supply all image directories")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["group", "image", "set", "input_sha256", "original", *DRIVERS,
                     *(d+"_sha256" for d in DRIVERS), "choices"])
    with tempfile.TemporaryDirectory() as tmp:
        for group, name, dims, raw in images(args.photos, args.extra, args.unseen):
            pitch = dims[0]*dims[2]
            flipped = b"".join(raw[i:i+pitch] for i in range(len(raw)-pitch, -1, -pitch))
            for label, frame in zip(SETS, (raw, flipped, repeated(dims, raw)), strict=True):
                writer.writerow([group, name, label, run.digest(frame), *check(Path(tmp), dims, frame)])


if __name__ == "__main__":
    main()
