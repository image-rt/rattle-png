# What changes when workers keep their DEFLATE buffers?

For repeated photos, **keep the planner storage**. That single change
saved nearly as much resident memory as keeping all four buffer groups.
For mixed photos and noise, **reserve the retry capacity**. On those
sequences full workspace reuse alone peaked at 9,428 KiB. Reserving
the destination brought that down to 8,516 KiB, still **324 KiB over
the 8 MiB target**.

All variants used the [fixed guarded schedule](lanes.md) and produced
the same PNG bytes on the 52-image corpus. The public library and CLI
remain single-threaded. This experiment needs writable input stripes,
persistent workers and AVX-512.

## Kodak comparison with output reservation

The second study paired both allocation strategies under the same load.
Each run used 28 rounds. The table pools the individual observations
from [run A](reserved-a.csv.gz) and [run B](reserved-b.csv.gz).
The last column counts photos with at least 10× speedup and at most
1% file growth relative to warmed v0.1.0.

| Driver | Wall ms | CPU ms | P95 wall ms | vs v0.1.0 | Max MiB | Both |
|---|---:|---:|---:|---:|---:|---:|
| v0.1.0 | 11.328 | 11.255 | 15.179 | 1.00× | 5.996 | 0/24 |
| Current library | 6.509 | 6.466 | 9.529 | 1.74× | 6.000 | 0/24 |
| Previous guarded driver | 1.053 | 5.640 | 1.867 | 10.76× | 7.816 | 22/24 |
| Workspace off | 1.055 | 5.629 | 1.840 | 10.73× | 7.828 | 23/24 |
| Full workspace | 1.046 | 5.595 | 1.648 | 10.83× | 7.719 | 24/24 |
| Reserve only | 1.044 | 5.617 | 1.898 | 10.85× | 7.832 | 23/24 |
| Reserve and full workspace | 1.059 | 5.675 | 1.847 | 10.70× | 7.715 | 23/24 |

