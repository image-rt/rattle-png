# Can an ordinary part skip every cover check?

**Keep Single Write as the experimental reference.** Plain 8
removed 24.93% of branches and 4.44% of instructions on landscape
photos. Across 240 matched rounds on all 24 Kodak images, CPU
time fell only 0.15% and mean elapsed time rose 0.23%. The
fastest individual sweep reached 12.57× over warmed v0.1.0.
No sweep reached 13×. The public library and CLI remain serial.

## Which checks can be removed?

The [Single Write baseline](writes.md) scans each 4,096-byte part
backwards. At an ordinary position it compares the proposed match,
that match shortened by one byte and a literal. A high bit on a
step marks a special match covering multiple positions. Those
matches need a separate routine. The baseline checks this bit
at every position in a four-step loop.

| Build | Ordinary part | Part with a cover marker |
|---|---|---|
| Single Write | Check each step, four at a time | Same |
| [Roll 8](../stripes/layout/roll8.patch) | Check each step, eight at a time | Same |
| [Plain 4](../stripes/layout/plain4.patch) | Four steps per loop, no marker checks | Original four-step loop |
| [Plain 8](../stripes/layout/plain8.patch) | Eight steps per loop, no marker checks | Original four-step loop |

Both Plain builds start with a fresh flag in `lengthen`. Emitting
a cover marker clears the flag for the remainder of that part.
This lets the reverse planner decide once, without a second scan.
The Plain 8 ordinary loop on this x86-64 build has just the loop
branch for eight positions. It still uses the result at one
position to price a literal at the next, so removing checks
does not remove the serial dependency between steps.

## Kodak timing

Each sweep rotates six builds over 24 rounds, once forward
and once backward every 12 rounds. Each round covers all 24
Kodak photos after priming each shape. Eight workers share four
CPU sets of four logical CPUs on a Ryzen AI Max+ 395. We ran
the builds and tests before timing on this shared host.

The mean and scheduled CPU figures average per-photo medians.
CPU time sums scheduled runtime across tasks. P95 uses all timed
calls. Wait is the P95 of the longest run queue delay among
tasks during a call. Speedup uses warmed v0.1.0 in the same run.

### Main study, 96 rounds

[8340](settle-8340.csv.gz), [8341](settle-8341.csv.gz),
[8342](settle-8342.csv.gz) and [8343](settle-8343.csv.gz)
give 2,304 timed calls per build.

| Build | Mean ms | CPU ms | P95 ms | Wait ms | vs v0.1.0 |
|---|---:|---:|---:|---:|---:|
| v0.1.0 | 12.261 | 11.961 | 17.360 | 1.345 | 1.00× |
| Current serial | 7.182 | 6.986 | 10.911 | 1.085 | 1.71× |
| Single Write | 1.432 | 6.302 | 4.889 | 3.433 | 8.56× |
| Roll 8 | 1.373 | 6.300 | 4.842 | 3.425 | 8.93× |
| Plain 4 | 1.425 | 6.315 | 4.527 | 3.223 | 8.60× |
| Plain 8 | 1.415 | 6.216 | 4.492 | 3.139 | 8.67× |

Plain 8 reduced elapsed time by 1.20%, CPU time by 1.36% and P95
by 8.12% against Single Write. It used less CPU on 20 of 24
images. Scheduling changed considerably during these sweeps.
Single Write averaged 3.106 ms in the first and 0.915 ms in the
last. Roll 8 had the lowest pooled elapsed time while its CPU
time was within 0.03% of Single Write.

### Follow-up, 48 rounds

[8350](settle-8350.csv.gz) and [8351](settle-8351.csv.gz)
used the same binaries for 1,152 more timed calls per build.

| Build | Mean ms | CPU ms | P95 ms | Wait ms | vs v0.1.0 |
|---|---:|---:|---:|---:|---:|
| v0.1.0 | 11.132 | 11.078 | 15.158 | 0.213 | 1.00× |
| Current serial | 6.364 | 6.340 | 9.658 | 0.101 | 1.75× |
| Single Write | 0.919 | 5.561 | 1.858 | 0.931 | 12.11× |
| Roll 8 | 0.914 | 5.538 | 1.950 | 0.982 | 12.18× |
| Plain 4 | 0.908 | 5.535 | 2.056 | 1.060 | 12.25× |
| Plain 8 | 0.911 | 5.489 | 2.110 | 1.046 | 12.22× |

