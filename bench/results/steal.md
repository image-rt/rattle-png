# Can another worker finish a late stripe?

**Keep the caller scan (Assist) as the next experimental candidate
alongside fixed Plain 8.** It lowered the arithmetic mean of all
timed calls in 15 of 20 matched rotations. When each worker had
two cores with SMT, Assist reduced mean latency by 4.91% and P99
by 11.60%. Peak RSS rose 5.08% in those timed processes.

An independent trace found few unstarted stripes on the normal
CPU sets. The new driver also changes the locks and how results
are collected. The experiment cannot attribute the gain solely
to work moving between workers.

## What a worker can take

[Plain 8](settle.md) assigns each worker a stripe and reserves its
output slot before dispatch. The [new driver](../stripes/lanes/steal.patch)
keeps the DEFLATE workspace, filtered input and result with the
stripe. Claiming an unstarted stripe requires its mutex. A worker
keeps that lock through publication. Nobody can split a running
DEFLATE stream or take it away from a preempted worker.

| Policy | After the start barrier |
|---|---|
| Plain 8 | Fixed assignment and the original two banks of result slots |
| Collect | Each worker tries its own stripe. The caller completes any pending stripes during ordered collection. |
| Assist | The caller also checks all stripes without waiting on busy ones before collecting. |
| Scan | Every worker tries its own stripe and continues around the table once. |

All three new policies use the same binary. In each, the caller
collects under one stripe lock at a time in PNG order. It may
block on an active worker. A completed stripe retains the frame
number even after the piece is taken, so a late scan cannot
recompress it. Each worker must reach the next start barrier before
any worker begins compressing the next frame.

## Matched results

We ran each [CPU placement](siblings.md) for 120 Kodak rounds
on the same shared Ryzen AI Max+ 395, with eight workers and
24 images. Each row covers 2,880 timed in-memory encodes. Typical
latency and CPU time average per-photo medians. CPU time sums
scheduled runtime across tasks. Mean is the arithmetic mean of
all calls. P95 and P99 are nearest ranks. Peak is maximum process
RSS. Both speedups use warmed v0.1.0 within the same placement
study. Compare policies within a table since system load changed.

### Two workers per four physical cores

| Policy | Typical ms | Mean ms | CPU ms | P95 ms | P99 ms | Peak KiB | Typical speedup | Mean speedup |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| v0.1.0 | 11.055 | 12.309 | 10.998 | 17.029 | 19.544 | 6,144 | 1.00× | 1.00× |
| Current serial | 6.329 | 7.241 | 6.291 | 10.523 | 12.147 | 6,144 | 1.75× | 1.70× |
| Plain 8 | 0.876 | 1.444 | 5.351 | 4.167 | 5.822 | 7,632 | 12.62× | 8.52× |
| Collect | 0.875 | 1.418 | 5.339 | 4.053 | 5.452 | 7,900 | 12.64× | 8.68× |
| Assist | 0.865 | 1.390 | 5.305 | 4.023 | 5.787 | 7,964 | 12.78× | 8.86× |
| Scan | 0.874 | 1.416 | 5.320 | 4.119 | 5.667 | 9,580 | 12.65× | 8.69× |

Assist reduced typical latency by 1.24%, all-call mean by 3.77%
and CPU time by 0.86% against Plain 8. Collect had the lowest P99.
The P95 of the largest task queue delay per call fell from
2.911 ms for Plain 8 to 2.735 ms for Assist.

### One worker per pair of physical cores with SMT

| Policy | Typical ms | Mean ms | CPU ms | P95 ms | P99 ms | Peak KiB | Typical speedup | Mean speedup |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| v0.1.0 | 11.247 | 12.112 | 11.155 | 15.996 | 17.259 | 6,144 | 1.00× | 1.00× |
| Current serial | 6.495 | 7.201 | 6.447 | 10.110 | 10.835 | 6,144 | 1.73× | 1.68× |
| Plain 8 | 0.933 | 1.176 | 5.937 | 2.716 | 4.080 | 7,632 | 12.05× | 10.30× |
| Collect | 0.934 | 1.139 | 5.967 | 2.625 | 3.559 | 7,896 | 12.05× | 10.64× |
| Assist | 0.933 | 1.118 | 5.906 | 2.457 | 3.607 | 8,020 | 12.05× | 10.83× |
| Scan | 0.935 | 1.122 | 5.942 | 2.457 | 3.447 | 9,012 | 12.03× | 10.80× |

Typical latency for Assist changed by only −0.03%. The improvement
came mainly from slower frames. Calls over 4 ms fell from 30 to
17. Scan brought that number down to 14 with a higher memory peak.
Relative to Collect, Assist cut the all-call mean by 1.82% here
and 1.98% in the four-core study.

## How consistent were the gains?

Each sweep rotates all six builds in both directions twice.
Each 12-round rotation compares each policy to Plain 8 over the
same images and orders. These counts show how often Assist won.

| CPU set | Typical | Mean | CPU | P95 | P99 |
|---|---:|---:|---:|---:|---:|
| Four cores | 9/10 | 7/10 | 7/10 | 7/10 | 6/10 |
| Two cores + SMT | 6/10 | 8/10 | 7/10 | 8/10 | 9/10 |