Full reuse without reservation cleared both thresholds on all 24
photos when pooled. The smallest speedup was **10.15×** on `kodim20`.
The individual runs reached 10.75× and 10.99× with 24 and 23 photos
meeting both goals. The previous driver reached 10.59× and 11.11×.
The lead changed hands, so these results give little evidence of a
repeatable speed improvement. An earlier, busier series with full reuse
[averaged 9.74×](#which-storage-matters).

## Why reserve more space?

A seeded stripe normally starts with room for seven eighths of its
filtered bytes plus the temporary history block. Noise or a retry calls
for more. The [reservation patch](../stripes/workspace/reserve.patch)
asks for the larger allocation every time, initializes only the selected
range and extends it in place on retry. This keeps allocation sizes
consistent as the input changes. Reserved bytes and resident pages
measure different things.

Each cell below is the highest sampled process RSS in KiB across
[six trials](transitions.csv.gz). Each column uses fresh processes.
The mixed sequence starts with 18 landscape Kodak photos and ends
with black, noise, a repeated photo, different noise, black and the
same photo again. The noise sequence uses five random frames.

| Driver | Kodak | Extra photos | Wallpapers | Noise | Mixed |
|---|---:|---:|---:|---:|---:|
| Previous guarded driver | 8,004 | 8,024 | 7,988 | 8,480 | 9,412 |
| Workspace off | 8,012 | 8,040 | 8,004 | 8,496 | 9,424 |
| Planner only | 7,896 | 7,868 | 7,852 | 8,344 | 9,424 |
| Full workspace | 7,896 | 7,868 | 7,848 | 8,344 | 9,428 |
| Reserve only | 8,008 | 8,036 | 7,996 | 8,496 | 8,516 |
| Reserve and full workspace | 7,904 | 7,884 | 7,872 | 8,344 | 8,516 |

The [reference hashes](lanes-sizes.csv) match all six variants across
the 24 Kodak images, 12 additional photos and 16 wallpapers. Kodak
averaged 658,367 bytes per file, 0.18% smaller than v0.1.0, with
at most 0.770% growth. As before, 51/52 files met the size limit.
`1-black-moon` grew by 1.384%. These are reused images.

## Which storage matters?

The first study paired the previous guarded driver with the same
workspace binary using six different masks. Seven workers processed
one image at a time. The pooled results use four 18-round runs
([A](workspace-a.csv.gz), [B](workspace-b.csv.gz),
[C](workspace-c.csv.gz), [D](workspace-d.csv.gz)).

| Storage kept | Wall ms | CPU ms | P95 wall ms | Warm RSS KiB | Max MiB |
|---|---:|---:|---:|---:|---:|
| Warm v0.1.0, serial | 12.079 | 11.838 | 16.886 | 6,128 | 6.000 |
| Current library, serial | 7.065 | 6.933 | 10.282 | 6,132 | 6.000 |
| Previous guarded driver | 1.288 | 6.371 | 4.845 | 7,984 | 7.820 |
| None (0) | 1.287 | 6.507 | 5.087 | 7,992 | 7.828 |
| Match links (1) | 1.269 | 6.606 | 4.919 | 7,992 | 7.828 |
| Planner (2) | 1.253 | 6.500 | 5.058 | 7,836 | 7.715 |
| Tokens (4) | 1.267 | 6.482 | 5.389 | 7,992 | 7.828 |
| Huffman tables (8) | 1.284 | 6.433 | 5.556 | 7,992 | 7.832 |
| All four (15) | 1.240 | 6.224 | 5.260 | 7,832 | 7.719 |

The planner alone accounts for 156 of the 160 KiB drop in median
warm RSS relative to mask 0. The pooled CPU reduction with all four
was 4.3% against mask 0 and 2.3% against the previous guarded driver.
The direction varied by run. Full reuse increased pooled P95 relative
to both controls. Its speedups over v0.1.0 were 6.03×, 10.28×, 10.78×
and 7.94×, pooling to **9.74×**. The one-minute system load average
fell from 56.93 to 29.02 over this series on a shared host.

The [worker](../stripes/workspace/driver.patch) can retain about 440 KiB
of array storage at level 6 for a full-sized Kodak stripe. The match
links use 163,848 bytes, the planner 186,704, the token queue 81,920
and the Huffman lookup arrays 17,920. These are source-level sizes.
They exclude object metadata, alignment, other scratch and the output.
The allocator can keep freed pages resident too, so reusing that much
storage does not translate directly into an RSS saving.

The [search](../stripes/workspace/deflate.patch) clears hash heads and
links, restarts the search position and resets prices and window padding.
The [writer](../stripes/workspace/writer.rt) starts each stream with
fresh counts and code lengths. No match may refer to an earlier frame.
The 4 KiB history still comes from the preceding stripe of this image.

## Measurement and reproduction

On a shared AMD Ryzen AI Max+ 395 running Linux, each timing sweep
rotated driver order on CPUs 0–15. Each process encoded one orientation
group with a priming photo and a duplicate trailer. We excluded both
from latency and CPU summaries. Each score averages 24 per-photo
medians. P95 uses the nearest rank across all timed calls. The two
studies use different driver sets and are reported separately.

The wall clock covers dispatch, in-place filtering, compression, any
retries, checksums, synchronization and assembly. Input loading, PNG
output I/O and validation are outside the timer. We also sum scheduled
CPU time from the first field of each Linux task's `schedstat`, sampled
at the gates around the encode. This includes small protocol costs.
The [measurement code](../stripes/series.py) requires the expected
worker set and monotonic counters. The duplicate trailer keeps all
workers alive through the last measured frame. Its PNG must match
the priming image byte for byte.

Warm RSS is the median pre-encode `VmRSS` across timed calls. Peaks
use the maximum sampled process `VmHWM` through the last measured
frame, including priming. Neither metric counts allocation calls or
bounds memory on other systems. Image order and batch length differ
between the timing and transition experiments.

[Build instructions and proof scope](../stripes/README.md#reusing-deflate-storage)
cover the new drivers. Recompute the tables with

```sh
python3 bench/stripes/team_report.py bench/results/workspace-{a,b,c,d}.csv.gz
python3 bench/stripes/team_report.py bench/results/reserved-{a,b}.csv.gz
python3 bench/stripes/workspace_study.py --report bench/results/transitions.csv.gz
```
