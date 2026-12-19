# Recovering file size after skipping shorter matches

**Rebate matched Shift 8 on which files stayed within 1% of v0.1.0
across all 208 inputs.** Its mean encode time gave a 12.46× speedup
over warmed v0.1.0, compared with 12.37× for Shift 8.
The 0.75% reduction in mean elapsed time came with a 4.9% increase
in pooled P95. Whole4 was consistently faster but still exceeded
the size limit on five originals. Keep Shift 8 as the control.
All parallel paths here are experiments. The CLI and public library
remain serial.

## Two batches of four sweeps

We measured 192 rounds across 24 Kodak photos on the same Linux
host, or 4,608 timed frames per build. Each parallel build used eight
workers with two tasks sharing four cores. We pooled observations
before taking each photo's median, then averaged those medians.
CPU time sums scheduled time across tasks. P95 uses the nearest
rank across individual elapsed times. Speedups divide the warmed
v0.1.0 mean by the corresponding build's mean.

| Build | Mean ms | CPU ms | P95 ms | vs v0.1.0 | Kodak within 1% and ≥13× |
|---|---:|---:|---:|---:|---:|
| v0.1.0 | 11.071 | 11.020 | 14.500 | 1.00× | 0 |
| Current serial | 6.291 | 6.263 | 9.099 | 1.76× | 0 |
| Shift 8 | 0.895 | 5.495 | 1.764 | 12.37× | 1 |
| Whole4 | 0.833 | 5.145 | 1.659 | 13.30× | 18 |
| Shift4 | 0.899 | 5.489 | 1.828 | 12.32× | 2 |
| Rebate | 0.888 | 5.440 | 1.851 | 12.46× | 2 |

The first batch used seeds [8240](recovery-8240.csv.gz),
[8241](recovery-8241.csv.gz), [8242](recovery-8242.csv.gz)
and [8243](recovery-8243.csv.gz). We repeated the experiment
after the isolated builds and tests with [8246](recovery-8246.csv.gz),
[8247](recovery-8247.csv.gz), [8248](recovery-8248.csv.gz)
and [8249](recovery-8249.csv.gz). Each entry below gives mean
elapsed time and P95 in ms.

| Batch | Shift 8 | Whole4 | Shift4 | Rebate |
|---|---:|---:|---:|---:|
| First | 0.889 / 2.090 | 0.826 / 1.958 | 0.894 / 2.260 | 0.878 / 2.141 |
| Repeat | 0.902 / 1.342 | 0.844 / 1.247 | 0.909 / 1.314 | 0.902 / 1.362 |

Rebate ranged from 11.60× to 14.09× across the eight sweeps.
It exceeded 13× twice, on the same two sweeps as Shift 8.
Across 16 paired 12-round rotations, Rebate beat Shift 8 on
mean time in 10, CPU time in 10 and P95 in nine. The median
changes were −0.64%, −1.24% and −1.73%. One rotation saw a
25.83% increase in mean time. Whole4 won all 16 rotations on
mean and CPU time with median changes of −6.93% and −6.65%.

## Where did compression improve?

[Whole4](shortening.md) drops the one-byte-shorter alternative
at ordinary wide planner steps and tests four cover flags at once.
Shift4 isolates the grouped checks and preserved every Shift 8 PNG.
Rebate uses Shift4 unless a stripe's capped mean absolute residual
is below 3.5 and fewer than half the samples are zero. On qualifying
stripes it skips the shorter candidate and reduces the estimated
distance price by a quarter bit. Quarter applies those changes to
every stripe. We also replayed the selection with ordinary prices
by combining Shift 8 and Whole4 IDAT chunks offline.

The [comparison](recovery-choices.csv.gz) counts files at most 1%
larger than v0.1.0 for each input. We used the first three sets to
tune the rule. Horizontal mirrors were added afterwards. All four
sets share the same underlying 52 images.

| Set | Selected stripes | Shift 8 | Whole4 | Quarter | Replay without discount | Rebate | Rebate worst growth |
|---|---:|---:|---:|---:|---:|---:|---:|
| Originals | 135/416 | 52 | 47 | 48 | 52 | 52 | +0.996% |
| Vertical flips | 138/416 | 50 | 49 | 49 | 49 | 50 | +1.091% |
| Repeated rows | 67/416 | 49 | 47 | 46 | 49 | 49 | +1.166% |
| Horizontal mirrors | 138/416 | 50 | 47 | 47 | 50 | 50 | +1.146% |

Selection alone brought all originals within the limit. Discounting
reduced flipped `picsum-129` from 427,221 to 426,957 bytes against
422,796 bytes for v0.1.0. It increased aggregate bytes in every
set compared with the replay. On the originals, Rebate used
33,596,874 bytes, 7,809 more than Shift 8 and 4,287 fewer than v0.1.0.

We recomputed the selection independently from Shift 8 filtered
bytes. All 1,664 Rebate stripe IDATs including CRCs matched the
chosen Shift 8 or Quarter chunk. Rust png recovered the original
pixels from each output including the offline replay. Rattle checked
the selector's prefix-class implication and rejected a mutation
raising the threshold to 5.5. File sizes and runtime remain empirical.

## CPU and memory

Median per-photo CPU changes against Shift 8 were +0.56% for
seven photos with no discounted stripes, −1.37% for eleven with
one to four and −2.65% for six with five to eight. Content differs
between groups. The [hardware counters](recovery-hw.csv.gz) also
show why fewer branches alone give little evidence for a speedup.

| Build | Instructions M | Cycles M | Branches M | Branch misses |
|---|---:|---:|---:|---:|
| Shift 8 | 87.965 | 25.586 | 5.173 | 76,450 |
| Whole4 | 81.300 | 24.181 | 4.312 | 77,107 |
| Shift4 | 87.096 | 25.343 | 4.301 | 75,837 |
| Rebate | 86.423 | 25.807 | 4.288 | 75,398 |

These are medians per frame from eight processes per build. Each
process encoded the 18 landscape photos six times. Grouped user-mode
events include startup and I/O. All tasks inherited CPUs 0–15.

The [mixed sequences](recovery-sizes.csv.gz) covered 317 positions per
build. Process high-water marks reached 8,148 KiB for Rebate and
Shift4 and 8,152 KiB for Shift 8 and Whole4. The 44 KiB of headroom
for Rebate under 8 MiB applies only to these measurements.

## Replay the archived measurements

See the [build and measurement instructions](../stripes/README.md#keeping-the-shorter-candidate-on-selected-stripes)
for the controls and inputs. From the repository root run

```sh
sweeps=(bench/results/recovery-824*.csv.gz)
python3 bench/stripes/team_report.py "${sweeps[@]}"
python3 bench/stripes/cost_study.py --recovery --windows "${sweeps[@]}"
python3 bench/stripes/cost_study.py --recovery --report bench/results/recovery-hw.csv.gz
python3 bench/stripes/index_study.py --recovery --report bench/results/recovery-sizes.csv.gz
python3 bench/stripes/shortening_study.py --recovery \
    --report bench/results/recovery-choices.csv.gz --timings "${sweeps[@]}"
```
