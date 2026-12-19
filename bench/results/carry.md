# Can the reverse planner pass prices to the next step faster?

**Keep Lead Fast as the parallel reference.** Carry32 had the lowest
pooled mean elapsed time, down 4.31% relative to Lead Fast. It took
1.73% more scheduled CPU time, raised P95 latency by 6.32% and used
the same peak memory on the mixed inputs. Its CPU cost increased in
every paired rotation. Neither of the other rewrites reduced pooled
CPU time or P95.

These are experimental encoders. The public library and CLI remain
serial. No build sustained 13× over warmed v0.1.0.

## What changed in the loop

All four builds use Shift 8, the Lead Fast token loop and eight
workers. The original reverse planner compares the packed match
and literal candidates, stores the winning token and masks out its
low 32 bits. The next position uses that masked price. We tried to
shorten this dependency while retaining the original tie break.

On the local x86-64 build the original comparison already used a
conditional move. Disassembly of a middle step of the unrolled
`deflate::wide_plan::add_up` loop showed the following differences.

* SplitMin adds a second comparison of prices. It moves the
  masking of the literal table entry off the chain of additions.
* SplitCmp uses one condition in the source for two selections.
  The generated code compares the words again after masking.
* Carry32 shifts both candidates right to take their price minimum.
  The caller shifts the result left before the next literal addition.

The cover checks remain conditional in all four builds. The
experiment concerns the ordinary match versus literal decision.

## Measurements

[8270](carry-8270.csv.gz), [8271](carry-8271.csv.gz),
[8272](carry-8272.csv.gz) and [8273](carry-8273.csv.gz) each
rotate six builds in both orders twice. Each encoded 24 Kodak
images for 96 rounds, or 2,304 timed calls per build. Parallel
workers shared four groups of four CPUs with two tasks in each
group. We ran the builds and tests before the timed sweeps on a
shared Ryzen AI Max+ 395.

Mean elapsed time and CPU time average the 24 per-photo medians.
CPU time sums scheduled runtime across the process. P95 uses the
nearest rank over all timed frames. The wait column is the P95 of
the maximum run queue delay across tasks during a call.

| Build | Mean ms | CPU ms | P95 ms | Wait ms | vs v0.1.0 |
|---|---:|---:|---:|---:|---:|
| v0.1.0 | 14.020 | 13.799 | 18.575 | 2.293 | 1.00× |
| Current serial | 8.815 | 8.643 | 11.732 | 1.697 | 1.59× |
| Lead Fast | 2.033 | **7.223** | **5.835** | 4.522 | 6.90× |
| SplitMin | 2.033 | 7.363 | 6.055 | 4.422 | 6.89× |
| SplitCmp | 2.031 | 7.306 | 6.097 | 4.582 | 6.90× |
| Carry32 | **1.946** | 7.348 | 6.203 | 4.657 | **7.21×** |

Mean latency for the same Lead Fast binary ranged from 1.060 to
4.215 ms across the four sweeps. Carry32 beat it on 20 of 24
pooled image medians and in two of four sweeps. In the sweep with
the lowest Lead Fast latency, Carry32 took 1.243 ms. Run queue
delays were large enough to complicate comparisons of wall time.

Each rotation covers 12 consecutive rounds. The changes below use
Lead Fast in that rotation as the denominator.

| Build | Lower mean | Lower CPU | Median CPU change | CPU range | Lower P95 |
|---|---:|---:|---:|---:|---:|
| SplitMin | 5/8 | 0/8 | +2.49% | +1.03% to +3.77% | 4/8 |
| SplitCmp | 4/8 | 1/8 | +1.41% | −1.07% to +4.10% | 6/8 |
| Carry32 | 5/8 | 0/8 | +2.70% | +0.71% to +3.75% | 4/8 |

## Hardware counters and cycle samples

The [counter runs](carry-hw.csv.gz) measured eight processes per
build, each encoding the 18 landscape images six times. Results
are median user-mode events per frame including startup and I/O.
Both hardware studies used the full CPU 0–15 mask for each task.

| Build | Instructions M | Cycles M | Branches M | Branch misses |
|---|---:|---:|---:|---:|
| Lead Fast | 85.300 | 29.312 | 5.180 | 83,874 |
| SplitMin | 91.120 | 28.831 | 5.180 | 83,115 |
| SplitCmp | 92.285 | 28.112 | 5.180 | 82,627 |
| Carry32 | 91.121 | 29.679 | 5.180 | 82,609 |

Branch counts barely changed. The separate price calculations added
5.82 to 6.99 million retired instructions per landscape frame.
SplitCmp used the fewest cycles on this workload but used more CPU
time in seven of eight rotations over the full 24-photo set.

The [cycle profile](carry-profile.csv.gz) samples every 100,003
user cycles for two passes, in forward and reverse build order.
Each pass encoded 360 landscape frames per build. The denominator
includes all symbols, including unresolved samples.

| Build | Samples | In `add_up` | Share | In `hurry` and `follow` |
|---|---:|---:|---:|---:|
| Lead Fast | 213,521 | 51,896 | 24.30% | 22.50% |
| SplitMin | 207,480 | 55,415 | 26.71% | 22.95% |
| SplitCmp | 206,853 | 54,501 | 26.35% | 22.82% |
| Carry32 | 210,803 | 57,181 | 27.13% | 21.52% |

All three rewrites increased both the count and share of samples
in the reverse loop. Sample totals vary across processes and depend
on scheduling and CPU frequency. Use them to locate work. The two
token emission loops together account for another 22.50% of the
control's samples, close to the reverse planner's share.

## Correctness and memory

The [Carry32 contract](../stripes/layout/carry32.patch) proves a
local fact for any two unsigned 64-bit candidates. The price passed
to the next position equals the high half of the stored winner.
Rattle rejected a mutation that discarded one additional match
price bit. This proof does not establish equivalence of whole PNG
encoders. The other variants rely on the original planner's bounds
checks and differential tests for the new arithmetic.

Each build reproduced the [archived Shift 8 digests](recovery-choices.csv.gz)
on 52 originals and 156 derived images. The harness compared the PNG
buffers directly across builds and decoded the common output with
Rust png. All 52 originals stayed within 1% of v0.1.0 and their
total size decreased 0.036%. All 9,216 timed parallel outputs also
matched the archived Shift 8 sizes and hashes.

The [mixed sequences](carry-sizes.csv.gz) matched the previous
Shift 8 outputs at 317 positions per build.
Peak RSS reached 8,152 KiB in every build. In the timed Kodak runs
all parallel builds had a median pre-call RSS of 7,556 KiB.

## Replay

See [building and measuring the variants](../stripes/README.md#carrying-the-suffix-price).
To check the archived measurements, run

```sh
sweeps=(bench/results/carry-827*.csv.gz)
python3 bench/stripes/team_report.py "${sweeps[@]}"
python3 bench/stripes/cost_study.py --carry --windows "${sweeps[@]}"
python3 bench/stripes/cost_study.py --carry --report bench/results/carry-hw.csv.gz
python3 bench/stripes/branch_study.py --carry --report bench/results/carry-profile.csv.gz
python3 bench/stripes/index_study.py --carry --report bench/results/carry-sizes.csv.gz
```
