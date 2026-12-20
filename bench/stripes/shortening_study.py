"""Check stripe decisions against independently encoded IDATs."""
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
from measure_team import (
    BLANK_DRIVERS, LOOK_DRIVERS, GRAIN_CODES, STEAL_DRIVERS, REUSE_DRIVERS, ADJACENT_DRIVERS, SETTLE_DRIVERS, REACH_DRIVERS, WRITE_DRIVERS, TOKEN_DRIVERS, CARRY_DRIVERS,
    COMBINED_DRIVERS, EMISSION_DRIVERS, command,
)
from series import invoke, run
from shift_study import repeated
from team_report import pool, read, summarize

SETS = ("original", "flipped", "repeated")
# The first three paths are the baseline, unconditional alternative and selector.
DRIVERS = ("shift", "whole", "smooth")
RECOVERY_PATHS = ("shift", "quarter", "rebate", "whole4", "shift4")


def use_whole(rows):
    sample = rows[1::64]
    return bool(sample) and sum(min(b, 256-b, 16) for b in sample) < 4 * len(sample)


def use_quarter(rows):
    sample = rows[1::64]
    return (bool(sample) and 2 * sample.count(0) < len(sample)
            and 2 * sum(min(b, 256-b, 16) for b in sample) < 7 * len(sample))


def mirror(dims, raw):
    w, h, channels = dims
    pitch = w * channels
    out = bytearray(len(raw))
    for at in range(0, h * pitch, pitch):
        for c in range(channels):
            out[at+c:at+pitch:channels] = raw[at+c:at+pitch:channels][::-1]
    return bytes(out)


def undiscounted(dims, shift, whole, choices):
    """Replay the same stripe decisions using Whole4 at the original prices."""
    chunks = []
    for flag, (a, rows), (b, other) in zip(choices, parts(shift, dims), parts(whole, dims), strict=True):
        if rows != other:
            raise ValueError("different stripe boundaries")
        chunks.append(b if flag == "W" else a)
    # Keep the separate zlib header and Adler-32 IDATs plus IEND.
    header = len(run.png_header(dims)) + 14
    return shift[:header] + b"".join(chunks) + shift[-28:]


def check(folder, dims, raw, recovery=False):
    drivers = RECOVERY_PATHS if recovery else DRIVERS
    source, png = folder / "raw", folder / "check.png"
    source.write_bytes(raw)
    original = run.invoke("original", "encode", dims, 6, source)[0]
    encoded = [run.invoke("stripes-" + d, "encode", dims, 8, source, 2)[0] for d in drivers]
    if recovery and encoded[0] != encoded[drivers.index("shift4")]:
        raise ValueError("Shift4 changed the bitstream")
    choices = []
    for shift, alternative, selected in zip(*(parts(image, dims) for image in encoded[:3]), strict=True):
        take = use_quarter(shift[1]) if recovery else use_whole(shift[1])
        if shift[1] != alternative[1] or selected != (alternative if take else shift):
            raise ValueError("unexpected residual rows or stripe IDAT")
        choices.append("W" if take else "S")
    if len(choices) != 8:
        raise ValueError("expected eight stripes")
    if recovery:
        encoded.append(undiscounted(dims, encoded[0], encoded[drivers.index("whole4")], choices))
    for image in encoded:
        png.write_bytes(image)
        if run.invoke("image-png", "decode", dims, 6, png)[0] != raw:
            raise ValueError("changed pixels")
    return [len(original), *map(len, encoded), *map(run.digest, encoded), "".join(choices)]


