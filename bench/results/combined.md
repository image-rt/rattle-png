# Do reverse planner shortcuts help Lead Fast?

**Keep Lead Fast with the original Shift 8 planner.** It had the
lowest pooled mean, CPU time and P95 in this experiment. Both
planner changes used more CPU time than Lead Fast alone in all
four paired sweeps. Skipping invalid shorter matches saved
instructions, but the new branch was expensive. All six parallel
builds preserved the Shift 8 bitstream.

These drivers are isolated experiments. The library and CLI remain
serial. The fastest pooled result was 11.39× over warmed v0.1.0.
The 13× target remains open.

## Three planners and two token loops

Each of [8260](combined-8260.csv.gz), [8261](combined-8261.csv.gz),
[8262](combined-8262.csv.gz) and [8263](combined-8263.csv.gz)
rotated eight builds through all positions in both directions.
Each build encoded 24 Kodak images for 64 rounds, or 1,536 timed
frames. All parallel builds used eight workers with two tasks per
four-core set. Local builds and verification finished before timing.

Mean elapsed time and CPU time average 24 per-photo medians after
pooling observations. CPU time sums scheduled runtime over the
process's tasks. P95 uses the nearest rank across timed calls.
Speedups divide the warmed v0.1.0 mean by the corresponding mean.

| Build | Mean ms | CPU ms | P95 ms | vs v0.1.0 |
|---|---:|---:|---:|---:|
| v0.1.0 | 12.883 | 12.735 | 16.940 | 1.00× |
| Current serial | 7.758 | 7.670 | 10.551 | 1.66× |
| Shift 8 | 1.208 | 6.827 | 3.855 | 10.67× |
| Shift 8 + Lead Fast | **1.131** | **6.657** | **3.578** | **11.39×** |
| Shift4 | 1.230 | 6.869 | 3.870 | 10.48× |
| Shift4 + Lead Fast | 1.192 | 6.810 | 3.620 | 10.81× |
| Min4 | 1.280 | 7.323 | 3.790 | 10.07× |
| Min4 + Lead Fast | 1.184 | 7.047 | 3.593 | 10.88× |

Lead Fast reduced pooled CPU time by 2.50% and mean latency by
6.36% against Shift 8. It reduced CPU time in all four sweeps and on
23 of 24 images. Mean latency improved in only two sweeps. The host
was shared and the P95 of the largest per-task queue delay reached
2.292 ms with Lead Fast. Its individual sweep speedups ranged from
9.55× to 11.81×. Use the within-sweep comparisons for decisions
about the planner.

## Isolating the changes

Each row changes one choice while holding the other fixed. The last
two columns summarize the CPU change across the four sweeps.

| Control | Trial | Lower CPU | Median change | Range |
|---|---|---:|---:|---:|
| Shift 8 | Shift 8 + Lead Fast | 4/4 | −1.89% | −5.68% to −0.87% |
| Shift4 | Shift4 + Lead Fast | 3/4 | −0.14% | −2.45% to +0.11% |
| Min4 | Min4 + Lead Fast | 4/4 | −4.83% | −7.00% to −0.51% |
| Shift 8 | Shift4 | 2/4 | +0.25% | −1.32% to +4.11% |
| Shift 8 + Lead Fast | Shift4 + Lead Fast | 0/4 | +3.11% | +0.54% to +4.50% |
| Shift4 | Min4 | 0/4 | +6.59% | +5.76% to +9.69% |
| Shift4 + Lead Fast | Min4 + Lead Fast | 0/4 | +3.05% | +0.36% to +6.45% |

Adding Lead Fast to Min4 improved CPU time, but Min4 with Lead Fast
still used more CPU time than the original planner with Lead Fast
in every sweep. The median penalty was 5.96%.

## Hardware counters

The [grouped user-mode counters](combined-hw.csv.gz) are medians
per frame over 12 processes per build. Each process encoded the
18 landscape Kodak photos six times. This measurement includes
startup and I/O. All tasks inherited CPUs 0–15 without the CPU
grouping used for timed calls.

