# Sharing work with a flat first stripe

**One of ten matched sweeps reached both speed goals.** In that
24-round sweep, Shift 8 averaged 0.743 ms per Kodak encode, 14.41×
over warmed v0.1.0 and 8.17× over current serial. All 24 images
individually cleared 12×. Narrow already reached 14.29× in the
same sweep, with one image below 12×. The next three sweeps missed
both targets.

Across all 240 rounds under varying load, Shift 12 was fastest at
2.221 ms (6.63× over v0.1.0) versus Narrow's 2.372 ms (6.20×).
It reduced wall time in 14 of 20 paired 12-round rotations with a
median change of −1.92%. Its P95 increased from 8.514 to 8.842 ms,
and scheduled CPU time increased from 7.318 to 7.331 ms. These
tradeoffs and the small number of affected inputs support keeping
the policy experimental.

## Why change the first two cuts?

The [previous experiment](probes.md) left one Kodak image below
12× on a lightly loaded machine. On `kodim20`, the first worker
processed a nearly flat band much faster than the next two workers.
In a fresh [24-round precheck](shift-base.csv.gz), the existing
Narrow encoder reached **13.68×** over warmed v0.1.0 and **7.79×**
over the current serial library. It again cleared 12× on 23 of 24
photos. Its `kodim20` time was 819.4 µs, or 11.90×. The precheck
predates the change and uses the earlier match probe comparison.

We kept the eight-worker Narrow encoder and let the first stripe
take rows from the next two when the sampled vertical differences
indicate the same pattern. Only `kodim20` changed among the 52
tuning images. The sizes below include the entire PNG.

| Build | First three stripe heights on kodim20 | Bytes | Peak RSS KiB |
|---|---|---:|---:|
| Narrow | 64 / 64 / 64 | 509,748 | 8,128 |
| Shift 8 | 72 / 60 / 60 | 509,645 | 8,152 |
| Shift 12 | 76 / 58 / 58 | 509,619 | 8,164 |
| Shift 16 | 80 / 56 / 56 | 509,615 | 8,180 |

## Memory and output checks

Peak RSS is the maximum over [trial one](shift-sizes.csv.gz),
[two](shift-sizes2.csv.gz) and [three](shift-sizes3.csv.gz). Each
trial includes 317 frame positions per build, with noise, mixed
inputs, portrait stress and repeated transitions. All four builds
kept all 52 tuning images within 1% growth over v0.1.0. Aggregate
growth rounded to −0.036% for each. The closest memory result left
just 12 KiB under 8 MiB. These are measurements for the tested
sequences. Peak memory can vary on other inputs.

The [initial pilot](shift-initial.csv.gz) allocated each output
based on actual stripe height. Shift 16 peaked at 8,352 KiB in the
reverse transition sequence. [Reserving a consistent output capacity
per worker](shift-held.csv.gz) lowered that to 8,196 KiB. Finally,
we reused the space freed at the beginning of the second worker's
buffer for rows borrowed from the third. Only the first input buffer
now needs extra capacity. The output hashes matched across all five
allocation trials at every corresponding frame and shift limit.

To exercise more than one transfer case, we [repeated scanlines](shift-repeated.csv.gz)
in each of the 52 source images. The first row fills the first
stripe. Every fourth row in the next two stripes is repeated four
times. The remaining five stripes are unchanged. These are related
stress inputs. The test independently predicts cuts from raw pixels,
checks the heights from decompressed IDATs, compares serial and
parallel stripe encodings, and decodes pixels with Rust png.

All three policies moved cuts on 35 of the 52 derived frames. Narrow
and each shift budget kept 49 of 52 within 1% growth. All four missed
the same three cases, `picsum-111`, `picsum-116` and `1-synth-scape`.
The worst growth was +1.166%. Total growth moved from −0.043% for
Narrow to −0.015%, −0.012% and −0.014% respectively for 8, 12 and 16.

## Timings across ten shuffles

Each run rotated the warmed v0.1.0 and current serial encoders,
Narrow, and three shift budgets in forward and reverse order.
We encoded all 24 Kodak photos for 24 rounds per seed. Each cell
shows speed over warmed v0.1.0 and, in parentheses, the number of
photos that both reached 12× and stayed within 1% size growth.
Ratios use the mean of per-photo medians. The pooled row takes
medians over all 240 rounds before averaging.

