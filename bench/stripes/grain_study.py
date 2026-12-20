"""Trace the second eight stripes separately from normal encoder timings."""
import argparse
from collections import Counter, defaultdict
import csv
import os
from pathlib import Path
import sys
import tempfile

from measure_team import (GRAIN, GRAIN_SMT, PHOTOS, assignment, check_siblings,
                          order)
from series import invoke, run
from team_report import read

ROUNDS = 8


def transfers(text):
    if len(text) != 16 or set(text) - set("01234567") or text[:8] != "01234567":
        raise ValueError("invalid primary owner or stripe count")
    owners = tuple(map(int, text[8:]))
    if any((i-x) % 2 for i, x in enumerate(owners)):
        raise ValueError("wrong workspace parity")
    return sum(x != i for i, x in enumerate(owners)), 1 + max(Counter(owners).values())


def measure(folder, photos):
    groups = defaultdict(list)
    batch, raw = folder / "frames", folder / "raw"
    for group, name, dims, pixels in run.cases(False, photos):
        if group == "photos":
            # The fixed one-shot encoder uses an independent workspace per stripe.
            raw.write_bytes(pixels)
            expected = run.invoke("stripes-plain8", "encode", dims, 16, raw, 2)[0]
            groups[dims].append((name, pixels, expected))
    if {name for images in groups.values() for name, _, _ in images} != PHOTOS:
        raise ValueError("expected Kodak images")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["mode", "round", "image", "input_sha256", "output_sha256", "owners"])
    for trial in range(ROUNDS):
        for dims, images in groups.items():
            frames = [images[-1], *images]
            batch.write_bytes(b"".join(pixels for _, pixels, _ in frames))
            for study in order([GRAIN, GRAIN_SMT], trial):
                mode, = study
                calls = invoke("stripes-grain", dims, 8, batch, len(frames), 112, inplace=True,
                               cores=assignment(study, "stripes-take16", trial))
                for i, ((name, pixels, expected), call) in enumerate(zip(frames, calls, strict=True)):
                    if call[0] != expected:
                        raise ValueError((name, "changed PNG"))
                    text = "".join(map(str, call[8::3]))
                    transfers(text)
                    if i:
                        writer.writerow([mode, trial+1, name, run.digest(pixels), run.digest(call[0]), text])


def report(rows, sizes):
    expected = {r["image"]: (r["input_sha256"], r["output_sha256"]) for r in sizes
                if r["group"] == "photos" and r["driver"] == "stripes-paired16"}
    if expected.keys() != PHOTOS:
        raise ValueError("incomplete size reference")
    pending = {(mode, i, name) for mode in ("grain", "grain-smt")
               for i in range(1, ROUNDS+1) for name in PHOTOS}
    groups = defaultdict(list)
    for r in rows:
        key = mode, _, name = r["mode"], int(r["round"]), r["image"]
        if key not in pending:
            raise ValueError("duplicate or unexpected observation")
        pending.remove(key)
        if (r["input_sha256"], r["output_sha256"]) != expected[name]:
            raise ValueError("changed image or PNG")
        groups[mode].append(transfers(r["owners"]))
    if pending:
        raise ValueError("incomplete owner trace")
    print("mode frames affected transferred second_stripes max_per_worker")
    for mode, observations in groups.items():
        taken, maxima = zip(*observations, strict=True)
        print(mode, len(taken), sum(n > 0 for n in taken), sum(taken), len(taken)*8, max(maxima))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--photos", type=Path)
    mode.add_argument("--report")
    parser.add_argument("--sizes")
    args = parser.parse_args()
    if args.report:
        if not args.sizes:
            parser.error("--report requires --sizes")
        report(read(args.report), read(args.sizes))
    else:
        check_siblings(os.sched_getaffinity(0))
        with tempfile.TemporaryDirectory() as tmp:
            measure(Path(tmp), args.photos)
