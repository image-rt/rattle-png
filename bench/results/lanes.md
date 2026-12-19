# Does moving stripe boundaries help?

**Fixed cuts with a smaller output buffer and a noise check** give the
most memory headroom in this experiment. On 24 Kodak images the two
runs reached 10.99× and 10.29× over warmed v0.1.0. Peak RSS fell by
168 KiB to **7.816 MiB** with identical PNG bytes to the [4 KiB history
encoder](history.md).

Moving cuts gave mixed results. Selective shifts reduced pooled P95
from 3.882 to **3.099 ms** compared with the fixed schedule using the
same noise check. Average times differed by only 0.004 ms. The ranking
changed across runs and CPU contention was substantial. The experiment
does not establish a reliable throughput gain from moving rows.

## Two paired runs with the noise check

Each run used seven persistent workers, in-place filtering, a 4 KiB
history and the majority match-key rule. The original control always
allocates the full output bound. The three guarded variants try a
smaller buffer on likely compressible stripes. The data also include
the same three schedules without the check.

| Variant | [24 rounds A](guard-a.csv.gz) ms | [24 rounds B](guard-b.csv.gz) ms | Pooled ms | vs v0.1.0 | P95 ms | Max MiB |
|---|---:|---:|---:|---:|---:|---:|
| v0.1.0 | 11.125 | 12.172 | 11.494 | 1.00× | 15.701 | 6.000 |
| Current library | 6.353 | 7.557 | 6.757 | 1.70× | 10.974 | 6.000 |
| Original control | 0.976 | 1.253 | 1.122 | 10.25× | 3.985 | 7.980 |
| Guarded fixed | 1.012 | 1.182 | 1.125 | 10.22× | 3.882 | 7.816 |
| Guarded eager | 0.992 | 1.222 | 1.109 | 10.37× | 3.315 | 7.996 |
| Guarded selective | 0.975 | 1.218 | 1.121 | 10.25× | 3.099 | 7.965 |

The guarded selective P95 was lower than guarded fixed in both runs
(2.436 vs 2.814 ms and 3.896 vs 5.149 ms). The pooled reduction was
20.2%. Eager shifts had the lowest pooled mean but only **4 KiB**
of measured headroom below 8 MiB. In run B, eager reached 9.96× and
selective reached 9.99×. The fixed variant had 188 KiB of headroom.

## Initial runs without the check

The initial comparison used smaller output buffers on every seeded
stripe. Each schedule led one of the three runs. The variation in the
unchanged control illustrates the sensitivity of parallel latency to
other work on the host. We kept these observations separate from the
later runs, which pair additional binaries.

| Run | v0.1.0 ms | Original control ms | Fixed ms | Eager ms | Selective ms |
|---|---:|---:|---:|---:|---:|
| [20 rounds](lanes-a.csv.gz) | 13.630 | 1.365 | 1.353 | 1.611 | 1.554 |
| [30 rounds](lanes-b.csv.gz) | 14.885 | 3.557 | 3.298 | 2.842 | 3.136 |
| [24 rounds](lanes-c.csv.gz) | 16.152 | 6.161 | 6.478 | 6.387 | 6.099 |
| Pooled 74 | 15.127 | 3.839 | 3.687 | 3.602 | 3.564 |

## Where the time went

The [planner](../stripes/lanes/plan.rt) estimates the work of each
initial stripe from sparse vertical differences. Eager scheduling
moves cuts whenever adjacent cost estimates differ. Selective scheduling
requires a gap of at least 16 points. Both limit movement to four rows
on landscape Kodak frames and six on portrait frames.

We separately timed the caller's preparation step and each worker's
filtering and compression after dispatch. Each [diagnostic run](workers-a.csv.gz)
used 24 rounds. For each image, we computed the median elapsed time of
each worker, then subtracted the mean of the seven medians from their
maximum. The table averages those gaps across Kodak. Wall time includes
descheduling. This gap estimates uneven work and scheduling delays,
so it cannot be read as time that an ideal splitter would save.

| Policy | A setup µs | A gap µs | [B setup µs](workers-b.csv.gz) | B gap µs | B total µs |
|---|---:|---:|---:|---:|---:|
| Fixed | 5.1 | 676.6 | 3.2 | 69.5 | 1,035.4 |
| Eager | 17.0 | 551.9 | 8.0 | 66.9 | 1,033.7 |
| Selective | 16.8 | 554.1 | 8.3 | 58.4 | 1,041.9 |

On `kodim20`, selective scheduling changed the first four stripe heights
from 73 each to 77, 69, 69 and 77. In diagnostic B its worker gap fell
from 169.4 to 121.3 µs and total latency fell from 1,080.1 to 1,000.6 µs.
In diagnostic A the gap also fell, but total latency rose from 4,740.1
to 5,296.0 µs. This is why we time the full call.

## Incompressible inputs

A seeded fragment that exceeds the short destination has to be encoded
again. The [first noise test](retry.csv.gz) exposed the cost. The
[guarded comparison](guard-noise.csv.gz) added a check for a low
frequency of small residuals before choosing the buffer size. Both used
24 rounds of one priming frame plus four timed 768 × 512 RGB8 random
frames, with the same pixels and exact PNG bytes across drivers.

| Guarded comparison | Median ms | Max MiB |
|---|---:|---:|
| Original control | 0.559 | 8.305 |
| Short buffer | 0.772 | 9.480 |
| Short buffer with noise check | 0.523 | 8.285 |

**All three exceeded 8 MiB on noise.** A misleading sample can still
cause a retry. A [regression test](../stripes/test_lanes.py) constructs
such an image and checks the resulting bytes against the full control.

## File sizes and methodology

The [52-image table](lanes-sizes.csv) includes each cut, input hash
and PNG digest. All 156 schedule and image pairs produced identical PNG
bytes with the noise check enabled and disabled. Eager moved boundaries on 18 of 24 Kodak photos,
selective on two. All schedules passed the 1% per-file limit on all
24 Kodak images, all twelve additional photos and 15 of 16 wallpapers
from the [history study](history.md). These are reused datasets.
The largest Kodak increase was 0.770% with fixed or selective cuts
and 0.765% with eager cuts. The miss on `1-black-moon` was 1.384%
with fixed or selective cuts and 1.374% with eager cuts.

The shared AMD Ryzen AI Max+ 395 ran all timing sweeps on CPUs 0–15.
As in the [in-place study](inplace.md), the timer includes planning,
boundary movement, synchronization, retries, encoding and output
assembly. Frame input, output I/O and validation are outside the timer.
Peak RSS is the largest sampled process VmHWM including priming. For
each encoder we pool raw measurements within a study, take the median
per photo and average those 24 medians. P95 uses all timed calls.

[Build, proof scope and reproduction steps](../stripes/README.md#bounded-row-transfers)
cover both binaries. To recompute results from the archives run

```sh
python3 bench/stripes/team_report.py bench/results/lanes-{a,b,c}.csv.gz
python3 bench/stripes/team_report.py bench/results/guard-{a,b}.csv.gz
python3 bench/stripes/lane_report.py bench/results/workers-a.csv.gz bench/results/retry.csv.gz
python3 bench/stripes/lane_report.py bench/results/workers-b.csv.gz bench/results/guard-noise.csv.gz
```
