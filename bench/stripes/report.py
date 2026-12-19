"""Regenerate the stripe and component timing tables."""
from collections import defaultdict
import csv
import gzip
from statistics import mean, median
import sys

from measure import ENCODERS, FRAMING


def summarize(rows):
    inputs, samples, groups, rounds = {}, defaultdict(dict), defaultdict(set), set()
    encoders = ENCODERS
    for row in rows:
        if row["driver"] == "single-idat":
            encoders = FRAMING
        g, image, op = row["group"], row["image"], row["operation"]
        i = int(row["round"])
        rounds.add(i)
        groups[g].add(image)
        key = g, image, op, row["driver"], int(row["threads"])
        if inputs.setdefault(key[:3], row["input_sha256"]) != row["input_sha256"]:
            raise ValueError("different input")
        if i in samples[key]:
            raise ValueError("duplicate sample")
        samples[key][i] = row
    if not rounds or rounds != set(range(1, len(rounds) + 1)):
        raise ValueError("expected consecutive rounds")

    def typical(group, op, driver, n, column):
        per_image = []
        for name in groups[group]:
            batch = samples[group, name, op, driver, n]
            if batch.keys() != rounds:
                raise ValueError(f"missing samples for {name} {driver} {op} {n}")
            values = [int(r[column]) for r in batch.values()]
            if column == "bytes" and len(set(values)) > 1:
                raise ValueError("output size changed")
            per_image.append(median(values))
        return mean(per_image)

    print("| Group | Scalar filter ms | SIMD filter ms | Filter speedup | zlib ms |")
    print("|---|---:|---:|---:|---:|")
    for group in groups:
        scalar, vector = [typical(group, "filter", v, 1, "ns") / 1e6
                          for v in ("paeth", "rattle-png")]
        compress = typical(group, "compress", "rattle-png", 1, "ns") / 1e6
        print(f"| {group} | {scalar:.3f} | {vector:.3f} | {scalar/vector:.2f}× | {compress:.3f} |")
    print()
    print("| Group | Build | Threads | Encode ms | vs scalar | vs v0.1.0 | RSS MiB | PNG bytes |")
    print("|---|---|---:|---:|---:|---:|---:|---:|")
    for group in groups:
        original, scalar = [typical(group, "encode", v, 1, "ns") for v in ("original", "paeth")]
        for driver, n in encoders:
            ns, rss, size = [typical(group, "encode", driver, n, k)
                             for k in ("ns", "peak_kib", "bytes")]
            print(f"| {group} | {driver} | {n} | {ns/1e6:.3f} | {scalar/ns:.2f}× | "
                  f"{original/ns:.2f}× | {rss/1024:.2f} | {size:,.0f} |")


if __name__ == "__main__":
    opener = gzip.open if sys.argv[1].endswith(".gz") else open
    with opener(sys.argv[1], "rt", newline="") as f:
        summarize(csv.DictReader(f))
