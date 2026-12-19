"""Check and summarize the single-threaded DEFLATE measurements."""
from collections import defaultdict
import csv
import gzip
from statistics import mean, median
import sys

from measure import DRIVERS, FOLLOWUP


def summarize(rows):
    samples = defaultdict(dict)
    groups, sources, results, rounds = defaultdict(set), {}, {}, set()
    drivers = DRIVERS
    for row in rows:
        group, name = row["group"], row["image"]
        op, policy, i = row["operation"], row["policy"], int(row["round"])
        if policy == "carry":
            drivers = FOLLOWUP
        if op not in ("encode", "compress") or policy not in DRIVERS and policy not in FOLLOWUP:
            raise ValueError("unknown measurement")
        key = group, name, op, policy
        groups[group].add(name)
        rounds.add(i)
        source = tuple(row[k] for k in ("width", "height", "channels", "input_sha256"))
        if sources.setdefault(key[:3], source) != source:
            raise ValueError("different inputs")
        result = row["output_sha256"], int(row["bytes"])
        if results.setdefault(key, result) != result:
            raise ValueError("different outputs")
        if i in samples[key] or min(int(row[k]) for k in ("ns", "peak_kib", "bytes")) <= 0:
            raise ValueError("duplicate or invalid sample")
        samples[key][i] = row
    if {key[3] for key in samples} != set(drivers):
        raise ValueError("incomplete or mixed policy sets")
    if not rounds or rounds != set(range(1, len(rounds) + 1)):
        raise ValueError("expected consecutive rounds")

    def typical(group, policy, column="ns", op="encode"):
        values = []
        for name in groups[group]:
            batch = samples[group, name, op, policy]
            if batch.keys() != rounds:
                raise ValueError(f"incomplete run for {group} {name} {op} {policy}")
            values.append(median(int(r[column]) for r in batch.values()))
        return mean(values)

    for group in groups:
        count = len(groups[group])
        unit = "image" if count == 1 else "images"
        print(f"### {group} ({count} {unit}, {len(rounds)} rounds)\n")
        print("| Policy | zlib ms | PNG ms | PNG vs L6 | PNG vs L1 | Peak MiB | PNG bytes | Size vs L6 |")
        print("|---|---:|---:|---:|---:|---:|---:|---:|")
        base, fast = typical(group, "level-6"), typical(group, "level-1")
        size = typical(group, "level-6", "bytes")
        for policy in drivers:
            compress = typical(group, policy, op="compress")
            ns = typical(group, policy)
            rss = typical(group, policy, "peak_kib")
            length = typical(group, policy, "bytes")
            print(f"| {policy} | {compress/1e6:.3f} | {ns/1e6:.3f} | {base/ns:.2f}× | "
                  f"{fast/ns:.2f}× | {rss/1024:.2f} | {length:,.0f} | {length/size-1:+.2%} |")
        print()


if __name__ == "__main__":
    opener = gzip.open if sys.argv[1].endswith(".gz") else open
    with opener(sys.argv[1], "rt", newline="") as f:
        summarize(csv.DictReader(f))
