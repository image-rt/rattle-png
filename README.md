# rattle-png

[![GitHub tag](https://img.shields.io/github/v/tag/image-rt/rattle-png?label=version&color=2563eb)](https://github.com/image-rt/rattle-png/tags)
[![Language Rattle](https://img.shields.io/badge/language-Rattle-236a66)](https://github.com/anthropics/rattle)
[![AnTT scanline proof](https://img.shields.io/badge/AnTT-scanline%20round%20trip-6545a4)](png/specs/RoundTrip.antt)
[![Linux x86-64](https://img.shields.io/badge/Linux-x86--64-475569)](#build-and-test)

A standalone **PNG encoder and decoder in Rattle** for non-interlaced RGB8
and RGBA8 images. The library and CLI use [Rattle's zlib](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/examples/zlib)
and run on a single thread.

AnTT checks that all five PNG filters are reversible, including the 16-lane
SIMD Paeth encoder. It also checks CRC-32 against the bitwise recurrence.
We test complete PNG round trips with independent decoders. An end-to-end
proof remains open.

[Quick start](#quick-start) · [Format support](#format-support) · [Proofs](#what-is-proved) · [Build](#build-and-test) · [Tests](#test-coverage) · [Benchmarks](#benchmarks)

## Quick start

After [building](#build-and-test), create a two-pixel image with an opaque
red pixel and a translucent blue pixel. Decode it and compare all eight bytes.

```sh
printf '\377\000\000\377\000\000\377\200' > pair.rgba
bazel-bin/cli/rpng encode 2 1 4 4 6 < pair.rgba > pair.png
bazel-bin/cli/rpng decode < pair.png > restored.rgba
cmp pair.rgba restored.rgba
```

```text
rpng encode WIDTH HEIGHT CHANNELS FILTER LEVEL < pixels.raw > image.png
rpng decode < image.png > pixels.raw
```

Raw pixels are tightly packed in row order, with straight alpha and no row
padding. Decoding writes only pixels. Library callers also get dimensions
and channel count. The CLI exits with 0 on success, 1 for an I/O error and
2 for invalid arguments, malformed data or an unsupported image.

| Argument | Accepted values |
| --- | --- |
| `WIDTH`, `HEIGHT` | Positive PNG dimensions within the working limits below |
| `CHANNELS` | 3 for RGB, 4 for RGBA |
| `FILTER` | 0 None, 1 Sub, 2 Up, 3 Average, 4 Paeth |
| `LEVEL` | Rattle zlib 0–10, where 0 stores uncompressed blocks |

## Format support

| Feature | Encode | Decode |
| --- | --- | --- |
| 8-bit truecolor, with or without alpha | Yes | Yes |
| Scanline filters | One selected filter per image | Any combination of the five |
| Image data | One IDAT chunk | Consecutive IDAT chunks, including empty chunks |
| Integrity | Writes chunk CRCs and zlib checksum | Checks both and requires the exact decompressed length |
| Ancillary chunks, palettes, grayscale, 16-bit samples, Adam7, APNG | Unsupported | Rejected |

The decoder accepts the PNG signature followed by IHDR, IDAT data and
IEND, with no trailing bytes. It rejects other chunks even when a general
PNG reader could ignore them. An ordinary PNG with a color profile or text
metadata can therefore return `None`.

Both paths buffer full images. Filtered scanlines including the filter
bytes are limited to 256 MiB in total. The decoder allows up to 257 MiB of
combined IDAT payload. These are format limits in this implementation.
Peak process memory can exceed both, and the CLI reads stdin to EOF before
validation. Use trusted fixtures for experimentation.

## What is proved

The encoder subtracts a prediction modulo 256. The decoder rebuilds each
byte from the residual, the preceding row and the bytes already restored
on its left. For every supported filter, the same preceding row and the
same positive byte stride, the following identity holds.

```text
unfilter_row(filter_row(raw, previous), previous) = raw
```

| Claim | Checked artifact |
| --- | --- |
| The incremental checksum follows the reflected CRC-32 recurrence | [Model](png/specs/Crc.antt) · [Slicing proof](png/proofs/Slicing.antt) · [Implementation](png/src/crc.rt) |
| Predictions follow the five formulas, including Paeth tie priority | [Model](png/specs/Predict.antt) · [Implementation](png/src/predict.rt) |
| All 16 SIMD lanes predict the same value as scalar Paeth | [Implementation](png/src/wide.rt) · [Proof](png/proofs/Lib.antt) |
| Both row functions satisfy the same byte reconstruction relation | [Contract](png/specs/Rows.antt) · [Loop invariants](png/proofs/Invariants.antt) · [Proofs](png/proofs/Lib.antt) |
| The reconstruction relation determines a unique row | [Induction on the reconstructed prefix](png/specs/RoundTrip.antt) |
| The codec loops terminate and accesses stay within their buffers under Rattle's assumptions | [Layout checks](pngcodec/src/lib.rt) · [Loop invariants](pngcodec/proofs/Invariants.antt) |

The complete PNG file round trip is **tested**. A proof that the container,
header interpretation, compression and rows compose into an end-to-end
PNG round trip remains open. The CLI has no functional I/O theorem.
Rattle is a research preview with known limitations, including resource
exhaustion. See its [threat model](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md)
before relying on any proof.

## Build and test

Use x86-64 Linux with AVX2, Bash, Bazel 9.3.1 and Python 3.9 or later.
The Python tests use only the standard library. The Bazel module expects
sibling checkouts of `rattle` and `rattle-png`.

```sh
git clone https://github.com/anthropics/rattle.git
git -C rattle checkout 3237c1496bb7566637d2bacf51c67d8c984d4e56
git clone https://github.com/image-rt/rattle-png.git
```

[Build the compiler from source](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/README.md#building-from-source)
first. Bootstrap can take several hours. If `rattle/rattle/build/rattle`
already exists at this revision, reuse it.

```sh
cd rattle-png
./check.sh
python3 tests/check_proofs.py
```

`check.sh` builds the CLI and checks the library proofs, native tests and
interoperability suite. Both commands honor `BAZEL` and otherwise look for
`../rattle/rattle/build/bazel` before using `bazel` on PATH.

## Library targets

| Bazel target | Public API |
| --- | --- |
| [`//png`](png/src/lib.rt) | `has_signature`, `crc32`, `paeth`, `predict`, `filter_row`, `unfilter_row` |
| [`//pngcodec`](pngcodec/src/lib.rt) | [`encode`](pngcodec/src/write.rt) returns `Option<Vec<u8>>`. [`decode`](pngcodec/src/read.rt) returns `Option<Image>` with width, height, channels and pixels. |
| [`//cli:rpng`](cli/src/main.rt) | stdin/stdout adapter |

## Test coverage

- [Native tests](png/src/tests.rt) include checksum vectors, chunked CRC
  updates, Paeth ties, exact residual bytes and empty rows. The codec tests
  also cover allocation limits, invalid inputs and both pixel layouts.
- [Independent Python checks](tests/test_png.py) cover 110 combinations
  of channel count, filter and level, using signed Paeth distances and
  Python zlib. They exercise multi-block streams, mixed filters and IDAT
  boundaries down to one compressed byte per chunk. Another 70 cases
  cover both pixel layouts at widths 1 through 35, including every
  possible SIMD tail length.
- Rejection tests cover every truncation and a bit flip at every byte
  position of a small valid image, malformed headers, invalid chunk
  ordering, wrong decompressed lengths and bad checksums.
- [Proof regression checks](tests/check_proofs.py) change the CRC
  polynomial, a CRC byte shift, scalar and SIMD Paeth ties and each direction
  of the filter arithmetic in isolated packages. All six must fail their proofs.
- [Parallel encoder tests](bench/stripes/test_stripes.py) exercise 73 image
  and worker combinations with four readers and incremental inflation.
  These run separately with the [experiment build](bench/stripes/README.md).
- [DEFLATE tests](bench/photo/test_photo.py) cover eleven experimental
  policies, including match lengths and distances, fallback size limits,
  and repetitive data. [Three mutations](bench/photo/check_proofs.py)
  exercise the copy and size proofs. The adaptive studies also test
  [worker selection](bench/photo/test_adaptive_report.py) and
  [incremental decoding across stripes](bench/stripes/test_adaptive.py).

## Benchmarks

The [experimental encoder](bench/photo/ADAPTIVE.md) combines adaptive
DEFLATE search with parallel encoding of a single image. On 24 Kodak
photos, it chose three workers and averaged **10.26× and 11.42×** the
speed of v0.1.0 across two runs. Files grew **5.93%**. These features
are available through the benchmark drivers only.

| Encoder | Workers | Encode time | Peak RSS | Mean PNG size |
|---|---:|---:|---:|---:|
| v0.1.0, level 6 | 1 | 11.524 ms | 4.94 MiB | 659,586 B |
| Current library, level 6 | 1 | 6.840 ms | 4.95 MiB | 659,586 B |
| Current library, level 1 | 1 | 2.667 ms | 4.20 MiB | 683,210 B |
| Parallel level 1 | 3 | 1.190 ms | 4.60 MiB | 683,486 B |
| Adaptive search | 3 | 1.009 ms | 4.54 MiB | 698,673 B |

The table shows the [16-round repeat](bench/results/adaptive.md) on a
shared AMD Ryzen AI Max+ 395. At the same worker count, adaptive search
was 1.18× as fast as parallel level 1 with 2.22% larger files. Results
vary with image content and CPU load.

A [level 6 memory experiment](bench/results/memory.md) reused seven
AVX-512 workers and overwrote the raw input after filtering and compression.
Across four sweeps it ran **10.21–13.49×** as fast as a warmed v0.1.0.
The highest observed peak was **7.730 MiB**. Total PNG size grew **0.83%**,
with 13 of 24 individual photos within 1%. The [fresh-call comparison](bench/results/team.md)
shows the cost of creating workers for each image.

A [follow-up on per-image size](bench/results/keys.md) sampled Paeth
residuals to select match keys. All 24 Kodak photos stayed within 1%
of their original PNG sizes. In the 30-round comparison this took
1.293 ms per encode (9.28× over warmed v0.1.0), peaking at 7.898 MiB.
One of twelve additional photos exceeded 1%.

With [in-place Paeth filtering](bench/results/inplace.md), seven persistent
AVX-512 workers averaged **1.105 ms** per Kodak photo across 50 rounds
(**10.43×** over warmed v0.1.0, **5.97×** over the current library).
Peak RSS reached **7.918 MiB**. All 24 Kodak files stayed within 1%
of their original sizes. The two runs reached 9.79× and 10.59×, and
three of twelve additional photos exceeded 1%. This benchmark consumes
writable input stripes. The public API still borrows the caller's pixels.

A [cross-stripe dictionary experiment](bench/results/history.md) kept
**51 of 52 files** within 1% of v0.1.0 using 4 KiB of history and a new
match-key rule. All 36 tuning images and 15 of 16 unseen wallpapers
passed. On Kodak it peaked at **7.977 MiB** and ran **8.40×** as fast
as warmed v0.1.0. The previous configuration reached 8.37× in those
same runs. Neither reproduced the earlier 10× result.

The [worker scheduling study](bench/results/lanes.md) found no consistent
speed advantage from moving stripe boundaries. With fixed cuts, a smaller
output buffer and a noise check, two 24-round Kodak runs reached **10.99×**
and **10.29×** over warmed v0.1.0. Peak RSS was **7.816 MiB** on Kodak
and **8.285 MiB** on random RGB data. Selective shifts reduced pooled
Kodak P95 by 20.2% versus guarded fixed cuts in these two runs.

In the [DEFLATE workspace study](bench/results/workspace.md), reusing
planner storage reduced median warm RSS by 156 KiB. With full reuse,
seven persistent workers reached **10.83×** over warmed v0.1.0 and
**7.719 MiB** peak RSS in a 56-round Kodak comparison. An earlier
72-round series reached **9.74×**. Reserving stripe output capacity
reduced the mixed photo and noise peak from 9,428 to 8,516 KiB,
still above the 8 MiB target. The PNG bytes matched the fixed
schedule on all 52 images.

The [smaller DEFLATE buffers](bench/results/lean.md) brought the mixed
peak down to **8,108 KiB**, leaving **84 KiB** below 8 MiB. The same
peak held when alternating photos, black frames and noise for 108
frames in either order. All 52 PNGs matched the previous experiment.
Across 96 Kodak rounds this build reached **8.85×** over warmed v0.1.0,
compared with **8.48×** for the previous reserved build. Only one of
four runs reached 10×.

The [worker handoff study](bench/results/handoff.md) removed the
second team barrier. The unpinned implementation beat the previous
driver in all six Kodak sweeps, reaching **2.87–9.75×** over warmed
v0.1.0 as host load varied. Mixed inputs peaked at **8,120 KiB**.
All 52 PNGs matched. Pinning workers helped in the busier runs
and hurt in the first two, so it remains an experimental option.

The [DEFLATE loop study](bench/results/cost.md) tested three ways
to handle runs of literals. Skipping match costs for four positions
at a time reduced mean Kodak latency by **4.3%** versus handoff.
Across 96 rounds it reached **10.06×** over warmed v0.1.0 and
**5.82×** over the current serial encoder. Two of four sweeps
cleared 10×. CPU time and P95 rose slightly. All 52 PNGs matched
the previous experiment and peak RSS stayed below 8 MiB.

A [follow-up on SIMD in the reverse planner](bench/results/suffix.md)
tested the same controls under heavy host load. Checking eight cover
flags together reduced pooled latency by **6.0%** against handoff
but raised CPU time by 1.7%. Computing two suffix minima together
increased CPU time in all three sweeps. The fastest pooled result
was **2.41×** over warmed v0.1.0 under these conditions.

The [planner storage study](bench/results/layout.md) fit eight
workers under 8 MiB by packing suffix costs, sharing scratch space
and alternating hash widths. Across 48 Kodak rounds this reached
**11.18×** over warmed v0.1.0 and **6.50×** over the current serial
encoder. Individual sweeps ranged from 6.04× to 11.93×. Peak RSS
reached 8,132 KiB on extended inputs. All 24 Kodak files stayed
within 1% growth, as did 50 of 52 files overall. Seven workers with
packed costs retained the prior output and peaked at 7,780 KiB.

Choosing [one DEFLATE prefix per stripe](bench/results/stable.md)
kept **52 of 52 tuning files within 1% growth** and peaked at
**8,120 KiB** with eight workers. After flipping each image vertically,
50 of 52 stayed within the limit. In a heavily loaded 48-round run,
the change reduced wall time from 7.657 to 6.963 ms and CPU time by
2.5% against the previous eight-worker build. That run reached 2.37×
over warmed v0.1.0.

In [three lower-load sweeps](bench/results/probes.md), eight workers
checking eight bytes first reached **0.880 ms per Kodak encode**,
**12.55×** over warmed v0.1.0 and **7.11×** over current serial.
The previous eight-worker build reached 12.45× in the same 72 rounds
and had lower P95 latency. PNGs were byte-identical. Peak RSS reached
8,136 KiB in stress tests. Under contention the new build reached
2.66× over v0.1.0 in a separate 96-round comparison.

[Moving two stripe boundaries](bench/results/shift.md) brought all
24 Kodak images above 12× in one of ten sweeps. That sweep reached
14.41× over warmed v0.1.0 with an eight-row shift and 14.29× with
fixed cuts. Across all 240 rounds the fastest policy reached 6.63×
and increased P95 latency. The three shift budgets kept all 52
tuning images within 1% growth and peaked at 8,180 KiB or less.

[Assigning each worker a pair of CPU cores](bench/results/dispatch.md)
reduced pooled P95 from **5.669 to 2.723 ms** across six matched
Kodak sweeps on one Linux host. Scheduled CPU time rose 2.5%.
Two workers sharing four cores reduced mean latency in all 12
rotations and P95 in 10. No placement sustained 13× over warmed
v0.1.0. All produced identical Shift 8 PNGs.

[Skipping shorter DEFLATE matches](bench/results/shortening.md)
cut pooled encode time by 10.6% with Whole4, but five of 52 files
exceeded the 1% growth limit. Smooth applied the change selectively
and saved 3.3% CPU time with all 52 originals within the limit.
It improved elapsed time by 0.7% and added two size misses on
derived images. Both paths remain experimental.

[Selecting match lengths and adjusting distance prices](bench/results/recovery.md)
kept all 52 originals within 1% and matched Shift 8 on the same
149 of 156 derived images. Across 192 Kodak rounds, Rebate averaged
**12.46×** over warmed v0.1.0. It cut mean time by 0.75% against
Shift 8 but increased P95 by 4.9%. Peak RSS reached 8,148 KiB in
the mixed workload. Shift 8 remains the experimental baseline.

[Taking a leading literal in the fast token loop](bench/results/emission.md)
preserved the Shift 8 PNG bytes and reduced scheduled CPU time by
**1.91%** across 96 Kodak rounds. Lead Fast saved CPU time in all
eight paired rotations. Mean latency fell 2.40% on the busy host,
with little change in P95. The measured speedup over warmed v0.1.0
was 4.02× in this run.

[Pairing Lead Fast with three reverse planners](bench/results/combined.md)
favored the original Shift 8 planner. With Lead Fast it averaged
**1.131 ms** over 64 Kodak rounds, or 11.39× over warmed v0.1.0
in that run. Both alternatives used more CPU time in all four
paired sweeps. All six parallel builds preserved the PNG bytes.

[Separating the next suffix price from the stored token](bench/results/carry.md)
reduced pooled mean latency by 4.31% with Carry32 in a separate
96-round run on a busy host. Carry32 used more CPU time in all
eight paired rotations and raised P95 latency by 6.32%. The four
parallel builds produced identical PNGs and reached the same peak
RSS on the mixed inputs. Lead Fast remains the parallel reference.

[Deferring the next token check](bench/results/tokens.md) and
allowing earlier use of the fast path reduced CPU time in **11 of
12 paired rotations** with Late Both. Its CPU savings against Lead
Fast were about 0.9% in both studies. Mean latency rose 1.98% in
112 rounds on the busy host and fell 1.46% in the separate 56-round
follow-up. All five parallel builds preserved the Shift 8 bytes.

[Grouping token writes and symbol counts](bench/results/writes.md)
reduced scheduled CPU time against Late Both by 1.57% over 128
rounds and 1.24% in a separate 64-round follow-up. Single Write
dispatched **3.33% fewer memory operations** on landscape photos.
It averaged 0.921 ms in the follow-up, or 12.54× over warmed
v0.1.0. P95 rose on the busier host and fell in the follow-up.
Peak memory stayed within two pages across all parallel builds.

[Skipping unchanged long-match updates](bench/results/reach.md)
with Reach 4 reduced CPU time against Single Write in **11 of
12 paired rotations**. Savings were 0.37% over 96 Kodak rounds
and 0.39% over 48 more. Mean latency rose 1.30% in the first
study and fell 2.88% in the second. All four parallel builds
preserved Shift 8 output and peaked within 12 KiB of each other.

[Skipping per-position cover checks](bench/results/settle.md)
removed **24.93% of branches** with Plain 8 on landscape photos.
Over 240 matched rounds on all 24 Kodak images it used 0.15%
less CPU time than Single Write and took 0.23% longer on average.
Peak memory stayed within 12 KiB across all four parallel builds.
Single Write was retained as the control for the next study.

[Computing adjacent suffixes together](bench/results/adjacent.md)
reduced CPU time by 1.13% with Staged against Single Write, while
mean elapsed time rose 0.56%. Expanding both minima used more CPU
than Staged in 17 of 20 paired rotations. Plain 8 was fastest on
average in this study. Across both 240-round studies it beat
Single Write in **28 of 40 rotations** on mean time and 20 on P95.
Plain 8 becomes the experimental latency reference.

[Caching neighboring suffix prices](bench/results/reuse.md)
saved up to 4.45% of dispatched loads on landscape photos.
The extra stores and packing instructions outweighed the saving.
Over 144 Kodak rounds both buffers used **more CPU time in all
12 rotations** than Plain 8. All four parallel builds reached
the same 7,632 KiB peak RSS in the timing study.

[Giving each Plain 8 worker a pair of physical cores](bench/results/siblings.md)
with both SMT threads available cut typical latency by 4.15%
and raised CPU time by 2.21%. Across 240 Kodak rounds, speedup
over warmed v0.1.0 was **12.16× by per-photo medians** and
**8.60× by the mean of all calls**. Four-core sets with SMT
had the lowest P99. All four placements peaked at 7,632 KiB.

[Letting the caller take unstarted stripes](bench/results/steal.md)
reduced the all-call mean in 15 of 20 rotations against fixed
Plain 8. With SMT pairs, the mean fell 4.91% to **1.118 ms**
and P99 fell 11.60%. Peak RSS rose 5.08%. Across those 120 rounds
the all-call speedup over v0.1.0 was 10.83×. The separate four-core
study reached 8.86× by the same measure.

[Splitting eight workers across sixteen stripes](bench/results/grain.md)
let idle workers take more jobs. Under heavy system load, dynamic
scheduling beat fixed pairs on mean latency in 11 of 12 rotations.
Eight-stripe Assist still won **all 12 rotations** against both
sixteen-stripe schedules on mean latency and kept all 52 originals
within the 1% size limit. Sixteen stripes passed on 46 of 52.

[Batching 64 DEFLATE links on zero runs](bench/results/blank.md)
reduced mean latency by **27.93%** and CPU time by **24.25%**
on five synthetic RGBA graphics with Look. All 16 paired windows
favored Look on both measures. Mean latency rose 0.61% on Kodak
photos and 7.73% on random noise. The PNG bytes stayed identical.

- [Run the benchmarks](bench/README.md) or compare [Rust png, libpng and libspng](bench/results/README.md).
- Explore [CRC-32 and Paeth](bench/results/runtime.md), [SIMD and parallel encoding](bench/results/stripes.md)
  and [single-threaded DEFLATE](bench/results/deflate.md).
