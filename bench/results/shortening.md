# When does shortening a DEFLATE match pay off?

**Whole4 cut pooled encode time by 10.6% and CPU time by 8.8%
against Shift 8, but five of 52 original files grew by more than
1% over v0.1.0.** Smooth kept all 52 within the size limit and
saved 3.3% CPU time. Its elapsed time improved by only 0.7% and
two additional derived images exceeded the limit. Keep the existing
Shift 8 control for further comparisons. These drivers are experiments.
The public library and CLI remain serial.

## Four confirmation sweeps

After local builds and tests finished, we ran 96 rounds over the
24 Kodak images. Each build encoded 2,304 timed frames. Mean elapsed
time and scheduled CPU time average the per-photo medians, with
observations pooled before computing each median. P95 takes the
nearest rank over individual elapsed times. CPU time sums all tasks.
The speedups use warmed v0.1.0 in the same measurements.

| Build | Mean ms | CPU ms | P95 ms | vs v0.1.0 | Within 1% on Kodak |
|---|---:|---:|---:|---:|---:|
| v0.1.0 | 15.132 | 14.843 | 17.551 | 1.00× | 24 |
| Current serial | 9.360 | 9.199 | 11.247 | 1.62× | 24 |
| Shift 8 | 2.050 | 7.452 | 6.014 | 7.38× | 24 |
| Whole | 1.929 | 6.880 | 5.563 | 7.84× | 23 |
| Whole4 | 1.833 | 6.796 | 5.696 | 8.25× | 23 |
| Smooth | 2.035 | 7.206 | 5.833 | 7.43× | 24 |

The shared host's load changed substantially. Here are the mean
times in ms for each 24-round sweep. Only seed 8236 produced a
13× mean, with Whole at 13.89× and Whole4 at 13.92×. Both missed
the size target on `kodim13` at +1.093%.

| Seed | Shift 8 | Whole | Whole4 | Smooth |
|---|---:|---:|---:|---:|
| [8234](shortening-8234.csv.gz) | 4.028 | 3.741 | 3.629 | 3.805 |
| [8235](shortening-8235.csv.gz) | 2.272 | 2.124 | 2.165 | 2.286 |
| [8236](shortening-8236.csv.gz) | 1.044 | 0.949 | 0.947 | 1.063 |
| [8237](shortening-8237.csv.gz) | 1.169 | 1.094 | 1.020 | 1.139 |

Each rotation compares 12 rounds with the same control and photo
order. Entries show how many of the eight rotations beat Shift 8
and the median percentage change over those rotations.

| Build | Mean time | CPU time | P95 |
|---|---:|---:|---:|
| Whole | 7/8 (−9.54%) | 8/8 (−7.70%) | 7/8 (−7.36%) |
| Whole4 | 7/8 (−10.39%) | 8/8 (−8.37%) | 7/8 (−13.47%) |
| Smooth | 4/8 (−0.86%) | 7/8 (−2.66%) | 5/8 (−7.08%) |

Smooth's CPU savings concentrated on photos where more stripes
skipped the shorter candidate. Median per-photo CPU changes were
−0.62% on six images with no stripes using the simpler path,
−3.46% on nine images with one to four such stripes and −4.71%
on nine images with five to eight. These groups differ in content.
The six unchanged images also showed a +1.04% median change in the
pilot, illustrating the variability of small differences.

## Hardware counters

The [counter run](shortening-hw.csv.gz) measured eight processes per
build with grouped user-space perf events. Each process encoded the
18 landscape Kodak photos six times. These medians per frame include
startup and I/O. All tasks inherited CPUs 0–15 without the placement
restrictions used in the latency measurements.

| Driver | Instructions M | Cycles M | Branches M | Mispredictions |
|---|---:|---:|---:|---:|
| Shift 8 | 87.965 | 31.881 | 5.173 | 83,622 |
| Whole | 82.167 | 30.221 | 5.184 | 84,353 |
| Whole4 | 81.300 | 31.079 | 4.312 | 84,655 |
| Smooth | 85.515 | 32.083 | 5.177 | 86,803 |

Smooth retired 2.8% fewer instructions but used 0.6% more cycles
in this run. The earlier run under heavier load had a similar
instruction reduction and fewer cycles. The hardware counters
alone give weak evidence for a stable cycle reduction.