Against Single Write, Plain 8 saved 0.88% elapsed time and 1.30%
CPU time. It again used less CPU on 20 of 24 images. Its P95
rose 13.54%, while the P95 of the maximum wait rose 12.31%.
Plain 4 had the lowest mean elapsed time in this series.

### Confirmation, 96 rounds

After the reversal in P95 we ran another complete set of four
sweeps, [8360](settle-8360.csv.gz), [8361](settle-8361.csv.gz),
[8362](settle-8362.csv.gz) and [8363](settle-8363.csv.gz).
They contribute 2,304 calls per build.

| Build | Mean ms | CPU ms | P95 ms | Wait ms | vs v0.1.0 |
|---|---:|---:|---:|---:|---:|
| v0.1.0 | 11.625 | 11.543 | 15.812 | 0.377 | 1.00× |
| Current serial | 6.706 | 6.650 | 9.812 | 0.288 | 1.73× |
| Single Write | 0.973 | 6.101 | 2.990 | 1.858 | 11.95× |
| Roll 8 | 0.972 | 6.118 | 2.763 | 1.699 | 11.96× |
| Plain 4 | 0.978 | 6.156 | 2.989 | 1.921 | 11.88× |
| Plain 8 | 0.976 | 6.101 | 2.758 | 1.717 | 11.91× |

Plain 8 was 0.34% slower on average with effectively unchanged
CPU time. It saved CPU on 12 of 24 images. P95 fell by 7.76%.
The direction of these latency changes varied between runs.

### All 240 rounds

Pooling the raw observations before taking the per-photo medians
gives 5,760 timed calls per build. This estimate weights all
observations equally within a photo. It differs from averaging
the three series means.

| Build | Mean ms | CPU ms | P95 ms | Wait ms | vs v0.1.0 |
|---|---:|---:|---:|---:|---:|
| v0.1.0 | 11.600 | 11.477 | 16.718 | 0.803 | 1.00× |
| Current serial | 6.701 | 6.636 | 10.514 | 0.520 | 1.73× |
| Single Write | 0.974 | 5.944 | 3.952 | 2.683 | 11.91× |
| Roll 8 | 0.977 | 5.946 | 3.898 | 2.644 | 11.87× |
| Plain 4 | 0.976 | 5.965 | 3.885 | 2.599 | 11.88× |
| Plain 8 | 0.976 | 5.935 | 3.773 | 2.546 | 11.89× |

The table below counts complete 12-round rotations with a lower
cost than Single Write. Changes are medians of the 20 paired
percentage changes. The median favors Plain 8 slightly, but its
elapsed-time changes ranged from −8.26% to +25.32%.

| Build | Lower mean | Mean change | Lower CPU | CPU change | Lower P95 | P95 change |
|---|---:|---:|---:|---:|---:|---:|
| Roll 8 | 10/20 | +0.04% | 12/20 | −0.24% | 7/20 | +5.88% |
| Plain 4 | 8/20 | +0.49% | 11/20 | −0.15% | 7/20 | +7.38% |
| Plain 8 | 11/20 | −0.65% | 13/20 | −0.63% | 11/20 | −0.42% |

## Why fewer branches did not translate directly into saved time

The [hardware counter](settle-hw.csv.gz) and
[memory dispatch](settle-ops.csv.gz) passes used CPUs 0–15.
Each row gives median user-mode events per frame over eight
processes per build. A process encoded the 18 landscape photos
six times. Counts include startup and I/O. The separate RSS
measurement used the mixed input sequences.

| Build | Instructions M | Branches M | Misses | Cycles M | Memory ops M | Peak KiB |
|---|---:|---:|---:|---:|---:|---:|
| Single Write | 85.722 | 4.904 | 53,098 | 25.817 | 34.700 | 8,152 |
| Roll 8 | 85.147 | 4.760 | 55,711 | 25.885 | 34.903 | 8,152 |
| Plain 4 | 82.458 | 3.817 | 54,630 | 26.028 | 34.771 | 8,160 |
| Plain 8 | 81.915 | 3.681 | 55,158 | 25.792 | 34.845 | 8,148 |