| Build | Instructions M | Cycles M | Branches M | Branch misses |
|---|---:|---:|---:|---:|
| Shift 8 | 87.965 | 27.598 | 5.173 | 80,404 |
| Shift 8 + Lead Fast | 85.299 | 27.727 | 5.180 | 82,486 |
| Shift4 | 87.096 | 27.915 | 4.301 | 80,558 |
| Shift4 + Lead Fast | 84.431 | 27.339 | 4.308 | 81,445 |
| Min4 | 84.965 | 29.481 | 4.592 | 186,778 |
| Min4 + Lead Fast | 82.299 | 27.959 | 4.599 | 164,991 |

Shift4 with Lead Fast had the lowest cycle count in this separate
landscape workload. Its advantage did not carry over to scheduled
CPU time in the matched 24-photo runs. Min4 with Lead Fast retired
the fewest instructions and more than doubled branch misses
compared with Shift4 with Lead Fast.

## Why the minimum-length test can cost time

Shift 8 checks each candidate for a covering match separately.
Shift4 checks four flags together. If any flag is set it processes
the rightmost position separately, preserving the order of updates.
Min4 starts from Shift4. When all four ordinary lengths are at most
three, it skips the shortened candidates. Even a full three-byte
match would have only two bytes left after shortening. All three
planners still check that a selected match agrees with the input.

We [sampled user-mode branch misses](combined-profile.csv.gz) with
Linux perf every 1,009 events. Each process encoded the 18 landscape
Kodak frames 20 times. We ran the six builds in forward and reverse
order. These are sample counts by symbol, separate from the timed
sweeps. The host was busy with proof checks during sampling.
Instruction sampling can land after the branch that triggered it.

| Build | Reverse cost loop, forward run | Reverse cost loop, reverse run | All symbols, both runs |
|---|---:|---:|---:|
| Shift 8 | 352 | 376 | 58,031 |
| Shift 8 + Lead Fast | 381 | 391 | 59,611 |
| Shift4 | 360 | 311 | 57,032 |
| Shift4 + Lead Fast | 324 | 315 | 58,403 |
| Min4 | 30,365 | 30,103 | 128,215 |
| Min4 + Lead Fast | 30,179 | 30,370 | 118,874 |

With Lead Fast, switching from Shift4 to Min4 added 60,471
branch-miss samples overall. The reverse cost loop accounted for
59,910 of the additional samples. In contrast, the ordinary token
loop had 31,111 samples with Shift4 and 31,388 with Min4.

## Verification and memory

The [Min4 proof](../stripes/layout/min4.patch) uses the low byte
of the bitwise OR of four plan words. It proves that when the test
succeeds each individual length field is at most three. Rattle
rejected changing the threshold to allow four. This property
concerns the predicate. The harness checks bitstream identity
independently.

All six builds reproduced the [archived Shift 8 bytes](recovery-choices.csv.gz)
as checked by SHA-256 across 52 original images and 156 related
inputs. We compared PNG buffers directly between builds and decoded
the common output with Rust png. The same 52 originals stayed within
1% of v0.1.0 with total size 0.036% smaller.

The [mixed sequences](combined-sizes.csv.gz) checked 317 positions
per build. Sizes and digests matched Shift 8 throughout. Peak RSS
was 8,148 KiB for Lead Fast with Shift 8 or Min4 and 8,152 KiB
for the other four builds. This one-page spread is too small to
conclude that a build saves memory.

## Replay

See the [build instructions](../stripes/README.md#pairing-reverse-planning-and-token-emission)
for the controls and measurement commands. Analyze the archived files
from the repository root with

```sh
sweeps=(bench/results/combined-826*.csv.gz)
python3 bench/stripes/team_report.py "${sweeps[@]}"
python3 bench/stripes/cost_study.py --combined --windows "${sweeps[@]}"
python3 bench/stripes/cost_study.py --combined --report bench/results/combined-hw.csv.gz
python3 bench/stripes/index_study.py --combined --report bench/results/combined-sizes.csv.gz
```