We ran the first three sweeps per placement and then two more to
check sensitivity to load. Removing any one sweep still leaves
Assist ahead on all-call mean by 2.63–5.12% with four-core sets
and 1.86–6.39% with SMT pairs. The table shows typical speedups
within each 24-round sweep in execution order.

| Seed | CPU set | Plain 8 | Collect | Assist | Scan |
|---|---|---:|---:|---:|---:|
| [8450](steal-8450.csv.gz) | Four cores | 4.86× | 4.88× | 5.08× | 4.82× |
| [8460](steal-8460.csv.gz) | Two + SMT | 8.72× | 9.60× | 9.96× | 9.43× |
| [8461](steal-8461.csv.gz) | Two + SMT | 11.91× | 11.94× | 11.96× | 11.99× |
| [8451](steal-8451.csv.gz) | Four cores | 12.27× | 12.18× | 12.35× | 12.12× |
| [8452](steal-8452.csv.gz) | Four cores | 12.69× | 12.71× | 12.74× | 12.79× |
| [8462](steal-8462.csv.gz) | Two + SMT | 11.91× | 11.95× | 11.87× | 11.84× |
| [8463](steal-8463.csv.gz) | Two + SMT | 12.17× | 12.12× | 12.19× | 12.08× |
| [8453](steal-8453.csv.gz) | Four cores | 14.93× | 15.11× | 14.88× | 15.17× |
| [8454](steal-8454.csv.gz) | Four cores | 14.37× | 14.53× | 15.23× | 14.54× |
| [8464](steal-8464.csv.gz) | Two + SMT | 13.18× | 13.37× | 13.33× | 13.44× |

The best sweep, 8454, reached 15.23× with Assist at 0.703 ms.
Plain 8 reached 14.37× in the same sweep. Assist averaged 0.756 ms
over all calls there, or 14.33×. Neither placement sustained 13×
across its five sweeps.

## Who actually changed stripes?

The [owner trace](steal-owners.csv.gz) ran separately from timing.
Each of eight rounds recorded the logical owner of every stripe
for every image. Timing calls did not emit owner IDs. A second
[stress trace](steal-limited.csv.gz) put all eight workers on
CPUs 0 and 1. Every entry below covers 192 frames, or 1,536
stripes, per policy. Each cell gives frames with at least one
transfer followed by the number of stripes transferred.

| CPU set | Collect | Assist | Scan |
|---|---:|---:|---:|
| Four cores | 0 / 0 | 3 / 3 | 5 / 7 |
| Two cores + SMT | 0 / 0 | 0 / 0 | 1 / 1 |
| Two CPUs total | 18 / 18 | 36 / 37 | 192 / 791 |

The normal traces saw 11 transfers on nine frames. The stress
run confirmed that Scan can handle delayed starts. One worker
completed up to four stripes in a frame. The traces have their
own instrumentation and scheduling conditions, so their transfer
rates cannot be applied directly to the timing sweeps.

## Memory and output

The median process peak in the timing sweeps stayed within
20 KiB of Plain 8 for all policies. Maxima varied more.
In the separate [317-position sequence test](steal-sizes.csv.gz),
peak RSS was 8,144 KiB for Plain 8, 8,908 for Collect, 9,228 for
Assist and 11,980 for Scan. Scan's maximum came from the reverse
sequence. These measurements do not isolate allocator behavior.

All four policies matched the previous [mixed sequence digests](reuse-sizes.csv.gz)
and the 208 archived original and transformed [Shift 8 outputs](recovery-choices.csv.gz).
The harness checked Paeth residuals and decoded reference PNGs
with Rust png. All 23,040 timed parallel PNGs matched the archived
input hashes, output hashes and lengths. Aggregate size over the
52 originals fell 0.036% relative to v0.1.0. Each was within 1%.

## Verification limits

Rattle checked the scan index formula and bound and rejected
a mutant that starts one stripe too far ahead. The separate
[Z3 model](../stripes/lanes/steal.py) checks distinct probe
indices and a single stripe's publication and collection for up
to 16 workers. It assumes the mutex serializes successful probes,
the caller collects once, and a barrier separates generations.
Clearing the completion marker on collection or allowing a stale
generation produces a counterexample. This is a safety check under
those assumptions. It does not prove barrier progress or the
entire threaded implementation.

[Tests](../stripes/test_steal.py) force all stripes onto the caller,
vary requested team sizes from one to sixteen, exercise shifted
boundaries, retries and buffer reuse, and reject impossible owner
records. The public library and CLI remain serial.

## Replay

See the [measurement commands](../stripes/README.md#taking-over-unstarted-stripes).
To replay the archived results from the repository root, run

```sh
for prefix in 845 846; do
    mode=--steal
    if (( prefix == 846 )); then mode=--steal-smt; fi
    files=(bench/results/steal-"$prefix"*.csv.gz)
    python3 bench/stripes/team_report.py "${files[@]}"
    python3 bench/stripes/cost_study.py "$mode" --windows "${files[@]}"
done
python3 bench/stripes/index_study.py --steal --report bench/results/steal-sizes.csv.gz
python3 bench/stripes/steal_study.py --report bench/results/steal-owners.csv.gz
python3 bench/stripes/steal_study.py --limited --report bench/results/steal-limited.csv.gz
```