Plain 8 removed 1.22 million branches per frame against Single
Write, down 24.93%. Branch misses rose 3.88%. Instructions fell
4.44% but cycles fell just 0.10% in this pass. Total operations
dispatched to the load/store unit rose 0.42%. This event includes
read-modify-write operations and does not measure DRAM traffic.
Peak RSS differed by at most three 4 KiB pages.

The [cycle profile](settle-profile.csv.gz) sampled every 100,003
user cycles in a forward and a reverse pass of 360 landscape
frames each. Shares include unresolved symbols in the denominator.

| Build | Total samples | add_up | Share | lengthen | Share |
|---|---:|---:|---:|---:|---:|
| Single Write | 213,427 | 54,297 | 25.44% | 18,402 | 8.62% |
| Roll 8 | 205,224 | 51,832 | 25.26% | 17,990 | 8.77% |
| Plain 4 | 208,689 | 52,030 | 24.93% | 18,177 | 8.71% |
| Plain 8 | 210,092 | 51,013 | 24.28% | 18,353 | 8.74% |

### A repeat length of 23 versus 24

The [single-worker study](settle-runs.csv.gz) pinned one process
to CPU 5. Each process encoded 16 single-row RGB images of 65,536
pixels. We inverted first-row Paeth to control the residuals.
Each random string appears twice with distinct separators.
The mixed case varies the length from 8 through 23. These are
input lengths. The planner chooses its own matches.

| Repeat bytes | Single Write branches | Plain 8 branches | Plain 8 cycle change | Lower cycles |
|---|---:|---:|---:|---:|
| 8 | 880,028 | 658,598 | +0.53% | 4/8 |
| 23 | 839,795 | 618,364 | −3.84% | 6/8 |
| 24 | 844,595 | 844,636 | +1.36% | 3/8 |
| 25 | 840,633 | 840,674 | −0.31% | 5/8 |
| 240 | 708,024 | 708,066 | +3.15% | 1/8 |
| Mixed | 870,616 | 649,185 | +0.14% | 4/8 |

Branches are median counts per frame. Cycle change is the
median of eight paired changes against Single Write. At 23
bytes, the final eight-byte match can reach back 15 positions.
At 24 it can reach back 16 and trigger cover handling. The
branch savings disappear at this boundary. The mixed case
also illustrates why branch counts alone cannot predict speed.

## What is verified?

Rattle checks the loop measure, slices, table accesses and the
two bounds in `ordinary`. For the matches classified there, the
ordinary representation requires a backward reach below 16 and
a forward length below 240. It rejected changing either strict
bound to an inclusive one. The loop can use the final group
down to position zero because the split starts one word before
the first step and the fused table has two words of padding.

The proof of the local predicate does not establish that the flag
describes every table entry or that both loops choose identical
tokens. [Differential tests](../stripes/test_settle.py) exercise
all eight alignments near part boundaries, worker reuse, retries
and repeat lengths around the two thresholds.

All four builds produced identical PNG buffers on 52 originals
and 156 derived inputs. Each common PNG decoded to the input
pixels with Rust png. All [317 mixed positions](settle-sizes.csv.gz)
matched the earlier Shift 8 sizes and digests. Every original
stayed within 1% of v0.1.0 and aggregate size fell 0.036%.
The input and output digests and byte counts of all 23,040
timed parallel encodes matched the [archived Shift 8 results](recovery-choices.csv.gz).

## Replay

[Build and run the variants](../stripes/README.md#reverse-planning-without-cover-checks-on-ordinary-parts)
or summarize the archives from the repository root with Bash.

```sh
for series in 834 835 836 83; do
    sweeps=(bench/results/settle-"${series}"*.csv.gz)
    python3 bench/stripes/team_report.py "${sweeps[@]}"
    python3 bench/stripes/cost_study.py --settle --windows "${sweeps[@]}"
done
python3 bench/stripes/cost_study.py --settle --report bench/results/settle-hw.csv.gz
python3 bench/stripes/cost_study.py --settle --memory-ops --report bench/results/settle-ops.csv.gz
python3 bench/stripes/branch_study.py --settle --report bench/results/settle-profile.csv.gz
python3 bench/stripes/index_study.py --settle --report bench/results/settle-sizes.csv.gz
python3 bench/stripes/reach_study.py --settle --report bench/results/settle-runs.csv.gz
```