We used a shared Ryzen AI Max+ 395 on CPUs 0–15 without individual
thread pinning. The first two runs overlapped local proof checks.
Runs 8202–8204 followed the builds and tests. We started 8205–8207
after observing a lighter interval, then ran 8208–8209 to check
repeatability. System load continued to vary during those runs.
The seeds change photo order, and each run has a different timing
window.

| Seed | Narrow | Shift 8 | Shift 12 | Shift 16 |
|---|---:|---:|---:|---:|
| [8200](shift-8200.csv.gz) | 2.69× (0) | 2.56× (0) | 2.63× (0) | 2.59× (0) |
| [8201](shift-8201.csv.gz) | 3.19× (0) | 3.26× (0) | 3.91× (0) | 3.81× (0) |
| [8202](shift-8202.csv.gz) | 4.43× (0) | 4.50× (0) | 4.19× (0) | 4.17× (0) |
| [8203](shift-8203.csv.gz) | 9.01× (2) | 10.05× (6) | 8.83× (1) | 9.45× (4) |
| [8204](shift-8204.csv.gz) | 8.16× (0) | 7.39× (0) | 7.97× (0) | 6.95× (0) |
| [8205](shift-8205.csv.gz) | 5.98× (0) | 5.22× (0) | 6.77× (0) | 6.54× (0) |
| [8206](shift-8206.csv.gz) | 14.29× (23) | 14.41× (24) | 14.24× (24) | 14.37× (24) |
| [8207](shift-8207.csv.gz) | 11.69× (12) | 11.68× (8) | 11.67× (11) | 11.34× (5) |
| [8208](shift-8208.csv.gz) | 9.38× (1) | 9.41× (1) | 9.54× (4) | 9.59× (1) |
| [8209](shift-8209.csv.gz) | 3.17× (0) | 3.03× (0) | 3.24× (0) | 3.02× (0) |
| All 240 rounds | 6.20× (0) | 6.21× (0) | 6.63× (0) | 6.32× (0) |

In run 8206, the 8-row policy reduced `kodim20` from 817.0 to
782.9 µs (11.87× to 12.39×). Moving 12 or 16 rows reduced it
further to 763.8 and 754.8 µs. The fastest overall build that
run, Shift 8, took 0.743 ms against 0.749 ms for Narrow. This
small difference is specific to that timing window.

Separate 16-round diagnostic runs measured each worker's elapsed
time. On `kodim20`, the first three medians for [Narrow](shift-rank-narrow.csv.gz)
were 413, 790 and 855 µs. With [8 rows](shift-rank-8.csv.gz)
they became 470, 697 and 719 µs. With [12 rows](shift-rank-12.csv.gz)
they reached 580, 698 and 718 µs. The [16-row run](shift-rank-16.csv.gz)
had higher overall CPU time and took 638, 913 and 891 µs on those
stripes. The traces show how work moves. Each was taken separately
under changing load, so we use the interleaved sweeps for speed
comparisons.

## Reproduction

See the [build and collection instructions](../stripes/README.md#shifting-the-first-two-stripe-boundaries).
The [initial allocation trial](shift-initial.csv.gz) is a pilot
snapshot. Commit `ee83bed` contains the intermediate reservation
strategy and `51a102b` adds the in-place slide. To replay the archived
reports in Bash, run

```sh
python3 bench/stripes/team_report.py bench/results/shift-base.csv.gz
python3 bench/stripes/team_report.py bench/results/shift-820{0..9}.csv.gz
python3 bench/stripes/cost_study.py --shifts --windows bench/results/shift-820{0..9}.csv.gz
for keys in '8200 8201' '8202 8203 8204' '8205 8206 8207' '8208 8209'; do
    files=()
    for k in $keys; do files+=("bench/results/shift-$k.csv.gz"); done
    python3 bench/stripes/team_report.py "${files[@]}"
    python3 bench/stripes/cost_study.py --shifts --windows "${files[@]}"
done
for file in bench/results/shift-{initial,held,sizes,sizes2,sizes3}.csv.gz; do
    python3 bench/stripes/index_study.py --shifts --report "$file"
done
python3 bench/stripes/shift_study.py --report bench/results/shift-repeated.csv.gz
for file in bench/results/shift-rank-*.csv.gz; do
    python3 bench/stripes/rank_study.py --image kodim20 --report "$file"
done
```
