# One DEFLATE prefix per stripe

Eight workers kept **all 52 tuning images within 1% growth** over
v0.1.0 and peaked at **8,120 KiB** on the extended sequences. After
reversing the row order of every source, 50 of 52 met the same limit.
The 12× speed target remains open.

## File sizes and memory

The [previous build](layout.md) switched between a short prefix and
a sampled prefix as DEFLATE block prices changed. Stable chooses a
single prefix from each stripe's Paeth residuals. This lets the planner
keep the existing links when its price estimate changes.

The [sequence measurements](stable-sizes.csv.gz) cover 24 Kodak
photos, 12 extra photos, 16 wallpapers, and the same synthetic,
mixed and portrait sequences as the previous study. Peak RSS covers
the whole process. Growth compares summed PNG bytes on the 52 images
with the same inputs encoded by v0.1.0 at Paeth level 6.

| Build | Workers | Peak KiB | Growth | Files within 1% |
|---|---:|---:|---:|---:|
| Alternating | 8 | 8,128 | +0.068% | 50 |
| Stable | 7 | 7,596 | −0.076% | 50 |
| Stable | 8 | 8,120 | −0.036% | 52 |
| Stable | 9 | 8,736 | −0.014% | 49 |

The eight-worker build leaves 72 KiB below 8 MiB in these runs.
Its largest increase was 649,546 bytes versus 643,141 for
`1-black-moon` (+0.996%). Another 27 bytes would exceed the limit.
Growth on `picsum-129` fell from +1.178% to +0.719%.

We inspected all 52 images during tuning, including the previously
reserved wallpapers. To test sensitivity to prediction and stripe
boundaries, we then flipped each image vertically and re-encoded the
baseline. These are related inputs. On the flipped set, both builds
passed 50 of 52. Stable reduced the maximum growth from +1.733% to
+1.091% and total growth from −0.147% to −0.243%. The two Stable
exceptions were `picsum-111` and `1-black-moon`.

The [per-stripe checks](stable-keys.csv) compared all 832 IDATs
with three constant-prefix builds. All matched the predicted bytes
and Rust png recovered the source pixels. Prefixes of length 3, 4
and 5 occurred 153, 26 and 237 times on the original images, and
151, 25 and 240 times after flipping.

## Throughput under contention

[Run A](stable-a.csv.gz), [B](stable-b.csv.gz), [C](stable-c.csv.gz)
and [D](stable-d.csv.gz) each rotated six configurations in both
directions over 12 rounds. The shared Ryzen AI Max+ 395 was heavily
loaded during these trials, including concurrent proof checks.
We restricted the benchmark to CPUs 0–15 without pinning individual
workers. Compare the two eight-worker builds within these runs.
The earlier 11.18× measurement used a separate timing window.

The table averages each Kodak photo's median over 48 rounds. P95
uses all timed calls. CPU time sums scheduled time across threads.
Each warmed call produces a contiguous PNG in memory.

| Build | Workers | Wall ms | P95 ms | CPU ms | vs v0.1.0 | vs current |
|---|---:|---:|---:|---:|---:|---:|
| v0.1.0 | 1 | 16.525 | 36.610 | 15.774 | 1.00× | — |
| Current serial | 1 | 10.426 | 21.312 | 9.925 | 1.58× | 1.00× |
| Alternating | 8 | 7.657 | 13.085 | 8.252 | 2.16× | 1.36× |
| Stable | 7 | 7.149 | 12.073 | 8.018 | 2.31× | 1.46× |
| Stable | 8 | 6.963 | 12.828 | 8.049 | 2.37× | 1.50× |
| Stable | 9 | 7.610 | 15.164 | 8.241 | 2.17× | 1.37× |

Stable at eight workers reduced pooled wall time by 9.1% and CPU
time by 2.5% versus Alternating. It was faster in A–C and slower
in D (7.943 vs 7.059 ms). No Kodak photo met 12× across the pooled
rounds. This comparison leaves latency on an idle host unresolved.

Separate [hardware](stable-hw.csv.gz) and [cache](stable-cache.csv.gz)
passes took medians over eight runs of 108 landscape frames each.
User-space events include startup, synchronization and writing to
the null device.

| Per frame | Alternating 8 | Stable 8 |
|---|---:|---:|
| Instructions | 89,278,313 | 88,943,816 |
| Cycles | 36,242,085 | 35,628,897 |
| Branch misses | 81,396 | 74,973 |
| L1 data load misses | 2,546,356 | 2,480,132 |

## Reproduction

See [build, proofs and inputs](../stripes/README.md#one-prefix-per-stripe).
To replay the reports from the repository root, run

```sh
python3 bench/stripes/team_report.py bench/results/stable-{a,b,c,d}.csv.gz
python3 bench/stripes/index_study.py --tuning --report bench/results/stable-sizes.csv.gz
python3 bench/stripes/stable_study.py --report bench/results/stable-keys.csv
python3 bench/stripes/cost_study.py --tuning --report bench/results/stable-hw.csv.gz
python3 bench/stripes/cost_study.py --tuning --cache --report bench/results/stable-cache.csv.gz
```