def report(rows, recovery=False):
    drivers = (*RECOVERY_PATHS, "undiscounted") if recovery else DRIVERS
    sets = SETS + ("mirrored",) if recovery else SETS
    groups = defaultdict(dict)
    for row in rows:
        group = row["set"]
        key = row["group"], row["image"]
        choices = row["choices"]
        if group not in sets or key in groups[group] or len(choices) != 8 or set(choices) - set("SW"):
            raise ValueError("invalid or duplicate decision")
        if min(int(row[d]) for d in ("original", *drivers)) <= 0:
            raise ValueError("invalid size")
        if recovery and any(row["shift4"+s] != row["shift"+s] for s in ("", "_sha256")):
            raise ValueError("Shift4 changed the bitstream")
        for flag, name in (("W", drivers[1]), ("S", "shift")):
            if choices != flag * 8:
                continue
            if any(row[name+s] != row[drivers[2]+s] for s in ("", "_sha256")):
                raise ValueError("inconsistent uniform choice")
            base = "whole4" if flag == "W" else "shift"
            if recovery and any(row[base+s] != row["undiscounted"+s] for s in ("", "_sha256")):
                raise ValueError("inconsistent replay")
        groups[group][key] = row
    if not groups or any(groups[k].keys() != groups["original"].keys() for k in sets):
        raise ValueError("missing comparison")
    print("set driver images within_1% total_growth worst_growth exceptions")
    for group in sets:
        items = groups[group].values()
        print(group, drivers[1]+" choices", sum(row["choices"].count("W") for row in items), "of", 8*len(items))
        for d in drivers:
            original = sum(int(row["original"]) for row in items)
            bad = [r["image"] for r in items if 100 * int(r[d]) > 101 * int(r["original"])]
            worst = max(int(r[d])/int(r["original"]) - 1 for r in items)
            print(group, d, len(items), len(items)-len(bad),
                  f"{sum(int(r[d]) for r in items)/original-1:+.3%}", f"{worst:+.3%}", *bad)


def by_choices(decisions, timings, recovery=False):
    """Compare each photo with itself, grouping by the number of simplified stripes."""
    mode, trial = ("recovery", "rebate") if recovery else ("shortening", "smooth")
    rows = list(timings)
    with redirect_stdout(StringIO()):
        summarize(rows)
    control = {r["image"]: r for r in decisions if r["set"] == "original" and r["group"] == "photos"}
    costs = defaultdict(list)
    for r in rows:
        if r["mode"] != mode:
            raise ValueError(f"expected {mode} timings")
        if r["driver"] not in ("inplace-pool4", "inplace-" + trial) or not int(r["position"]):
            continue
        d = "shift" if r["driver"] == "inplace-pool4" else trial
        name = r["image"]
        decision = control.get(name)
        if (not decision or r["input_sha256"] != decision["input_sha256"]
                or decision[d+"_sha256"] != r["output_sha256"] or int(decision[d]) != int(r["bytes"])):
            raise ValueError("different choices or timing inputs")
        costs[name, d].append(int(r["cpu_ns"]))
    print(("quarter" if recovery else "whole") + "_stripes photos lower_cpu median_cpu_change")
    for lo, hi in ((0, 0), (1, 4), (5, 8)):
        changes = [median(costs[name, trial])/median(costs[name, "shift"])-1
                   for name, row in control.items() if lo <= row["choices"].count("W") <= hi]
        if changes:
            print(f"{lo}-{hi}", len(changes), sum(x < 0 for x in changes), f"{median(changes):+.2%}")


def related(dims, raw, mirrored):
    pitch = dims[0]*dims[2]
    flipped = b"".join(raw[i:i+pitch] for i in range(len(raw)-pitch, -1, -pitch))
    yield from zip(SETS, (raw, flipped, repeated(dims, raw)), strict=True)
    if mirrored:
        yield "mirrored", mirror(dims, raw)


