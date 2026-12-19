# Can adaptive search reach 10× on photographs?

**Yes on average versus v0.1.0, with more CPU and larger files.**
The 24 Kodak photos averaged 10.26× and 11.42× in two automatic sweeps
using three workers. Compared with today's single-threaded level 6, the
same gains were 6.11× and 6.78×. With the same three workers, the adaptive
encoder was 1.20× and 1.18× as fast as level 1.

This remains an [experimental encoder](../photo/ADAPTIVE.md). It combines
SIMD Paeth, adaptive DEFLATE search and parallel compression of a single
image. Decoding was a correctness check outside the timed interval.

## Kodak photos

The 16-round repeat gives the following means over 24 per-photo medians.
L1 and L6 in the speed columns refer to current single-threaded levels
1 and 6. Peak memory is whole-process RSS.

| Policy | Workers | PNG ms | vs v0.1.0 | vs L6 | vs L1 | Peak MiB | PNG bytes | vs L6 size |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| v0.1.0 | 1 | 11.524 | 1.00× | 0.59× | 0.23× | 4.94 | 659,586 | +0.00% |
| level-6 | 1 | 6.840 | 1.68× | 1.00× | 0.39× | 4.95 | 659,586 | +0.00% |
| level-1 | 1 | 2.667 | 4.32× | 2.57× | 1.00× | 4.20 | 683,210 | +3.58% |
| adaptive | 1 | 2.153 | 5.35× | 3.18× | 1.24× | 4.18 | 698,524 | +5.90% |
| level-6 | auto 3 | 2.948 | 3.91× | 2.32× | 0.90× | 6.38 | 658,261 | -0.20% |
| level-1 | auto 3 | 1.190 | 9.69× | 5.75× | 2.24× | 4.60 | 683,486 | +3.62% |
| adaptive | auto 3 | 1.009 | 11.42× | 6.78× | 2.64× | 4.54 | 698,673 | +5.93% |
| adaptive | 4 | 0.920 | 12.52× | 7.43× | 2.90× | 4.56 | 698,696 | +5.93% |

- **At equal concurrency**, three adaptive workers reduced level 1 time
  from 1.190 to 1.009 ms. They used 4.54 versus 4.60 MiB and added
  15,187 bytes per file on average (+2.22%). This isolates the effect of
  changing search within the same parallel framework.
- **On one thread**, adaptive encoding took 2.153 ms versus 6.840 ms for
  level 6 and 2.667 ms for level 1. The file size tradeoff was already
  present before splitting. Three workers added another 149 bytes per photo.
- **Across images**, 15 of 24 and 22 of 24 reached 10× over v0.1.0 in
  the two automatic sweeps. Against three-worker level 1 the adaptive path
  won on 22 and 24 images respectively. The first 13-round fixed sweep
  on this shared machine reached only 8.26× with four workers. Repeated
  measurements matter here.

| Sweep | v0.1.0 ms | Adaptive 1 ms | Adaptive 3 ms | Adaptive 4 ms | Adaptive 8 ms |
|---|---:|---:|---:|---:|---:|
| 13 rounds, fixed | 14.479 | 2.934 | — | 1.753 | 2.299 |
| 8 rounds, automatic and controls | 12.334 | 2.257 | 1.202 | 1.112 | — |
| 16 rounds, repeat | 11.524 | 2.153 | 1.009 | 0.920 | — |

Four workers beat the three-worker heuristic on these photos in both
direct comparisons. Automatic sizing aims to limit thread creation on
small inputs. It is a starting point for this CPU, with no guarantee of
optimal latency.

## Larger inputs and failure cases

The following results use eight rounds, with the same automatic count for
all three parallel encoders. Both mosaics are 3840×2160 composites of the
24 photos. The RGBA version adds an opaque alpha channel. These are
[constructed inputs](../stripes/measure.py) derived from the same corpus.

| Input | Workers | v0.1.0 ms | Parallel L6 ms | Parallel L1 ms | Adaptive ms | vs v0.1.0 | Adaptive peak MiB | Size vs serial L6 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| RGB mosaic | 8 | 258.613 | 30.649 | 13.653 | 12.237 | 21.13× | 77.39 | +5.75% |
| RGBA mosaic | 8 | 288.345 | 31.239 | 15.465 | 13.358 | 21.59× | 97.57 | +13.72% |
| RGBA gradient (grid sweep) | 8 | 79.194 | 7.934 | 3.519 | 2.991 | 26.47× | 64.17 | −36.56% |

The earlier fixed eight-worker sweep reached 20.31× on the RGB mosaic and
11.55× on RGBA. The 4K RGBA file grew from 15,333,794 to 17,437,782 bytes,
so retaining level 6 may be preferable where bandwidth matters.

The [previous search](deflate.md) missed long repetitions when copies
shifted the sampling alignment. A periodic burst of adjacent probes and
a return to dense search on long matches addressed that failure in the
single-threaded encoder. Parallelization introduced a second penalty by
resetting dictionaries. The automatic selector detects the repeated rows
below and keeps one dictionary. The final two cases were added after
designing the search algorithm.

| Input | Serial L6 bytes | Fixed stride bytes | Adaptive 1 worker | Adaptive 8 workers | Automatic bytes | Automatic workers |
|---|---:|---:|---:|---:|---:|---:|
| Five repeating RGB rows | 28,073 | 1,472,339 | 29,839 | 136,054 | 29,839 | 1 |
| Transparent tiles | 153,502 | 498,805 | 156,829 | 157,204 | 156,956 | 4 |
| Odd five-row period | 28,006 | 1,497,678 | 30,365 | 136,600 | 30,365 | 1 |
| Two textures with noise between them | 747,447 | 2,082,045 | 750,736 | 827,936 | 749,863 | 3 |

These examples informed the automatic selector. More unrelated images
would be needed to evaluate generalization. The verified size limit is
the DEFLATE stored-block bound. It does not bound growth relative to
another compression strategy.

## Reproduction and raw measurements

The seven archives contain **12,077 timed encodes** on Linux x86-64,
AMD Ryzen AI Max+ 395, with affinity to CPUs 0–15 on a shared host.
Each process loads the pixels before timing and writes output afterwards.
Timing includes selection, allocations, thread startup and joins, filtering,
compression, checksums and PNG assembly. RSS is Linux VmHWM before output
I/O. Each comparison rotates the order, uses medians by image and averages
those medians before dividing. The repeat traverses both orders. No
outliers were discarded.

The fixed runs used the encoder at `8d320d1`. Automatic sizing and
the repeat used `e251708`. The original control uses the v0.1.0 codec
with benchmark instrumentation. All controls use fixed Paeth. Pixel and
PNG hashes matched across archives for the same input, policy and effective
worker count. The archives contain hashes and measurements only.

| Matrix | Photos, noise and ramps | 4K mosaics and ramp | Stress tests |
|---|---|---|---|
| 13 fixed configurations | [13 rounds](adaptive-photos.csv.gz) | [13 rounds](adaptive-grid.csv.gz) | [13 rounds](adaptive-stress.csv.gz) |
| 8 configurations including automatic | [8 rounds](adaptive-auto-photos.csv.gz) | [8 rounds](adaptive-auto-grid.csv.gz) | [8 rounds](adaptive-auto-stress.csv.gz) |
| Repeat | [16 rounds](adaptive-repeat.csv.gz) | — | — |

See the [build, test and measurement instructions](../photo/ADAPTIVE.md).
To regenerate a complete table, pass the corresponding archive to the
report script.

```sh
python3 bench/photo/adaptive_report.py bench/results/adaptive-repeat.csv.gz
```
