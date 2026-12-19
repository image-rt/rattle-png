"""Regenerate per-image median encode and peak memory results."""
from collections import defaultdict
import csv
import gzip
from statistics import mean, median
import sys

from adaptive import AUTO, VARIANTS


def summarize(rows):
    samples, groups = defaultdict(dict), defaultdict(set)
    inputs, outputs, rounds = {}, {}, set()
    automatic = None
    for row in rows:
        group, name = row["group"], row["image"]
        policy, n, i = row["policy"], int(row["threads"]), int(row["round"])
        actual = int(row.get("workers", n))
        if automatic is None:
            automatic = "workers" in row
        if automatic != ("workers" in row):
            raise ValueError("mixed sweep types")
        if not 1 <= actual <= min(int(row["height"]), n or 8):
            raise ValueError("invalid worker count")
        if n and actual != min(n, int(row["height"])):
            raise ValueError("wrong fixed count")
        groups[group].add(name)
        rounds.add(i)
        source = tuple(row[k] for k in ("width", "height", "channels", "input_sha256"))
        if inputs.setdefault((group, name), source) != source:
            raise ValueError("changed inputs")
        key = group, name, policy, n
        result = int(row["bytes"]), row["output_sha256"], actual
        if outputs.setdefault(key, result) != result:
            raise ValueError("changed output or worker count")
        if i in samples[key] or min(int(row[k]) for k in ("ns", "peak_kib", "bytes")) <= 0:
            raise ValueError("duplicate or invalid sample")
        samples[key][i] = row

    variants = [(policy, n) for policy, n, _, _ in (AUTO if automatic else VARIANTS)]
    if not rounds or rounds != set(range(1, len(rounds) + 1)):
        raise ValueError("expected consecutive rounds")
    if {key[2:] for key in samples} != set(variants):
        raise ValueError("incorrect policy matrix")

    for group, names in groups.items():
        def typical(policy, n, col="ns"):
            values = []
            for name in names:
                data = samples[group, name, policy, n]
                if data.keys() != rounds:
                    raise ValueError(f"incomplete sweep for {name} {policy} {n}")
                values.append(median(int(r[col]) for r in data.values()))
            return mean(values)

        original, base, fast = [typical(p, 1) for p in ("v0.1.0", "level-6", "level-1")]
        size = typical("level-6", 1, "bytes")
        unit = "input" if len(names) == 1 else "inputs"
        print(f"### {group} ({len(names)} {unit}, {len(rounds)} rounds)\n")
        print("| Policy | Workers | PNG ms | vs v0.1.0 | vs L6 | vs L1 | Peak MiB | PNG bytes | vs L6 size |")
        print("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
        for policy, n in variants:
            workers = sorted({outputs[group, name, policy, n][2] for name in names})
            label = str(n) if n else "auto " + "/".join(map(str, workers))
            ns, rss, count = [typical(policy, n, k) for k in ("ns", "peak_kib", "bytes")]
            print(f"| {policy} | {label} | {ns/1e6:.3f} | {original/ns:.2f}× | "
                  f"{base/ns:.2f}× | {fast/ns:.2f}× | {rss/1024:.2f} | {count:,.0f} | "
                  f"{count/size-1:+.2%} |")
        print()


if __name__ == "__main__":
    opener = gzip.open if sys.argv[1].endswith(".gz") else open
    with opener(sys.argv[1], "rt", newline="") as f:
        summarize(csv.DictReader(f))