def check_emission(folder, inputs, reference, drivers=EMISSION_DRIVERS, *, split=False):
    """Compare persistent drivers against archived inputs and a matching stripe reference."""
    remaining = {}
    for row in reference:
        key = row["group"], row["image"], row["set"]
        if key in remaining:
            raise ValueError("duplicate reference")
        remaining[key] = row
    count = len(remaining)
    batch, png = folder / "frames", folder / "out.png"
    for group, name, dims, raw in inputs:
        frames = list(related(dims, raw, True))
        batch.write_bytes(b"".join(pixels for _, pixels in frames))
        expected = None
        for driver in drivers:
            exe, args = command(driver)
            results = invoke(exe, dims, 8, batch, len(frames), *args, inplace=True)
            encoded = [r[0] for r in results]
            if expected is None:
                expected = encoded
                for (label, pixels), image in zip(frames, expected, strict=True):
                    row = remaining.pop((group, name, label), None)
                    if not row or run.digest(pixels) != row["input_sha256"]:
                        raise ValueError((group, name, label, "changed input or Shift 8 PNG"))
                    if split:
                        source = folder / "single"
                        source.write_bytes(pixels)
                        if image != run.invoke("stripes-plain8", "encode", dims, 16, source, 2)[0]:
                            raise ValueError((group, name, label, "changed 16-stripe PNG"))
                    elif run.digest(image) != row["shift_sha256"]:
                        raise ValueError((group, name, label, "changed input or Shift 8 PNG"))
                    png.write_bytes(image)
                    if run.invoke("image-png", "decode", dims, 6, png)[0] != pixels:
                        raise ValueError("changed pixels")
            if encoded != expected:
                raise ValueError((group, name, driver, "changed PNG"))
    if not count or remaining:
        raise ValueError("missing comparisons")
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--recovery", action="store_true")
    mode.add_argument("--look", action="store_true", help="also check sampled zero-run retries")
    mode.add_argument("--blank", action="store_true", help="verify zero runs against Shift 8")
    mode.add_argument("--grain", action="store_true", help="check the independent 16-stripe reference")
    mode.add_argument("--steal", action="store_true", help="compare stripe takeover policies")
    mode.add_argument("--reuse", action="store_true", help="compare suffix price buffers")
    mode.add_argument("--adjacent", action="store_true", help="compare adjacent suffix calculations")
    mode.add_argument("--settle", action="store_true", help="compare reverse loops")
    mode.add_argument("--reach", action="store_true", help="compare long-match variants")
    mode.add_argument("--writes", action="store_true", help="compare grouped token writes")
    mode.add_argument("--tokens", action="store_true", help="compare deferred checks with Lead Fast")
    mode.add_argument("--carry", action="store_true", help="compare suffix prices with Lead Fast")
    mode.add_argument("--combined", action="store_true", help="replay Shift 8 with paired planner builds")
    mode.add_argument("--emission", action="store_true", help="replay archived Shift 8 inputs and digests")
    parser.add_argument("--report")
    parser.add_argument("--timings", nargs="+", help="group matched CPU observations by stripe decisions")
    for name in ("photos", "extra", "unseen"):
        parser.add_argument("--" + name, type=Path)
    args = parser.parse_args()
    replay = any((args.emission, args.combined, args.carry, args.tokens, args.writes, args.reach, args.settle, args.adjacent, args.reuse, args.steal, args.grain, args.blank, args.look))
    if replay and args.report:
        parser.error("replay requires the source images and uses the archived reference")
    if args.report:
        rows = list(read(args.report))
        report(rows, args.recovery)
        if args.timings:
            by_choices(rows, pool(read(path) for path in args.timings), args.recovery)
        return
    if args.timings:
        parser.error("--timings requires a decision report")
    if not all((args.photos, args.extra, args.unseen)):
        parser.error("supply all image directories")
    inputs = images(args.photos, args.extra, args.unseen)
    if replay:
        drivers = COMBINED_DRIVERS if args.combined else EMISSION_DRIVERS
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
        if args.look:
            drivers = LOOK_DRIVERS
        if args.blank:
            drivers = BLANK_DRIVERS
        if args.grain:
            drivers = tuple(GRAIN_CODES)
        if args.steal:
            drivers = STEAL_DRIVERS
        if args.reuse:
            drivers = REUSE_DRIVERS
        if args.adjacent:
            drivers = ADJACENT_DRIVERS
        reference = Path(__file__).resolve().parents[1] / "results/recovery-choices.csv.gz"
        with tempfile.TemporaryDirectory() as tmp:
            count = check_emission(Path(tmp), inputs, read(str(reference)), drivers, split=args.grain)
            print(count, "identical 16-stripe PNGs per build" if args.grain else "identical Shift 8 PNGs per build")
        return
    drivers = (*RECOVERY_PATHS, "undiscounted") if args.recovery else DRIVERS
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["group", "image", "set", "input_sha256", "original", *drivers,
                     *(d+"_sha256" for d in drivers), "choices"])
    with tempfile.TemporaryDirectory() as tmp:
        for group, name, dims, raw in inputs:
            for label, frame in related(dims, raw, args.recovery):
                writer.writerow([group, name, label, run.digest(frame), *check(Path(tmp), dims, frame, args.recovery)])


if __name__ == "__main__":
    main()
