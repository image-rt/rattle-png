# Fitting eight PNG workers under 8 MiB

**Alternating 16- and 15-bit hash tables across eight workers reached
1.018 ms per Kodak image, 11.18× over warmed v0.1.0 and 6.50× over
the current serial codec.** Peak process RSS was 8,132 KiB on the
extended input sequences, leaving only 60 KiB. All 24 Kodak outputs
stayed within 1% growth. Two of the other 28 images exceeded it.

For more memory headroom, seven workers with packed costs used
7,780 KiB at peak and matched the previous seven-worker output on
all 52 files. The library and CLI remain serial.

## Final comparison

[Run A](layout-alt-a.csv.gz), [B](layout-alt-b.csv.gz) and
[C](layout-alt-c.csv.gz) each rotated eight builds over 16 rounds.
The table pools all 48 rounds before taking each photo's median and
averaging across 24 Kodak photos. P95 covers all timed calls.
CPU sums scheduled worker time. The last column counts images with
both a median speedup of at least 10× and at most 1% size growth
relative to warmed v0.1.0.

| Build | Workers | Wall ms | P95 ms | CPU ms | vs v0.1.0 | Size ≤1% | Both |
|---|---:|---:|---:|---:|---:|---:|---:|
| v0.1.0 | 1 | 11.378 | 15.949 | 11.311 | 1.00× | 24 | 0 |
| Current serial | 1 | 6.622 | 9.874 | 6.566 | 1.72× | 24 | 0 |
| Handoff | 7 | 1.108 | 4.101 | 6.033 | 10.27× | 24 | 17 |
| Packed | 7 | 1.096 | 3.412 | 5.984 | 10.38× | 24 | 20 |
| Handoff | 8 | 0.990 | 3.676 | 6.040 | 11.50× | 24 | 23 |
| Packed | 8 | 1.029 | 4.450 | 6.093 | 11.05× | 24 | 23 |
| Smallindex | 8 | 0.990 | 3.831 | 6.039 | 11.49× | 22 | 21 |
| Alternating | 8 | 1.018 | 3.711 | 5.995 | 11.18× | 24 | 22 |

Alternating reduced wall time by 8.1% against seven-worker Handoff.
It measured 0.933, 0.929 and 2.283 ms in A–C, or **11.89×, 11.93×
and 6.04×**. Performance varied with load. The last sweep missed
10×. Eight-worker Handoff and Smallindex were faster in aggregate,
but Handoff exceeded the memory target and Smallindex missed the
size target on two Kodak photos.

## Memory and file size

[Extended sequence measurements](layout-all-sizes.csv.gz) include
Kodak, 12 extra and 16 reserved images, noise, alternating photos,
black and noise in both orders, and a portrait batch ending with
synthetic frames of varying alphabet size. Each shape and sequence
used a fresh process. Values are observed peak RSS in KiB. Growth
uses the sum of file sizes relative to v0.1.0 on all 52 images.

| Build | Workers | Kodak | Mixed | Portrait stress | Max | Growth | Files ≤1% |
|---|---:|---:|---:|---:|---:|---:|---:|
| Handoff | 7 | 7,612 | 8,116 | 8,152 | 8,152 | −0.074% | 51 |
| Packed | 7 | 7,248 | 7,748 | 7,780 | 7,780 | −0.074% | 51 |
| Smallindex | 7 | 6,792 | 7,296 | 7,340 | 7,340 | +0.081% | 47 |
| Handoff | 8 | 8,248 | 8,772 | 8,800 | 8,800 | −0.013% | 50 |
| Packed | 8 | 7,824 | 8,356 | 8,384 | 8,384 | −0.013% | 50 |
| Smallindex | 8 | 7,320 | 7,840 | 7,872 | 7,872 | +0.138% | 46 |
| Alternating | 8 | 7,576 | 8,104 | 8,132 | 8,132 | +0.068% | 50 |

Alternating's largest Kodak growth was +0.924%. The two exceptions
were `picsum-129` (+1.178%) and `1-black-moon` (+1.613%). The latter
also exceeded the limit with seven-worker Packed. Rust png decoded
each distinct input and output combination back to its original
pixels. Changing stripe count or hash width can change compressed
bytes. Packed matched Handoff at each corresponding worker count.
These memory peaks are specific to these inputs and this host.

## Where the savings came from

The first [layout sweeps A](layout-a.csv.gz), [B](layout-b.csv.gz)
and [C](layout-c.csv.gz) kept seven workers throughout. Reusing the
near-offset array saves 8 KiB per worker. Storing costs in the upper
half of each token word saves 36 KiB more. The difference in observed
RSS includes effects of stack layout and allocation. The table uses
[transition trials](layout-transitions.csv.gz) for maximum RSS,
[hardware counts](layout-hw.csv.gz) and a separate
[cache pass](layout-cache.csv.gz) for per-frame user-space events.

| Build | Wall ms | Max KiB | Instructions M | Cycles M | L1 data load misses M |
|---|---:|---:|---:|---:|---:|
| Handoff | 1.045 | 8,112 | 88.334 | 26.341 | 2.722 |
| Quads | 1.083 | 8,116 | 87.658 | 26.686 | 2.726 |
| Guards | 1.118 | 8,116 | 90.519 | 26.903 | 2.719 |
| Shared | 1.076 | 8,004 | 88.325 | 26.420 | 2.714 |
| Fused | 1.064 | 7,864 | 89.458 | 26.178 | 2.532 |
| Packed | 1.080 | 7,748 | 89.450 | 25.825 | 2.519 |

Packed reduced L1 data load misses by 7.5% and cycles by 2.0%.
Wall time increased 3.3% in this comparison. The benefit was space
for another worker. Counters are medians of 12 runs of 108 landscape
frames, including process startup, coordination and output to the
null device. Timing uses separate in-memory measurements.

In the next [index sweeps A](layout-index-a.csv.gz),
[B](layout-index-b.csv.gz) and [C](layout-index-c.csv.gz),
eight-worker Smallindex reached 0.995 ms and 11.47×. Using smaller
hash tables for every worker raised the worst Kodak growth to
1.027%. That prompted the final comparison with smaller tables on
just four lanes. Each smaller table saves 64 KiB.

## Scope and reproduction

See [build commands and proof boundaries](../stripes/README.md#planner-storage-and-hash-widths)
and the [handoff timing method](handoff.md#reproduction-and-scope).
All runs used a shared Linux Ryzen AI Max+ 395 on CPUs 0–15 with no
individual pinning. The parallel drivers require the pinned AVX-512
target including VBMI and consume writable input. Each timed call
assembles one contiguous PNG. Rattle checked the isolated DEFLATE
builds. The packed build rejected all seven negative tests. Tests
cover byte identity, decoded pixels and the worker protocol.

```sh
for prefix in layout layout-index layout-alt; do
    python3 bench/stripes/team_report.py bench/results/"$prefix"-{a,b,c}.csv.gz
done
python3 bench/stripes/cost_study.py --layout --windows bench/results/layout-{a,b,c}.csv.gz
python3 bench/stripes/cost_study.py --layout --report bench/results/layout-hw.csv.gz
python3 bench/stripes/cost_study.py --layout --cache --report bench/results/layout-cache.csv.gz
python3 bench/stripes/workspace_study.py --layout --timed --report bench/results/layout-transitions.csv.gz
python3 bench/stripes/index_study.py --report bench/results/layout-all-sizes.csv.gz
```
