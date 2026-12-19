"""Summarize a single complete benchmark CSV as Markdown."""
from collections import defaultdict
import csv
import gzip
from statistics import mean, median
import sys

from run import CODECS


def summarize(rows):
    samples = defaultdict(dict)
    groups = defaultdict(dict)
    hashes = {}
    rounds, levels = set(), set()
    for row in rows:
        group, name = row["group"], row["image"]
        op, codec, repeat = row["operation"], row["codec"], int(row["round"])
        if op not in ("encode", "decode") or codec not in CODECS:
            raise ValueError("unknown driver or operation")
        rounds.add(repeat)
        levels.add(row["level"])
        size = int(row["raw_bytes"])
        if groups[group].setdefault(name, size) != size:
            raise ValueError("inconsistent raw size")
        key = group, name, op
        if hashes.setdefault(key, row["input_sha256"]) != row["input_sha256"]:
            raise ValueError("mismatched inputs")
        bucket = samples[group, name, op, codec]
        if repeat in bucket:
            raise ValueError("duplicate sample")
        bucket[repeat] = row
    if len(levels) != 1 or rounds != set(range(1, len(rounds) + 1)):
        raise ValueError("expected one level and consecutive rounds")

    print(f"Level {levels.pop()} · {len(rounds)} rounds\n")
    print("| Group | Images | Codec | Encode ms | Decode ms | Encode MiB/s | Decode MiB/s | "
          "Encode RSS MiB | Decode RSS MiB | PNG bytes/image | PNG/raw |")
    print("|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for group, images in groups.items():
        count, total = len(images), sum(images.values())
        for codec in CODECS:
            times, speeds, peaks = [], [], []
            size = 0
            for op in ("encode", "decode"):
                elapsed, rss = [], []
                for name in images:
                    batch = samples[group, name, op, codec]
                    if batch.keys() != rounds:
                        raise ValueError(f"incomplete {group} {name} {op} {codec}")
                    elapsed.append(median(int(r["ns"]) for r in batch.values()))
                    rss.append(median(int(r["peak_kib"]) for r in batch.values()))
                    if op == "encode":
                        sizes = {int(r["png_bytes"]) for r in batch.values()}
                        if len(sizes) != 1:
                            raise ValueError("output size changed")
                        size += sizes.pop()
                times.append(mean(elapsed) / 1e6)
                speeds.append(total * 1e9 / sum(elapsed) / 2**20)
                peaks.append(mean(rss) / 1024)
            print(f"| {group} | {count} | {codec} | {times[0]:.2f} | {times[1]:.2f} | "
                  f"{speeds[0]:.1f} | {speeds[1]:.1f} | {peaks[0]:.2f} | {peaks[1]:.2f} | "
                  f"{size / count:,.0f} | {size / total:.3%} |")


if __name__ == "__main__":
    opener = gzip.open if sys.argv[1].endswith(".gz") else open
    with opener(sys.argv[1], "rt", newline="") as f:
        summarize(csv.DictReader(f))
