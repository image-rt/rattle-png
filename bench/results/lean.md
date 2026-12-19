# Keeping mixed PNG workloads below 8 MiB

**The highest observed peak fell from 8,516 to 8,108 KiB** on the
mixed photo and noise sequence. All 16 trials of each mixed sequence
stayed below 8 MiB with seven persistent workers and one contiguous
PNG output. The smallest headroom was 84 KiB. This is an observation
for these inputs and this allocator. Larger workloads can exceed it.

The lean driver produced the same bytes as the [reserved driver](workspace.md)
on the 52-image corpus and throughout the transition tests. On Kodak,
the pooled wall time improved by 4.2% over that driver, though the
faster implementation changed between runs. Only one of four runs
reached 10× over warmed v0.1.0.

## Peak process RSS in KiB

Each cell is the maximum sampled Linux `VmHWM` across eight trials
in [fixed order](lean-transitions.csv.gz) and eight more with
[rotating driver order](lean-timed.csv.gz). Each driver starts a fresh
process per sequence and trial. Every frame counts toward the peak.

| Build | Kodak | Extra | Wallpapers | Noise | Mixed | Cycle | Reverse |
|---|---:|---:|---:|---:|---:|---:|---:|
| Full workspace | 7,896 | 7,864 | 7,856 | 8,348 | 9,428 | 9,428 | 9,408 |
| Reserved | 7,900 | 7,888 | 7,876 | 8,344 | 8,516 | 8,512 | 8,516 |
| Direct | 7,812 | 7,836 | 7,804 | 8,272 | 8,292 | 8,292 | 8,292 |
| Lean | 7,612 | 7,632 | 7,596 | 8,092 | 8,108 | 8,108 | 8,108 |

The synthetic sequences all use 768 × 512 RGB8 frames. Noise has
five pseudorandom frames. Mixed starts with the 18 landscape Kodak
photos followed by black, noise, the first photo, different noise,
black and the first photo again. Cycle alternates a photo, black and
one of the five noise frames for each landscape photo and repeats
the sequence twice. Reverse plays those 108 frames backwards.

All four builds use mask 15, fixed cuts, in-place Paeth filtering,
a 4 KiB dictionary from the preceding stripe and level 6 compression.
Reserved adds retry capacity to the full workspace. The two new builds
then reduce the working set in stages.

1. [Direct](../stripes/workspace/direct.patch) computes each scalar match
   distance and tag when needed. It removes two arrays of 4,096 32-bit
   entries per worker. The 224 KiB nominal reduction across seven workers
   matched the observed reduction on Mixed. The wide planner is unchanged.
2. [Lean](../stripes/workspace/lean.patch) also skips the idle secondary
   link table at level 6 and reduces the bit writer's buffer from 16 KiB
   to 2 KiB. For full-sized stripes this removes another 8,200 and 14,336
   bytes per worker respectively. Allocation sizes and resident pages
   need not change by the same amount.

## Timing the transitions

The rotating run uses each driver in each position twice. We exclude
position zero from latency, take the median of the eight trials at
each remaining position and average those medians. Values are ms
per image. Different sequences include different proportions of
easily compressed and random input.

| Build | Noise | Mixed | Cycle | Reverse |
|---|---:|---:|---:|---:|
| Reserved | 0.514 | 1.419 | 0.919 | 0.704 |
| Direct | 0.582 | 1.392 | 0.785 | 0.655 |
| Lean | 0.521 | 1.338 | 0.906 | 0.654 |

The lean build was faster on all three mixed sequences and slightly
slower on pure noise. Order and scheduling matter even with repeated
pixels. The difference between Cycle and Reverse illustrates why the
timing comparison uses the same order for each pair of drivers.

## Kodak timing across 96 rounds

| Build | Wall ms | CPU ms | P95 ms | vs v0.1.0 | Max MiB |
|---|---:|---:|---:|---:|---:|
| Warm v0.1.0 | 11.625 | 11.480 | 16.002 | 1.00× | 6.000 |
| Current serial library | 6.642 | 6.564 | 9.933 | 1.75× | 6.000 |
| Full workspace | 1.317 | 5.917 | 4.790 | 8.83× | 7.715 |
| Reserved | 1.372 | 5.982 | 5.137 | 8.48× | 7.715 |
| Direct | 1.308 | 5.811 | 5.067 | 8.89× | 7.637 |
| Lean | 1.314 | 5.827 | 4.517 | 8.85× | 7.434 |

Each sweep rotated the order of six drivers on CPUs 0–15 of a shared
AMD Ryzen AI Max+ 395 under Linux. Timing includes image preparation
after loading, worker synchronization, all compression attempts,
checksums and contiguous assembly. File I/O and validation are outside
the timer. As in the [workspace study](workspace.md#measurement-and-reproduction),
wall and summed CPU times average the 24 per-image medians after
pooling raw calls. P95 uses every measured wall time. Peak RSS includes
the priming frame. These batches use different orders and lengths from
the transition study.

| Run | v0.1.0 ms | Reserved ms | Lean ms | Lean speedup |
|---|---:|---:|---:|---:|
| [A](lean-a.csv.gz) | 10.770 | 1.251 | 1.247 | 8.63× |
| [B](lean-b.csv.gz) | 11.548 | 1.271 | 1.291 | 8.94× |
| [C](lean-c.csv.gz) | 12.795 | 1.658 | 1.260 | 10.16× |
| [D](lean-d.csv.gz) | 13.488 | 1.897 | 2.014 | 6.70× |

Load on the shared host varied. Lean took 2.6% less pooled CPU time
than Reserved. It was faster on the wall clock in A and C and slower
in B and D. Only one Kodak image reached 10× using the pooled per-image
medians. These runs support a memory reduction with comparable encoding
cost. They do not establish a consistent speedup.

The [fixed-cut PNGs](lanes-sizes.csv) averaged 658,367 bytes on Kodak,
0.18% smaller than v0.1.0. All 24 stayed within 1% per file and the
largest increase was 0.770%. The same 51 of 52 files passed across the
full corpus. The wallpaper `1-black-moon` still grew by 1.384%.

## Reproduce

See [driver builds, negative proof tests and workloads](../stripes/README.md#direct-match-lookup-and-smaller-deflate-buffers).
The library and CLI remain serial. The experiment uses writable input
and requires an AVX-512 CPU with VBMI. Rattle checks the distance bound
and the existing DEFLATE contracts. Concurrent PNG assembly, exact output
identity and peak RSS are tested separately.

```sh
python3 bench/stripes/workspace_study.py --lean --report bench/results/lean-transitions.csv.gz
python3 bench/stripes/workspace_study.py --lean --timed --report bench/results/lean-timed.csv.gz
python3 bench/stripes/team_report.py bench/results/lean-{a,b,c,d}.csv.gz
```
