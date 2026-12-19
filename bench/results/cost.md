# Which DEFLATE changes save work?

**Quads reduced mean Kodak latency by 4.3% against the previous
[handoff driver](handoff.md)** across 96 rounds. It reached 10.06×
over warmed v0.1.0 and 5.82× over the current serial encoder.
Only two of four sweeps cleared 10×. CPU time and P95 latency
both rose slightly. Keep this as a latency experiment until the
improvement survives more workloads and host conditions.

## Four paired Kodak sweeps

Each sweep rotated six executables over 24 rounds. Each number is
the mean of 24 per-photo median times in milliseconds. A single
image is encoded at a time. Serial controls reuse their processes.
All parallel drivers use seven persistent workers including the
caller, writable input, fixed Paeth and a contiguous output PNG.

| Run | v0.1.0 | Current | Handoff | Literal | Batch | Quads | Quads vs v0.1.0 |
|---|---:|---:|---:|---:|---:|---:|---:|
| [A](cost-a.csv.gz) | 11.139 | 6.372 | 1.036 | 1.017 | 1.035 | 1.020 | 10.92× |
| [B](cost-b.csv.gz) | 14.990 | 9.257 | 3.248 | 2.875 | 2.954 | 3.164 | 4.74× |
| [C](cost-c.csv.gz) | 11.546 | 6.610 | 1.170 | 1.155 | 1.116 | 1.146 | 10.08× |
| [D](cost-d.csv.gz) | 12.189 | 7.115 | 1.530 | 1.284 | 1.582 | 1.301 | 9.37× |

Pooling all observations before taking medians gives the following
results. P95 uses all timed calls. CPU time sums scheduled time
across workers. The last column counts photos with a median speedup
of at least 10× and file growth within 1% against warmed v0.1.0.

| Build | Wall ms | CPU ms | P95 ms | vs v0.1.0 | Both |
|---|---:|---:|---:|---:|---:|
| v0.1.0 | 11.896 | 11.746 | 16.200 | 1.00× | 0/24 |
| Current serial | 6.883 | 6.832 | 10.196 | 1.73× | 0/24 |
| Handoff | 1.236 | 6.284 | 5.877 | 9.63× | 7/24 |
| Literal | 1.190 | 6.431 | 5.422 | 9.99× | 18/24 |
| Batch | 1.187 | 6.339 | 5.732 | 10.02× | 16/24 |
| Quads | 1.183 | 6.297 | 5.976 | 10.06× | 17/24 |

To check sensitivity to load, split each sweep into two 12-round
groups. Each covers every driver position in forward and reverse
order. Compute the same per-photo medians inside each group and
compare against Handoff within that group.

| Build | Lower wall time | Median wall change | Lower CPU time | Median CPU change |
|---|---:|---:|---:|---:|
| Literal | 5/8 | −3.08% | 3/8 | +2.53% |
| Batch | 4/8 | −1.57% | 3/8 | +0.23% |
| Quads | 7/8 | −2.94% | 1/8 | +0.78% |

Quads won most often on latency. Its changes ranged from −14.71%
to +2.90%. Literal had the lowest pooled P95 and met both goals on
the most images. No variant consistently saved CPU time. The three
pooled means are just 7 µs apart, small compared with variation
between sweeps.

## Why the instruction count alone is misleading

A pilot with Linux `perf record` sampled user cycles every 181,211
events on 360 landscape frames in the handoff driver. About 24.5%
of samples landed in `wide_plan::add_up`, 15.0% in `planned::hurry`
and 8.6% in `planned::follow`. That led to two ways to speed up
literal emission and one change to reverse cost accumulation.

| Build | Instructions M | Branches M | Mispredictions | Cycles M |
|---|---:|---:|---:|---:|
| Handoff | 88.335 | 5.179 | 75,492 | 26.076 |
| Literal | 79.159 | 5.292 | 161,326 | 27.712 |
| Batch | 81.602 | 4.940 | 124,896 | 26.557 |
| Quads | 87.658 | 5.177 | 124,318 | 26.860 |

[Grouped hardware counters](cost-hw.csv.gz) are median per-frame
counts from eight processes per build. Each ran the 18 landscape
Kodak photos six times in order on seven workers. These counts
include user-space startup, I/O and coordination with PNG output
sent to the null device. The latency experiment times the in-memory
encode and reads back the complete PNG separately.

Literal skipped match validation for single literals. That saved
10.4% of retired instructions but more than doubled branch misses.
Batch checked four lengths together and saved 7.6% of instructions
with 65.4% more misses. Quads tried to skip the match alternatives
in the reverse planner. It saved less than 1% of instructions.
None reduced median cycles in this sample. The counts suggest a
branch cost, but cannot isolate its contribution to total time.

## Output and memory

The [eight transition trials](cost-transitions.csv.gz) compared PNG
bytes across builds at every position and checked all 52 images
against the [fixed stripe hashes](lanes-sizes.csv). All matched.
The Kodak sweeps also checked Paeth residuals and decoded pixels
with Rust png. Mean Kodak size was 658,367 bytes, down 0.18%
from v0.1.0. All 24 Kodak files stayed within 1% growth. Across
the full set 51 of 52 passed, with `1-black-moon` at +1.384%.

| Max process RSS in KiB | Kodak | Mixed | Noise | Cycle | Reverse |
|---|---:|---:|---:|---:|---:|
| Handoff | 7,612 | 8,116 | 8,104 | 8,120 | 8,120 |
| Literal | 7,616 | 8,116 | 8,108 | 8,112 | 8,116 |
| Batch | 7,612 | 8,116 | 8,104 | 8,116 | 8,120 |
| Quads | 7,612 | 8,112 | 8,104 | 8,116 | 8,116 |

Cycle and Reverse alternate photos, black and random RGB frames for
108 calls in each order. The largest observation left 72 KiB below
8 MiB. This is a measurement on this host and corpus. It gives no
general bound on memory consumption. Rattle checks the DEFLATE
contracts and rejects a mutation that allows the four-byte path
with only three bytes left. The full PNG byte comparison and the
worker protocol rely on tests.

## Reproduce

See [build and measurement commands](../stripes/README.md#deflate-loop-costs)
and the [handoff timing boundaries](handoff.md#reproduction-and-scope).
The machine was a shared Ryzen AI Max+ 395 running Linux. All workers
could run on CPUs 0–15 with no individual pinning. The experimental
binary requires the pinned Rattle AVX-512 target including VBMI.
The normal library and CLI remain serial.

```sh
python3 bench/stripes/team_report.py bench/results/cost-{a,b,c,d}.csv.gz
python3 bench/stripes/cost_study.py --windows bench/results/cost-{a,b,c,d}.csv.gz
python3 bench/stripes/cost_study.py --report bench/results/cost-hw.csv.gz
python3 bench/stripes/workspace_study.py --cost --timed --report bench/results/cost-transitions.csv.gz
```