## Why try fewer lengths?

A user-space cycle sample of Shift 8 on 360 landscape encodes
attributed about 26% of samples to the reverse cost loop and another
24% to emitting planned tokens. Branching at every position to skip
work for short matches increased mispredictions in preliminary runs.
We instead specialized the reverse loop once per 4 KiB part.

The wide planner normally compares a literal, the full candidate,
and a match one byte shorter. Dropping a byte can let a better match
start at the next position. Whole omits that option on ordinary
steps. Whole4 also checks four cover flags together. Both builds
produced identical PNGs. The special handling of long matches,
validation of selected matches and scalar tail remain in place.

Smooth uses the existing sample of filtered residuals to select
Whole on stripes whose capped mean absolute residual is below four.
It keeps both lengths on other stripes. That threshold was chosen
after inspecting sizes on all 52 originals. It selected 82 of 192
Kodak stripes. The flipped and repeated images were checked after
selection. They are related inputs derived from the same sources.

## Compression and memory

The [stripe comparison](shortening-choices.csv.gz) independently
recomputes the decision from the filtered rows recovered from each
Shift 8 PNG. Each Smooth stripe must match its selected control's
full IDAT chunk, including the CRC. All 1,248 decisions matched
and Rust png recovered the original pixels.

| Set | Full-only choices | Shift 8 | Whole | Smooth | Smooth total growth | Smooth worst |
|---|---:|---:|---:|---:|---:|---:|
| Original | 180/416 | 52/52 | 47/52 | 52/52 | −0.018% | +0.996% |
| Vertically flipped | 178/416 | 50/52 | 49/52 | 49/52 | −0.224% | +1.106% |
| Repeated rows | 247/416 | 49/52 | 47/52 | 48/52 | −0.003% | +1.172% |

Counts use a 1% size limit against the same input encoded by v0.1.0.
Smooth added two misses relative to Shift 8, flipped `picsum-129`
and repeated `kodim24`. Whole missed five originals including
`kodim13` and increased total bytes by 0.064% on the originals.

Two runs of the mixed sequences [before](shortening-sizes.csv.gz) and
[after](shortening-post-sizes.csv.gz) isolated builds covered 317 frame
positions per build. Each input and output digest matched across
runs. Whole and Whole4 peaked at 8,148 KiB. Shift 8 and Smooth both
reached 8,152 KiB, leaving 40 KiB under 8 MiB.
These are process high-water marks on the tested sequences.

## Earlier runs with concurrent local work

[8230](shortening-8230.csv.gz), [8231](shortening-8231.csv.gz),
[8232](shortening-8232.csv.gz) and [8233](shortening-8233.csv.gz)
overlapped proof checks or tests. All three candidates used less
CPU time in all eight rotations. Median changes were −7.19% for
Whole, −6.99% for Whole4 and −1.97% for Smooth. Smooth won on
wall time in four rotations and P95 in six. Pooled wall time
changed from 5.215 to 5.150 ms and P95 from 14.771 to 14.726 ms.
[Hardware counters](shortening-pilot-hw.csv.gz) showed 87.97 million
instructions per Shift 8 frame and 85.52 million for Smooth.

## Reproduction

See the [driver and commands](../stripes/README.md#trying-a-shorter-deflate-match).
This experiment uses eight persistent workers including the caller,
the AVX-512 assembly build and fixed Paeth at level 6. Each call
encodes one image and returns a contiguous PNG. Two tasks share
each four-core CPU set on this Ryzen AI Max+ 395. The serial
controls inherit CPUs 0–15. Each sweep rotates six drivers in each
direction twice and changes the order of the Kodak photos. The seed
controls image order. Other users' workloads varied across sweeps.

To replay the confirmation results from the repository root, run

```sh
files=(bench/results/shortening-823[4-7].csv.gz)
python3 bench/stripes/team_report.py "${files[@]}"
python3 bench/stripes/cost_study.py --shortening --windows "${files[@]}"
python3 bench/stripes/cost_study.py --shortening --report bench/results/shortening-hw.csv.gz
python3 bench/stripes/index_study.py --shortening --report bench/results/shortening-sizes.csv.gz
python3 bench/stripes/shortening_study.py --report bench/results/shortening-choices.csv.gz --timings "${files[@]}"
```
