# Can workers finish a PNG without a second barrier?

**Letting the caller collect each finished stripe reduced unpinned
latency in all six Kodak sweeps.** The new mode also beat the barrier
mode in the same executable in each sweep. Pinning each worker to one
physical core helped under heavy contention and hurt in the first two
runs. Leave placement to the scheduler by default on a shared host.

The fastest unpinned handoff run reached **9.75×** over warmed v0.1.0.
None of the six reproduced a 10× average. Mixed inputs peaked at
**8,120 KiB**, leaving 72 KiB below 8 MiB. All parallel configurations
preserved the [lean encoder's](lean.md) bytes on 52 images. The library
and CLI remain serial.

## Six unpinned comparisons

Each entry is a mean of 24 per-photo median encode times in ms.
“Lean” is the previous executable. The new executable uses alternating
result slots in both modes. “Barrier” retains a team-wide wait after
publication. “Handoff” removes it. Both still synchronize dispatch,
encode one image at a time and return one contiguous PNG.

| Run | Rounds | v0.1.0 | Lean | Barrier | Handoff | vs v0.1.0 |
|---|---:|---:|---:|---:|---:|---:|
| [A](placement-a.csv.gz) | 16 | 11.489 | 1.375 | 1.374 | 1.179 | 9.75× |
| [B](placement-b.csv.gz) | 16 | 11.920 | 1.272 | 1.442 | 1.250 | 9.53× |
| [C](handoff-c.csv.gz) | 30 | 16.173 | 6.283 | 5.858 | 5.629 | 2.87× |
| [D](handoff-d.csv.gz) | 30 | 15.551 | 4.885 | 4.977 | 4.491 | 3.46× |
| [E](placement-e.csv.gz) | 16 | 15.910 | 5.829 | 5.974 | 5.133 | 3.10× |
| [F](placement-f.csv.gz) | 16 | 15.478 | 4.609 | 4.320 | 3.653 | 4.24× |

The range in the unchanged controls shows how much scheduling and host
load matter. In the first 32 placement rounds the unpinned handoff
reached 1.193 ms against 1.310 ms for Lean, or 9.74× over v0.1.0.
The separate 60-round comparison C–D dropped all pinned variants.
It measured 5.119 ms against 5.510 ms for Lean and 5.492 ms for
Barrier. Summed CPU times were close at 8.147, 8.201 and 8.169 ms
respectively. The wall time gains did not translate to similar savings
in CPU time.

## Placement changes the result

The shared Ryzen AI Max+ 395 exposes two groups of eight physical
cores on CPUs 0–15. Free allows all 16. Local assigns seven distinct
cores in one L3 group. Split alternates groups. For both pinned
layouts each CPU hosts the caller once per 16 rounds. Each reported
group pools individual calls before taking per-photo medians.

| Mode | A–B ms | E–F ms | All 64 ms | P95 ms | CPU ms | Max MiB |
|---|---:|---:|---:|---:|---:|---:|
| Lean free | 1.310 | 5.313 | 2.723 | 8.441 | 7.368 | 7.430 |
| Barrier free | 1.406 | 5.113 | 2.555 | 8.564 | 7.415 | 7.438 |
| Barrier local | 1.607 | 2.879 | 2.319 | 5.783 | 7.340 | 7.441 |
| Barrier split | 1.658 | 2.893 | 2.283 | 5.642 | 7.478 | 7.441 |
| Handoff free | 1.193 | 4.544 | 2.365 | 7.550 | 7.405 | 7.438 |
| Handoff local | 1.487 | 2.903 | 2.277 | 5.770 | 7.430 | 7.441 |
| Handoff split | 1.513 | 2.972 | 2.229 | 5.937 | 7.472 | 7.441 |

Pinning handoff workers within an L3 group raised latency by 24.6%
in A–B and lowered it by 36.1% in E–F. These trials change both
migration opportunities and cache placement. They cannot isolate a
cache effect or establish a load threshold for switching policies.

## Where workers wait

The [diagnostic run](handoff-trace.csv.gz) used a separate 16 rounds.
Each worker records elapsed time from dispatch release through filtering
and compression. After collecting all seven results, the caller measures
the time since each worker finished. Mean lag averages these seven
intervals. Last lag takes the minimum, which estimates the delay
between the final completion and collection. It includes timestamp
overhead. Earlier finishers can already be waiting at the next dispatch
during this interval.

| Mode | Mean work µs | Max work µs | Mean lag µs | Last lag µs | Assembly µs | Same slowest |
|---|---:|---:|---:|---:|---:|---:|
| Barrier free | 1,107.9 | 1,644.5 | 523.8 | 10.9 | 32.7 | 3/24 |
| Handoff free | 1,093.5 | 1,646.8 | 567.2 | 4.6 | 32.7 | 3/24 |
| Barrier local | 995.5 | 1,186.8 | 362.1 | 9.4 | 25.7 | 8/24 |
| Handoff local | 982.5 | 1,197.7 | 411.2 | 5.3 | 27.0 | 4/24 |
| Barrier split | 1,025.6 | 1,338.2 | 577.9 | 12.1 | 29.4 | 10/24 |
| Handoff split | 1,071.4 | 1,470.5 | 693.7 | 6.8 | 30.2 | 3/24 |

Each metric first summarizes one call, then averages per-photo medians.
Assembly includes diagnostic bookkeeping after collection. The measured
reduction in last lag is too small to explain the larger differences in
wall time on its own. A worker's measured time includes descheduling.
For each photo we also compared the slowest lane by median work over
the first eight rounds with the slowest over the last eight. Ties count
as no match. With free placement only three photos repeated the same
slowest lane. The experiment keeps the row boundaries fixed.

## Mixed frames and PNG bytes

The [transition data](handoff-transitions.csv.gz) cover eight rotating
trials of the [lean study sequences](lean.md#peak-process-rss-in-kib).
In this eight-round test the local layout uses the first L3 group.
Only the 16-round placement sweeps rotate through both groups in full.
The free handoff reached 8,120 KiB on Mixed, compared with 8,108 KiB
for Lean. The largest observed peak across every layout was also
8,120 KiB. The margin is specific to these inputs and the host.

Handoff was slower on Mixed at 1.273 ms against 1.136 ms for Lean,
and faster on pure noise at 0.667 ms against 0.817 ms. This metric
excludes the first frame and averages medians per position. All
variants matched the [fixed PNG hashes](lanes-sizes.csv) on the
52-image corpus. All 24 Kodak images stayed within 1% of v0.1.0 in
size. One wallpaper still exceeded that limit.

## Reproduction and scope

See the [build commands and protocol](../stripes/README.md#worker-placement-and-result-handoff).
Kodak timing follows the [workspace method](workspace.md#measurement-and-reproduction)
with seven persistent workers including the caller. It includes routing,
dispatch, in-place Paeth, compression, retries, checksums, collection
and contiguous assembly. Initial CPU placement, input and output I/O,
and acquiring the worker's empty slot before dispatch are outside the
timer. CPU time sums Linux scheduled time. Peak RSS includes priming.
The diagnostic timestamps are disabled in the main comparisons.
Rattle checks the DEFLATE contracts and filter bounds. The new slot
protocol is tested for output order and completion.

```sh
python3 bench/stripes/team_report.py bench/results/placement-{a,b}.csv.gz
python3 bench/stripes/team_report.py bench/results/placement-{e,f}.csv.gz
python3 bench/stripes/team_report.py bench/results/placement-{a,b,e,f}.csv.gz
python3 bench/stripes/team_report.py bench/results/handoff-{c,d}.csv.gz
python3 bench/stripes/handoff_study.py --report bench/results/handoff-trace.csv.gz
python3 bench/stripes/workspace_study.py --handoff --timed --report bench/results/handoff-transitions.csv.gz
```
