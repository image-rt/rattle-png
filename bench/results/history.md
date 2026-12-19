# Reusing filtered bytes across stripe boundaries

A **4 KiB history** and a new rule for selecting DEFLATE match keys
kept **51 of 52 PNGs** within 1% of each file's v0.1.0 size. The
[previous seven-worker configuration](inplace.md) passed on 47 of
these images. Total bytes fell 0.074% relative to v0.1.0.

The two timing runs on Kodak gave **8.40×** the speed of warmed v0.1.0
when pooled, with a maximum measured process RSS of **7.977 MiB**.
The previous configuration reached 8.37× in the same runs. Neither
reproduced the earlier 10× result on this shared machine. All changes
are confined to the benchmark.

## Which change helped?

The [per-image table](history-sizes.csv) contains byte counts for six and
seven workers. Here are the seven-worker results with 20,480 tokens per
worker. Counts use the 1% limit per file. The last column measures the
change in total bytes relative to v0.1.0 across all 52 images.

| Key rule | History | Kodak | Extra photos | Unseen wallpapers | Total change |
|---|---:|---:|---:|---:|---:|
| Mean | 0 | 24/24 | 9/12 | 14/16 | +0.092% |
| Mean | 4 KiB | 24/24 | 10/12 | 16/16 | −0.009% |
| Majority | 0 | 24/24 | 11/12 | 14/16 | +0.019% |
| Majority | 4 KiB | 24/24 | 12/12 | 15/16 | −0.074% |
| Majority | 8 KiB | 24/24 | 12/12 | 15/16 | −0.109% |

The previous [mean rule](keys.md) chooses short keys when the average
absolute signed residual is at least eight. The [majority rule](../stripes/majority.rt)
uses the same sample positions, one byte per 64 bytes after the first
filter tag, excluding the dictionary. If more than half have magnitude
below four, the planner can switch from three-byte to five-byte keys.
Otherwise it uses three-byte keys throughout. A single large outlier
has the same weight as any other sample above the threshold.

We explored key widths and thresholds on both Kodak and the twelve
additional photos, including the three earlier misses. Those 36 images
are tuning data. The 16 JPEG wallpapers were set aside until the rule
was fixed. They came from the installed Omarchy theme backgrounds
matching `/usr/share/omarchy/themes/*/backgrounds/*.jpg`. Both JPEG sets
were resized to cover 768 × 512, center-cropped, and decoded to RGB8.
The CSV includes the input pixel hashes. Only Kodak was timed.

| File | Mean, reset | Mean, 4 KiB | Majority, reset | Majority, 4 KiB |
|---|---:|---:|---:|---:|
| picsum-111 | +1.337% | +1.295% | +0.803% | +0.790% |
| picsum-116 | +1.389% | +1.240% | +0.951% | +0.747% |
| picsum-129 | +1.067% | +0.992% | +1.067% | +0.992% |
| 1-black-moon | +1.135% | +0.976% | +1.549% | +1.384% |

Changing the selector helped the first two photos. Dictionary reuse
brought the third within the limit by just 32 bytes. On the unseen
set the mean rule with 4 KiB passed every image. The majority rule
increased `1-black-moon` from 643,141 to 652,042 bytes versus v0.1.0.
Neither rule guarantees the limit on arbitrary inputs.

## Window size and memory

The [20-round window sweep](history.csv.gz) used the mean rule and
paired six and seven workers with each window size. Larger dictionaries
require extra raw rows and temporary stored bytes. The timing includes
boundary copies, recomputing filtered rows, seeding the match search,
checking the stored prefix and assembling the final PNG.

| History | 6 workers ms | 6 max MiB | 7 workers ms | 7 max MiB | 7 worst Kodak growth |
|---|---:|---:|---:|---:|---:|
| 0 | 1.239 | 7.242 | 1.246 | 7.922 | +0.949% |
| 4 KiB | 1.344 | 7.289 | 1.186 | 7.977 | +0.821% |
| 8 KiB | 1.340 | 7.332 | 1.332 | 8.051 | +0.787% |
| 16 KiB | 1.307 | 7.406 | 1.262 | 8.121 | +0.732% |
| 32 KiB | 1.338 | 7.559 | 1.283 | 8.312 | +0.721% |

At seven workers, 4 KiB was the largest tested window below 8 MiB.
On the 36 tuning images it saved 0.132% of the reset PNG bytes with
the mean rule. The raw zlib control saved 0.154% at 4 KiB and 0.354%
at 32 KiB compared with its own reset control. It uses level 6, identical
stripe cuts and sync flushes. The Rattle planner can change decisions
as its input positions shift, so individual file sizes can rise as the
window grows.

## Paired selector measurements

The [20-round run](majority-a.csv.gz) and [30-round repeat](majority-b.csv.gz)
used the same warmed level 6 baseline, in-place storage, CPU affinity
0–15 and AMD Ryzen AI Max+ 395 as the [in-place study](inplace.md).
Each process encodes one priming image and then one orientation group.
Input loading and output I/O are outside the timer. Peak RSS is the
maximum observed process VmHWM including priming. We pooled raw times,
took the median per photo and averaged the 24 medians. P95 covers all
timed observations of each variant.

| Encoder | Mean ms | P95 ms | vs v0.1.0 | Max MiB | Mean PNG bytes |
|---|---:|---:|---:|---:|---:|
| v0.1.0 | 12.523 | 16.789 | 1.00× | 6.000 | 659,586 |
| Current library | 8.101 | 10.642 | 1.55× | 5.996 | 659,586 |
| Mean, reset | 1.496 | 5.857 | 8.37× | 7.918 | 659,937 |
| Majority, reset | 1.486 | 7.904 | 8.43× | 7.926 | 659,407 |
| Mean, 4 KiB | 1.483 | 6.421 | 8.45× | 7.973 | 658,784 |
| Majority, 4 KiB | 1.491 | 6.819 | 8.40× | 7.977 | 658,367 |
| Mean, 8 KiB | 1.509 | 6.222 | 8.30× | 8.051 | 658,436 |
| Majority, 8 KiB | 1.477 | 6.663 | 8.48× | 8.055 | 657,993 |

The 4 KiB majority variant reached 8.87× and 7.85× in the individual
runs. Its pooled P95 exceeded the reset mean rule's P95 by 0.962 ms.
The average times are too close to infer a speed improvement. The
24 KiB margin below 8 MiB applies only to the measured process and
image sizes. Retaining an additional flat input would cost more memory.

See the [implementation, proof scope and reproduction steps](../stripes/README.md#cross-stripe-history).
Recompute the two timing tables from the archived data with these commands.

```sh
python3 bench/stripes/team_report.py bench/results/history.csv.gz
python3 bench/stripes/team_report.py bench/results/majority-a.csv.gz bench/results/majority-b.csv.gz
```
