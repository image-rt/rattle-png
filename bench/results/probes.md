# Smaller checks for DEFLATE matches

**Narrow reached 12.55× over warmed v0.1.0 and 7.11× over current
serial in 72 lower-load rounds.** The [Stable](stable.md) control
also cleared 12× in aggregate. All variants produced identical PNGs.
The change to match validation saved 0.8% in pooled wall time versus
Stable and increased P95 latency. We keep it experimental.

## Follow-up after local builds and tests finished

We ran three additional 24-round sweeps on the same shared machine
as load fell. All six builds rotated on CPUs 0–15. Each sweep
shuffled 24 Kodak images with a different seed. We kept the earlier
96 rounds under contention separate. Speeds compare the mean of
per-photo median latencies against warmed v0.1.0 in the same run.

| Seed | Stable | Narrow | Narrow wall ms | Narrow images ≥12× |
|---|---:|---:|---:|---:|
| [8196](probes-after-8196.csv.gz) | 11.98669× | 12.00106× | 0.930 | 13 |
| [8197](probes-after-8197.csv.gz) | 12.11638× | 12.46069× | 0.889 | 21 |
| [8198](probes-after-8198.csv.gz) | 12.92440× | 12.81835× | 0.854 | 23 |

Pooling the 72 rounds before taking medians gave the following results.

| Build | Wall ms | P95 ms | CPU ms | vs v0.1.0 | vs current |
|---|---:|---:|---:|---:|---:|
| v0.1.0 | 11.047 | 14.243 | 11.008 | 1.00× | — |
| Current serial | 6.256 | 8.301 | 6.230 | 1.77× | 1.00× |
| Stable | 0.887 | 1.610 | 5.406 | 12.45× | 7.05× |
| Narrow | 0.880 | 1.781 | 5.397 | 12.55× | 7.11× |
| Early | 0.891 | 1.758 | 5.388 | 12.40× | 7.02× |
| Word | 0.893 | 1.803 | 5.400 | 12.37× | 7.00× |

Narrow used less CPU in five of six 12-round rotations. It reduced
wall time in three. The improvement from lighter host load was far
larger than the difference between implementations. Of 24 Kodak
images, 23 reached 12× with Narrow while staying within 1% growth.
Only `kodim20` fell short, at 10.72×.

## What limits the eight-worker encoder?

Under contention in a [16-round diagnostic](probes-rank.csv.gz), the slowest stripe
by median elapsed time stayed the same between halves on just 2 of
24 Kodak photos. We kept fixed cuts in all measured variants.

| Duration per image | Mean across workers | Maximum across workers | Gap |
|---|---:|---:|---:|
| Elapsed work | 3.659 ms | 5.970 ms | 2.311 ms |
| Scheduled CPU | 1.011 ms | 1.131 ms | 0.120 ms |

For each call, we measured elapsed time for filtering and compression
by stripe. We also sampled per-thread scheduled runtime from Linux
`/proc` around the entire encode, including assembly. We summarized
the mean and maximum separately using each photo's median over all
calls, then averaged across photos. CPU ranks have no stripe identity.
The two intervals differ, so the gap difference cannot be attributed
entirely to scheduling. The shared host was heavily loaded.

After load dropped, separate 16-round diagnostics found a consistent
slowest stripe on 18 of 24 images with [Stable](probes-rank-after.csv.gz)
and 16 of 24 with [Narrow](probes-rank-narrow.csv.gz). On `kodim20`
Narrow's first stripe took a median 381 µs while the next two took
730 and 736 µs. Testing a bounded shift toward the first stripe
would require rechecking file sizes because moving cuts changes
the dictionary and match choices. These traces include instrumentation
and were collected separately from the speed comparisons.

An exploratory user-cycle profile of 144 landscape frames put 23.4%
of samples in the reverse cost loop and 23.0% in the two loops that
emit planned tokens. This experiment targets the latter pair.

## Identical bytes with different match checks

Stable normally enters the fast loop after 32 KiB of history are
available. Early checks each distance and allows earlier entry.
Word uses Early and reduces the fast loop's initial comparison from
32 to 8 bytes. Narrow retains Stable's start condition and reduces
the initial comparisons from 32 and 16 bytes to 8 in both loops.
Longer matches still need a full check.

