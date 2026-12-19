# Sharing storage between Paeth and DEFLATE

On 24 Kodak photos, seven persistent workers with in-place filtering
and 20,480 tokens per worker averaged **1.105 ms** per encode. That is
**10.43×** the speed of warmed v0.1.0 and **5.97×** the current library.
The maximum observed process peak was **7.918 MiB**. All 24 files stayed
within 1% of their individual v0.1.0 sizes.

The pooled result met all three targets. Speed varied across runs and
the size limit failed on three of twelve additional photos. This is an
AVX-512 benchmark with writable, segmented input. The library and CLI
still use the single-threaded encoder.

## Repeatability

| Rounds | v0.1.0 | In-place | Speedup | In-place P95 | Max RSS | Photos ≥10× |
|---|---:|---:|---:|---:|---:|---:|
| [20](inplace-a.csv.gz) | 11.772 ms | 1.203 ms | 9.79× | 7.243 ms | 7.918 MiB | 11/24 |
| [30](inplace-b.csv.gz) | 11.459 ms | 1.082 ms | 10.59× | 2.218 ms | 7.914 MiB | 23/24 |
| Pooled 50 | 11.524 ms | 1.105 ms | 10.43× | 4.659 ms | 7.918 MiB | 23/24 |

For each encoder we take the median time for each photo and average
those 24 medians. Speedup divides the two averages. The pooled row
uses all 50 observations per photo before computing medians. P95 uses
all timed observations for the variant. On `kodim20` the pooled speedup
was 8.21×. The next lowest was 10.02× on `kodim05`.

## What saved memory

All parallel variants use the same [sampled match keys](keys.md).
The separate layout stores filtered rows outside the packed input and
recycles that input for PNG assembly. The [in-place layout](../stripes/README.md#in-place-filtering)
filters each stripe backwards and lends the resulting slice to DEFLATE.

| Layout | Workers | Tokens per worker | Mean ms | vs v0.1.0 | Max RSS (MiB) | Total bytes change | Worst growth |
|---|---:|---:|---:|---:|---:|---:|---:|
| v0.1.0 | 1 | — | 11.524 | 1.00× | 6.000 | 0.000% | 0.000% |
| Current library | 1 | — | 6.596 | 1.75× | 6.000 | 0.000% | 0.000% |
| Separate | 6 | 24,576 | 1.259 | 9.16× | 7.898 | −0.077% | +0.826% |
| In-place | 6 | 24,576 | 1.244 | 9.26× | 7.367 | −0.077% | +0.826% |
| Separate | 6 | 20,480 | 1.253 | 9.19× | 7.766 | −0.042% | +0.870% |
| In-place | 6 | 20,480 | 1.224 | 9.42× | 7.238 | −0.042% | +0.870% |
| Separate | 7 | 24,576 | 1.122 | 10.27× | 8.598 | +0.018% | +0.910% |
| In-place | 7 | 24,576 | 1.109 | 10.39× | 8.070 | +0.018% | +0.910% |
| Separate | 7 | 20,480 | 1.131 | 10.19× | 8.441 | +0.053% | +0.949% |
| In-place | 7 | 20,480 | 1.105 | 10.43× | 7.918 | +0.053% | +0.949% |

At seven workers and 20,480 tokens, the new layout saved 0.523 MiB.
With the same number of workers and token budget, the two layouts
produced identical PNG bytes. Cutting 4,096 four-byte token slots per
worker also changes DEFLATE block boundaries and can affect file size.
The fastest configuration had only 84 KiB of observed headroom below
8 MiB. Different allocators, frame sizes or additional input storage
could exhaust that margin.

## File size beyond Kodak

The seven-worker, 20,480-token encoder averaged 659,937 bytes on Kodak
versus 659,586 bytes for v0.1.0. The largest increase was on `kodim10`
from 599,431 to 605,121 bytes. The [per-image data](inplace-sizes.csv)
include the same twelve additional JPEG crops as the earlier key study.
We reused these photos for size and correctness checks only.

| Workers | Tokens per worker | Within 1% | Total change | Worst growth |
|---:|---:|---:|---:|---:|
| 6 | 24,576 | 11/12 | +0.172% | +1.307% |
| 6 | 20,480 | 11/12 | +0.212% | +1.314% |
| 7 | 24,576 | 9/12 | +0.230% | +1.355% |
| 7 | 20,480 | 9/12 | +0.277% | +1.389% |

With seven workers and the smaller queue, `picsum-116` grew 1.389%,
`picsum-111` grew 1.337% and `picsum-129` grew 1.067%. Both token limits
missed the same three files at seven workers. Six workers brought two of
them within budget at the cost of a slower Kodak average.

## Measurement and checks

We ran one level 6 encode at a time on a shared AMD Ryzen AI Max+ 395
with Linux CPU affinity set to 0–15. A process handles one orientation
per round, with one priming image followed by 18 landscape or 6 portrait
RGB images. The timer includes copying boundary rows, filtering,
compression, synchronization, assembly and restoring writable space.
It excludes input loading, output I/O and validation. The peak is the
largest sampled process VmHWM including priming. It measures resident
memory even when a buffer reserves more virtual address space.

Across ten configurations the two files contain 12,000 timed encodes
and 1,000 priming encodes. The harness checks each PNG digest against
a separate encode whose Paeth rows and decoded pixels were verified.
The [regression tests](../stripes/test_inplace.py) also compare PNG
bytes and residuals across 288 frame cases, including small and uneven
stripes, RGB and RGBA, and sequences that alternate noisy and flat data.

[Build and run the experiment](../stripes/README.md#in-place-filtering)
or reproduce the pooled table from the archived measurements.

```sh
python3 bench/stripes/team_report.py bench/results/inplace-a.csv.gz bench/results/inplace-b.csv.gz
```
