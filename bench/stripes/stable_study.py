"""Verify stripe IDATs against three constant-key controls, then reverse row order."""
import argparse
from collections import Counter
import csv
from pathlib import Path
import sys
import tempfile

from history_study import images
from key_study import parts
from series import run


def prefix(rows):
    sample = rows[1::64]
    total = sum(min(abs(b if b < 128 else b - 256), 16) for b in sample)
    if not sample or total < 5 * len(sample):
        return 5
    if total < 8 * len(sample) and 16 * sample.count(0) < len(sample):
        return 4
    return 3


def check(folder, dims, raw, workers=8, require_distinct=False):
    source, out = folder / "raw", folder / "png"
    source.write_bytes(raw)

    def encode(driver):
        return run.invoke("stripes-" + driver, "encode", dims, workers, source, 1)[0]

    original = run.invoke("original", "encode", dims, 6, source)[0]
    preceding, stable = encode("alternating"), encode("stable")
    controls = {k: list(parts(encode(f"fixed{k}"), dims)) for k in (3, 4, 5)}
    decisions = []
    for i, (chunk, rows) in enumerate(parts(stable, dims)):
        key = prefix(rows)
        if require_distinct and len({v[i][0] for v in controls.values()}) != len(controls):
            raise ValueError("ambiguous prefix control")
        if (chunk, rows) != controls[key][i]:
            raise ValueError((i, key, "unexpected stripe"))
        decisions.append(str(key))
    if len(decisions) != min(workers, dims[1]) or any(len(v) != len(decisions) for v in controls.values()):
        raise ValueError("wrong stripe count")
    for png in (preceding, stable):
        out.write_bytes(png)
        if run.invoke("image-png", "decode", dims, 6, out)[0] != raw:
            raise ValueError("changed pixels")
    return (len(original), len(preceding), len(stable), run.digest(stable), "".join(decisions))


def report(rows):
    counts, sizes, worst, keys = Counter(), Counter(), {}, Counter()
    seen = set()
    for row in rows:
        group = row["orientation"]
        item = group, row["group"], row["image"]
        if item in seen or group not in ("original", "flipped"):
            raise ValueError("duplicate or unknown frame")
        seen.add(item)
        if len(row["keys"]) != 8 or not set(row["keys"]) <= set("345"):
            raise ValueError("bad key sequence")
        keys.update((group, k) for k in row["keys"])
        ref = int(row["original"])
        sizes[group, "original"] += ref
        for driver in ("alternating", "stable"):
            size = int(row[driver])
            if min(size, ref) <= 0:
                raise ValueError("invalid size")
            tag = group, driver
            counts[tag] += int(100 * size <= 101 * ref)
            sizes[tag] += size
            worst[tag] = max(worst.get(tag, (-1, "")), (size / ref - 1, row["image"]))
    if not seen or any((g, cohort, name) not in seen for _, cohort, name in seen
                       for g in ("original", "flipped")):
        raise ValueError("missing pair")
    for g in ("original", "flipped"):
        print(g, "prefix 3/4/5", *(keys[g, k] for k in "345"))
        for driver in ("alternating", "stable"):
            tag = g, driver
            growth, name = worst[tag]
            print(driver, f"{counts[tag]}/{len(seen)//2}", f"{sizes[tag]/sizes[g, 'original']-1:+.3%}",
                  name, f"{growth:+.3%}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    for arg in ("photos", "extra", "unseen"):
        parser.add_argument("--" + arg, type=Path)
    args = parser.parse_args()
    if args.report:
        with args.report.open() as file:
            return report(csv.DictReader(file))
    if not args.photos:
        parser.error("supply the Kodak photo directory")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["group", "image", "orientation", "input_sha256", "original", "alternating",
                     "stable", "stable_sha256", "keys"])
    with tempfile.TemporaryDirectory() as tmp:
        for group, name, dims, raw in images(args.photos, args.extra, args.unseen):
            pitch = dims[0] * dims[2]
            flipped = b"".join(raw[i:i+pitch] for i in range(len(raw)-pitch, -1, -pitch))
            for label, frame in (("original", raw), ("flipped", flipped)):
                writer.writerow([group, name, label, run.digest(frame), *check(Path(tmp), dims, frame)])


if __name__ == "__main__":
    main()