[Stress sequences](probes-sizes.csv.gz) include 317 positions per
build across both Kodak shapes, extra photos, wallpapers, synthetic
inputs and repeated transitions. Peak RSS reached 8,128 KiB for
Stable, 8,136 for Narrow, 8,128 for Early and 8,124 for Word. Rust
png recovered the source pixels for every distinct input and output
pair. All four builds reproduced the Stable output hashes on all 52
tuning images, with −0.036% total growth and no image exceeding 1%
growth over v0.1.0. The memory readings apply to these sequences.

## Earlier timing under contention

Each 12-round rotation runs all six builds in all positions in both
directions. [A](probes-a.csv.gz), [B](probes-b.csv.gz),
[C](probes-c.csv.gz) and [D](probes-d.csv.gz) restarted the
photo shuffle with seed 8194. A [second 48-round run](probes-confirm.csv.gz)
used seed 8195 and continued the shuffle across four rotations.

| Build | First 48 wall ms | Second 48 wall ms | First 48 CPU ms | Second 48 CPU ms |
|---|---:|---:|---:|---:|
| Stable | 6.709 | 6.075 | 8.084 | 7.980 |
| Narrow | 6.641 | 5.874 | 8.035 | 7.907 |
| Early | 6.805 | 6.142 | 8.182 | 8.047 |
| Word | 6.438 | 6.251 | 8.087 | 7.998 |

Word's 4.0% wall-time advantage reversed in the second run. Narrow's
CPU savings ranged from 0.22% to 1.50% across rotations. Its wall
time ranged from 12.62% faster to 9.15% slower than Stable.

The following table uses the mean of per-photo medians across 96 rounds.
P95 uses all timed calls. CPU sums scheduled time across all threads.
We used CPUs 0–15 on a shared Ryzen AI Max+ 395 without individual
thread pinning. Concurrent work included proof checks. No low-load
measurement was available in this window.

| Build | Workers | Wall ms | P95 ms | CPU ms | vs v0.1.0 | vs current |
|---|---:|---:|---:|---:|---:|---:|
| v0.1.0 | 1 | 16.642 | 33.869 | 15.860 | 1.00× | — |
| Current serial | 1 | 10.246 | 20.093 | 9.889 | 1.62× | 1.00× |
| Stable | 8 | 6.348 | 10.336 | 8.035 | 2.62× | 1.61× |
| Narrow | 8 | 6.261 | 9.486 | 7.967 | 2.66× | 1.64× |
| Early | 8 | 6.454 | 9.910 | 8.117 | 2.58× | 1.59× |
| Word | 8 | 6.357 | 9.649 | 8.048 | 2.62× | 1.61× |

[Hardware events](probes-hw.csv.gz) are per-frame medians from eight
passes over 108 landscape frames. User-space counters cover process
startup, dispatch and output to the null device. Narrow saved about
one million instructions per frame, with more branch misses.

| Build | Instructions | Cycles | Branch misses |
|---|---:|---:|---:|
| Stable | 88,943,325 | 36,537,342 | 75,233 |
| Narrow | 87,935,799 | 35,989,037 | 83,828 |
| Early | 93,516,617 | 36,478,232 | 49,323 |
| Word | 92,605,856 | 36,397,438 | 57,456 |

## Reproduction

See [build steps and proof scope](../stripes/README.md#validating-planned-matches).
To reproduce the summaries from the archived observations, run

```sh
for name in rank rank-after rank-narrow; do
    python3 bench/stripes/rank_study.py --report bench/results/probes-"$name".csv.gz
done
python3 bench/stripes/team_report.py bench/results/probes-after-{8196,8197,8198}.csv.gz
python3 bench/stripes/cost_study.py --probes --windows bench/results/probes-after-{8196,8197,8198}.csv.gz
python3 bench/stripes/index_study.py --probes --report bench/results/probes-sizes.csv.gz
python3 bench/stripes/cost_study.py --probes --report bench/results/probes-hw.csv.gz
python3 bench/stripes/team_report.py bench/results/probes-{a,b,c,d,confirm}.csv.gz
python3 bench/stripes/cost_study.py --probes --windows bench/results/probes-{a,b,c,d,confirm}.csv.gz
```
