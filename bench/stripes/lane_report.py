"""Summarize the separate diagnostic runs for the row scheduling study."""
from collections import defaultdict
from statistics import mean, median
import sys

from measure_team import PHOTOS
from team_report import read


def trace(rows):
    samples = defaultdict(list)
    seen = set()
    rounds = set()
    for r in rows:
        key = r["policy"], r["image"], int(r["round"])
        times = tuple(int(r[f"lane{i}"]) for i in range(7))
        setup, ns = int(r["setup"]), int(r["ns"])
        if key in seen or min(times) <= 0 or setup < 0 or setup >= ns:
            raise ValueError("invalid timing")
        samples[key[:2]].append((ns, setup, *times))
        seen.add(key)
        rounds.add(key[2])
    policies = ("fixed", "eager", "selective")
    if not rounds or seen != {(p, image, i) for p in policies for image in PHOTOS
                              for i in range(1, len(rounds) + 1)}:
        raise ValueError("expected complete paired traces")
    print("policy,group,mean_setup_us,mean_worker_us,slowest_us,gap_us,total_us")
    for p in policies:
        by_photo = {}
        for image in sorted(PHOTOS):
            total, setup, *workers = map(median, zip(*samples[p, image]))
            avg, slow = mean(workers), max(workers)
            by_photo[image] = setup, avg, slow, slow - avg, total
        for group in ("all", "kodim20"):
            stats = map(mean, zip(*by_photo.values())) if group == "all" else by_photo[group]
            print(p, group, *(f"{ns/1000:.1f}" for ns in stats), sep=",")


def noise(rows):
    measurements = defaultdict(dict)
    sizes = {}
    for r in rows:
        key = int(r["round"]), int(r["frame"])
        d, size = r["driver"], int(r["bytes"])
        if key in measurements[d] or sizes.setdefault(key, size) != size:
            raise ValueError("duplicate or inconsistent frames")
        measurements[d][key] = int(r["ns"]), int(r["peak_kib"])
    if set(measurements) - {"stripes-guarded"} != {"stripes-lanes", "stripes-majority"}:
        raise ValueError("missing control")
    print("driver,median_ms,max_mib")
    for d, calls in measurements.items():
        if set(calls) != {(i, j) for i in range(1, max(sizes)[0]+1) for j in range(1, 5)}:
            raise ValueError("unpaired noise data")
        ns, peaks = zip(*calls.values())
        print(d, f"{median(ns)/1e6:.3f}", f"{max(peaks)/1024:.3f}", sep=",")


if __name__ == "__main__":
    trace(read(sys.argv[1]))
    noise(read(sys.argv[2]))
