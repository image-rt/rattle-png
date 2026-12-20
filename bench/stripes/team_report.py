"""Check the paired Kodak sweeps and report latency, file size and process peaks."""
from collections import defaultdict
import csv
import gzip
from statistics import mean, median
import sys

from measure_team import (
    AFFINITY, BALANCED, BUDGET, GUARDED, HISTORY, INPLACE, KEYS, LANES, MAJORITY, MEMORY,
    GRAIN_CODES, SIBLING_MASKS, SHIFT_IDENTICAL, DISPATCH_CODES, POOL_WIDTHS, LOOP_BINARIES, PROBE_BINARIES, CPU_STUDIES, PHOTOS,
    PLACED, STANDARD, WORKER_BINARIES, binary,
)


def p95(values):
    ordered = sorted(values)
    return ordered[(95 * len(ordered) - 1) // 100]


def summarize(rows):
    variants = waits = None
    inputs, outputs, order = {}, {}, {}
    rounds, groups = set(), defaultdict(set)
    batches = defaultdict(dict)
    for r in rows:
        mode, driver, n = r["mode"], r["driver"], int(r["threads"])
        if variants is None:
            waits = "max_wait_ns" in r
            if mode in AFFINITY:
                variants = AFFINITY
            else:
                studies = {"memory": MEMORY, "balanced": BALANCED, "keys": KEYS,
                           "budget": BUDGET, "inplace": INPLACE, "history": HISTORY,
                           "majority": MAJORITY, "lanes": LANES, "guarded": GUARDED,
                           **CPU_STUDIES}
                variants = studies.get(mode, STANDARD)
        name, i, pos = r["image"], int(r["round"]), int(r["position"])
        dims = tuple(int(r[k]) for k in ("width", "height", "channels"))
        if (driver, n) not in variants.get(mode, ()) or name not in PHOTOS:
            raise ValueError("unexpected variant or image")
        if min(int(r[k]) for k in ("ns", "bytes", "peak_kib", "base_kib")) <= 0:
            raise ValueError("invalid measurement")
        if mode in CPU_STUDIES and int(r.get("cpu_ns", 0)) <= 0:
            raise ValueError("missing CPU time")
        if ("max_wait_ns" in r) != waits or (waits and (mode not in CPU_STUDIES or int(r["max_wait_ns"]) < 0)):
            raise ValueError("invalid or missing run queue delay")
        source = dims, r["input_sha256"]
        if inputs.setdefault(name, source) != source:
            raise ValueError("changed input")
        identity = binary(driver).replace("stripes-guarded-", "stripes-")
        if ((driver, n) in PLACED or driver == "inplace-handoff-free" or identity in LOOP_BINARIES
                or identity == "stripes-fixed" or identity.startswith(WORKER_BINARIES)):
            identity = "stripes-majority4"
        if identity == "stripes-whole4":
            identity = "stripes-whole"
        if identity in GRAIN_CODES:
            identity = "stripes-paired16"
        if identity in SIBLING_MASKS:
            identity = "stripes-plain8"
        if identity in DISPATCH_CODES or identity in POOL_WIDTHS or identity in SHIFT_IDENTICAL:
            identity = "stripes-shift8"
        if identity in PROBE_BINARIES:
            identity = "stripes-stable"
        key = name, identity if identity.startswith("stripes-") else "serial", n
        output = int(r["bytes"]), r["output_sha256"]
        if outputs.setdefault(key, output) != output:
            raise ValueError("changed output")
        if order.setdefault((i, dims, pos), name) != name:
            raise ValueError("different image order")
        batch = batches[mode, driver, n, i, dims]
        if pos in batch:
            raise ValueError("duplicate sample")
        batch[pos] = r
        groups[dims].add(name)
        rounds.add(i)

    if set(inputs) != PHOTOS or rounds != set(range(1, len(rounds) + 1)):
        raise ValueError("expected complete photos and consecutive rounds")
    shift_modes = ("shifts", "dispatch", "pools", "shortening", "recovery", "emission", "combined",
                   "carry", "tokens", "writes", "reach", "settle", "adjacent", "reuse", "siblings", "steal", "steal-smt", "grain", "grain-smt")
    for mode, drivers in variants.items():
        precision = 5 if mode in ("probes", *shift_modes) else 2
        goal = 12 if mode in ("tuning", "probes", *shift_modes) else 10
        print(f"### {mode} ({len(rounds)} rounds)\n")
        print("| Build | Workers | Mean ms | P95 ms | vs original | vs current | Peak MiB | "
              f"Bytes | Growth | ≤1% | Both (≥{goal}×) | Max MiB | Worst growth |")
        print("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
        cpu_rows, shift_rows, wait_rows, tail_rows = [], [], [], []
        for driver, n in drivers:
            cpu, rss, delays = defaultdict(list), [], []
            times, peaks, sizes = defaultdict(list), [], {}
            for dims, names in groups.items():
                for i in rounds:
                    batch = batches[mode, driver, n, i, dims]
                    if set(batch) != set(range(int(mode == "cold"), len(names) + 1)):
                        raise ValueError("incomplete batch")
                    if mode != "cold":
                        if batch[0]["image"] != batch[len(names)]["image"]:
                            raise ValueError("wrong priming image")
                        peaks.append(max(int(r["peak_kib"]) for r in batch.values()))
                    if {batch[j]["image"] for j in range(1, len(names)+1)} != names:
                        raise ValueError("incomplete image list")
                    for j in range(1, len(names)+1):
                        r = batch[j]
                        if mode == "cold":
                            peaks.append(int(r["peak_kib"]))
                        if mode in CPU_STUDIES:
                            cpu[r["image"]].append(int(r["cpu_ns"]))
                            rss.append(int(r["base_kib"]))
                            if waits:
                                delays.append(int(r["max_wait_ns"]))
                        times[r["image"]].append(int(r["ns"]))
                        sizes[r["image"]] = int(r["bytes"])
            if cpu:
                label = f"{driver} ({n})" if sum(d == driver for d, _ in drivers) > 1 else driver
                cpu_rows.append((label, mean(map(median, cpu.values())), median(rss)))
            typical = {name: median(vals) for name, vals in times.items()}
            ns = mean(typical.values())
            tail = p95(x for vals in times.values() for x in vals)
            if mode in ("siblings", "steal", "steal-smt", "grain", "grain-smt"):
                ordered = sorted(x for group in times.values() for x in group)
                tail_rows.append((driver, mean(ordered), ordered[(99*len(ordered)-1)//100],
                                  sum(x > 2_000_000 for x in ordered),
                                  sum(x > 4_000_000 for x in ordered), len(ordered)))
            if waits:
                wait_rows.append((driver, n, median(delays), p95(delays)))
            if (driver, n) == drivers[0]:
                original, baseline = typical, sizes
            if (driver, n) == drivers[1]:
                current = ns
            within = [k for k in sizes if 100 * sizes[k] <= 101 * baseline[k]]
            both = sum(goal * typical[k] <= original[k] for k in within)
            rel = sum(sizes.values()) / sum(baseline.values()) - 1
            worst = max(sizes[k] / baseline[k] - 1 for k in sizes)
            if mode in shift_modes and n == 8:
                ratios = {k: original[k]/value for k, value in typical.items()}
                worst_photo = min(ratios, key=ratios.get)
                shift_rows.append((driver, typical["kodim20"], ratios["kodim20"], worst_photo,
                                   ratios[worst_photo], sum(13 * typical[k] <= original[k] for k in within)))
            speed = mean(original.values()) / ns
            ratio = "—" if (driver, n) == drivers[0] else f"{current/ns:.2f}×"
            print(f"| {driver} | {n} | {ns/1e6:.3f} | {tail/1e6:.3f} | {speed:.{precision}f}× | "
                  f"{ratio} | {median(peaks)/1024:.2f} | {mean(sizes.values()):,.0f} | "
                  f"{rel:+.2%} | {len(within)} | {both} | {max(peaks)/1024:.3f} | {worst:+.3%} |")
        print()
        if shift_rows:
            print("| Build | kodim20 µs | kodim20 speedup | Lowest speedup | Ratio | Both (≥13×) |")
            print("|---|---:|---:|---|---:|---:|")
            for driver, ns20, speed20, photo, low, passed in shift_rows:
                print(f"| {driver} | {ns20/1000:.1f} | {speed20:.5f}× | {photo} | {low:.5f}× | {passed} |")
            print()
        if tail_rows:
            print("| Build | All-call mean ms | vs original | P99 ms | >2 ms | >4 ms | Calls |")
            print("|---|---:|---:|---:|---:|---:|---:|")
            baseline_mean = tail_rows[0][1]
            for name, avg, p99, two, four, calls in tail_rows:
                print(f"| {name} | {avg/1e6:.3f} | {baseline_mean/avg:.2f}× | "
                      f"{p99/1e6:.3f} | {two} | {four} | {calls} |")
            print()
        if wait_rows:
            print("| Build | Workers | Median max wait ms | P95 max wait ms |")
            print("|---|---:|---:|---:|")
            for name, n, typical_wait, tail_wait in wait_rows:
                print(f"| {name} | {n} | {typical_wait/1e6:.3f} | {tail_wait/1e6:.3f} |")
            print()
        if cpu_rows:
            print("| Build | CPU ms/frame | Median RSS before warm call (KiB) |")
            print("|---|---:|---:|")
            for name, cost, base in cpu_rows:
                print(f"| {name} | {cost/1e6:.3f} | {base:g} |")
            print()


def pool(sweeps):
    """Keep individual observations and give each run a distinct round range."""
    offset = 0
    for sweep in sweeps:
        rounds = set()
        for row in sweep:
            i = int(row["round"])
            rounds.add(i)
            yield dict(row, round=i + offset)
        if not rounds or rounds != set(range(1, len(rounds) + 1)):
            raise ValueError("expected consecutive rounds within each sweep")
        offset += len(rounds)


def read(path):
    opener = gzip.open if path.endswith(".gz") else open
    with opener(path, "rt", newline="") as f:
        yield from csv.DictReader(f)


if __name__ == "__main__":
    summarize(pool(read(path) for path in sys.argv[1:]))
