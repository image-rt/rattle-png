# Can we encode a single PNG ten times faster?

On this machine, **8 threads reached 10.08× on a 4K gradient** compared
with v0.1.0 in the interleaved framing experiment. The same comparison
gave 8.48× and 9.50× on 4K photo mosaics. Against the preceding scalar
implementation the gains were 7.26×, 5.58× and 6.37×, respectively.
The 24 smaller photos averaged 3.93× over v0.1.0 in the thread sweep.
These measurements cover one encode at a time. For decode and batch
throughput, see the [earlier experiment](runtime.md).

## What to use

- **Default library and CLI**. The verified 16-lane Paeth kernel produced
  identical PNG bytes to both scalar controls on every input. On the 24
  photos the row stage ran 3.59× as fast. Compression alone took 8.46 ms
  against 0.43 ms for the SIMD row stage, so full encoding improved by
  only 1.15× over scalar Paeth. Peak RSS stayed at 4.94 MiB.
- **Experimental encoder**. For the smaller photos, 4 threads used 7.15 MiB
  and took 3.765 ms, almost matching 8 threads at 9.54 MiB and 3.745 ms.
  Starting with 4 threads saves memory here. Output grew by 0.16% with
  4 threads and 0.45% with 8. Each stripe resets the compression history.
- **Large images**. Start with 8 threads for the 4K inputs on this CPU.
  In the 14-round comparison, doubling to 16 reduced median latency by
  less than 6% on all three images. In the earlier sweep, 16 threads had
  large stalls. On the RGBA mosaic the 16-thread range was 24.60–203.17 ms
  (median 118.55 ms) versus 23.60–48.18 ms (median 29.41 ms) in the repeat.
  The host was shared. We did not isolate the cause.

The [implementation and reproduction guide](../stripes/README.md) covers
the proof boundary and the test matrix. Parallel processing is a separate
driver for trusted inputs. Thread scheduling, checksum combination and the
complete PNG round trip still lack a functional proof.

## Measurement

Linux x86-64, AMD Ryzen AI Max+ 395, affinity set to CPUs 0–15 (one per
physical core), AVX2 build, fixed Paeth, level 6. Each fresh process
loads its input before timing. Wall time includes allocations, filtering,
DEFLATE, checksums, framing and any thread creation and joins. Process
startup and file I/O are excluded. RSS is the Linux process high-water mark
before writing the output, including input and scratch space. Each table
uses the median per image, then the arithmetic mean over images. Speedups
divide these aggregate times. Separately timed stages need not sum to a
full encode. No outliers were removed.

The controls are the v0.1.0 codec with benchmark instrumentation
(`original`, `fd345f6`), CRC slicing and scalar Paeth (`paeth`, `baa2be0`,
same library as `300b8e3`), and the current SIMD codec (`rattle-png`).
The stripe prototypes use a single IDAT (`15fabfd`) or one IDAT per
stripe with separate header and trailer chunks (`37e0809`). In both
cases every PNG contains one zlib stream. The one-worker case retains the
original layout. Before timing, the harness checks the exact filtered
rows, PNG framing and CRCs, and decodes with Rust png. Timed PNG bytes
are checked against the digest of each validated output.

## Framing comparison, 14 rounds

The mosaics use the same 24 Kodak images laid out five across, transposing
portrait tiles and repeating the first tile in the last slot. Both are
3840×2160. The RGBA version adds opaque alpha. The gradient is also RGBA.
All seven encoders rotated through every timing position twice.

At 8 threads, computing CRCs in parallel and dropping the merged zlib buffer
cut time by 21% on each mosaic and saved about 10.7 MiB of peak RSS.
The gradient produced only about 56 KB of PNG data and took 3% longer.
Concatenated IDAT payloads matched byte for byte between layouts at each
thread count. Extra chunk framing cost 108 bytes at 8 threads and 204
bytes at 16. [Raw samples](stripes-framing.csv.gz)

| Group | Scalar filter ms | SIMD filter ms | Filter speedup | zlib ms |
|---|---:|---:|---:|---:|
| grid-rgb | 22.608 | 7.322 | 3.09× | 133.326 |
| grid-rgba | 30.244 | 10.115 | 2.99× | 155.806 |
| 2160p | 30.276 | 9.741 | 3.11× | 28.641 |

| Group | Build | Threads | Encode ms | vs scalar | vs v0.1.0 | RSS MiB | PNG bytes |
|---|---|---:|---:|---:|---:|---:|---:|
| grid-rgb | original | 1 | 246.537 | 0.66× | 1.00× | 76.33 | 14,363,244 |
| grid-rgb | paeth | 1 | 162.432 | 1.00× | 1.52× | 76.33 | 14,363,244 |
| grid-rgb | rattle-png | 1 | 149.309 | 1.09× | 1.65× | 76.33 | 14,363,244 |
| grid-rgb | single-idat | 8 | 36.816 | 4.41× | 6.70× | 91.04 | 14,366,275 |
| grid-rgb | stripes | 8 | 29.087 | 5.58× | 8.48× | 80.31 | 14,366,383 |
| grid-rgb | single-idat | 16 | 33.380 | 4.87× | 7.39× | 73.73 | 14,368,957 |
| grid-rgb | stripes | 16 | 28.369 | 5.73× | 8.69× | 74.06 | 14,369,161 |
| grid-rgba | original | 1 | 289.555 | 0.67× | 1.00× | 94.00 | 15,333,794 |
| grid-rgba | paeth | 1 | 194.009 | 1.00× | 1.49× | 94.00 | 15,333,794 |
| grid-rgba | rattle-png | 1 | 174.084 | 1.11× | 1.66× | 94.01 | 15,333,794 |
| grid-rgba | single-idat | 8 | 38.347 | 5.06× | 7.55× | 108.68 | 15,339,432 |
| grid-rgba | stripes | 8 | 30.466 | 6.37× | 9.50× | 98.02 | 15,339,540 |
| grid-rgba | single-idat | 16 | 37.541 | 5.17× | 7.71× | 111.92 | 15,344,294 |
| grid-rgba | stripes | 16 | 29.412 | 6.60× | 9.84× | 98.14 | 15,344,498 |
| 2160p | original | 1 | 80.494 | 0.72× | 1.00× | 64.73 | 60,783 |
| 2160p | paeth | 1 | 57.949 | 1.00× | 1.39× | 64.73 | 60,783 |
| 2160p | rattle-png | 1 | 37.957 | 1.53× | 2.12× | 64.73 | 60,783 |
| 2160p | single-idat | 8 | 7.744 | 7.48× | 10.39× | 67.50 | 56,305 |
| 2160p | stripes | 8 | 7.987 | 7.26× | 10.08× | 67.50 | 56,413 |
| 2160p | single-idat | 16 | 7.375 | 7.86× | 10.91× | 71.25 | 55,950 |
| 2160p | stripes | 16 | 7.588 | 7.64× | 10.61× | 71.05 | 56,154 |

## Split IDAT thread sweep, 8 rounds

RGB noise at 1024×1024, RGBA gradients at 1920×1080 and 3840×2160,
and 24 RGB photos at 768×512 or 512×768. [Raw samples](stripes.csv.gz)

| Group | Scalar filter ms | SIMD filter ms | Filter speedup | zlib ms |
|---|---:|---:|---:|---:|
| noise | 3.517 | 0.860 | 4.09× | 4.912 |
| 1080p | 7.995 | 2.590 | 3.09× | 7.974 |
| 2160p | 34.306 | 11.255 | 3.05× | 32.757 |
| photos | 1.548 | 0.431 | 3.59× | 8.461 |

| Group | Build | Threads | Encode ms | vs scalar | vs v0.1.0 | RSS MiB | PNG bytes |
|---|---|---:|---:|---:|---:|---:|---:|
| noise | original | 1 | 27.067 | 0.36× | 1.00× | 13.53 | 3,147,060 |
| noise | paeth | 1 | 9.765 | 1.00× | 2.77× | 13.53 | 3,147,060 |
| noise | rattle-png | 1 | 7.122 | 1.37× | 3.80× | 13.53 | 3,147,060 |
| noise | stripes | 1 | 6.877 | 1.42× | 3.94× | 13.54 | 3,147,060 |
| noise | stripes | 2 | 4.643 | 2.10× | 5.83× | 14.46 | 3,147,106 |
| noise | stripes | 4 | 3.292 | 2.97× | 8.22× | 15.59 | 3,147,150 |
| noise | stripes | 8 | 3.266 | 2.99× | 8.29× | 17.14 | 3,147,238 |
| noise | stripes | 16 | 4.374 | 2.23× | 6.19× | 22.51 | 3,147,414 |
| 1080p | original | 1 | 21.824 | 0.77× | 1.00× | 16.96 | 21,446 |
| 1080p | paeth | 1 | 16.909 | 1.00× | 1.29× | 16.96 | 21,446 |
| 1080p | rattle-png | 1 | 9.934 | 1.70× | 2.20× | 16.96 | 21,446 |
| 1080p | stripes | 1 | 10.413 | 1.62× | 2.10× | 17.00 | 21,446 |
| 1080p | stripes | 2 | 6.574 | 2.57× | 3.32× | 17.31 | 21,502 |
| 1080p | stripes | 4 | 4.353 | 3.88× | 5.01× | 17.88 | 20,842 |
| 1080p | stripes | 8 | 2.960 | 5.71× | 7.37× | 19.50 | 20,580 |
| 1080p | stripes | 16 | 3.811 | 4.44× | 5.73× | 22.84 | 20,738 |
| 2160p | original | 1 | 95.274 | 0.67× | 1.00× | 64.73 | 60,783 |
| 2160p | paeth | 1 | 63.358 | 1.00× | 1.50× | 64.73 | 60,783 |
| 2160p | rattle-png | 1 | 41.736 | 1.52× | 2.28× | 64.73 | 60,783 |
| 2160p | stripes | 1 | 39.766 | 1.59× | 2.40× | 64.79 | 60,783 |
| 2160p | stripes | 2 | 26.697 | 2.37× | 3.57× | 64.64 | 61,039 |
| 2160p | stripes | 4 | 14.794 | 4.28× | 6.44× | 65.50 | 58,158 |
| 2160p | stripes | 8 | 9.264 | 6.84× | 10.28× | 67.50 | 56,413 |
| 2160p | stripes | 16 | 71.736 | 0.88× | 1.33× | 70.50 | 56,154 |
| photos | original | 1 | 14.734 | 0.71× | 1.00× | 4.94 | 659,586 |
| photos | paeth | 1 | 10.499 | 1.00× | 1.40× | 4.94 | 659,586 |
| photos | rattle-png | 1 | 9.108 | 1.15× | 1.62× | 4.94 | 659,586 |
| photos | stripes | 1 | 9.225 | 1.14× | 1.60× | 4.95 | 659,586 |
| photos | stripes | 2 | 5.517 | 1.90× | 2.67× | 5.26 | 659,594 |
| photos | stripes | 4 | 3.765 | 2.79× | 3.91× | 7.15 | 660,632 |
| photos | stripes | 8 | 3.745 | 2.80× | 3.93× | 9.54 | 662,582 |
| photos | stripes | 16 | 5.220 | 2.01× | 2.82× | 14.02 | 665,278 |

## Split IDAT 4K sweep, 8 rounds

This separate run repeats the gradient alongside both mosaics.
[Raw samples](stripes-grid.csv.gz)

| Group | Scalar filter ms | SIMD filter ms | Filter speedup | zlib ms |
|---|---:|---:|---:|---:|
| grid-rgb | 22.973 | 7.271 | 3.16× | 139.258 |
| grid-rgba | 33.170 | 10.613 | 3.13× | 172.434 |
| 2160p | 31.542 | 9.978 | 3.16× | 28.608 |

| Group | Build | Threads | Encode ms | vs scalar | vs v0.1.0 | RSS MiB | PNG bytes |
|---|---|---:|---:|---:|---:|---:|---:|
| grid-rgb | original | 1 | 261.847 | 0.63× | 1.00× | 76.33 | 14,363,244 |
| grid-rgb | paeth | 1 | 164.046 | 1.00× | 1.60× | 76.33 | 14,363,244 |
| grid-rgb | rattle-png | 1 | 147.155 | 1.11× | 1.78× | 76.34 | 14,363,244 |
| grid-rgb | stripes | 1 | 152.258 | 1.08× | 1.72× | 89.25 | 14,363,244 |
| grid-rgb | stripes | 2 | 80.162 | 2.05× | 3.27× | 69.49 | 14,364,113 |
| grid-rgb | stripes | 4 | 42.626 | 3.85× | 6.14× | 78.24 | 14,364,557 |
| grid-rgb | stripes | 8 | 26.798 | 6.12× | 9.77× | 80.30 | 14,366,383 |
| grid-rgb | stripes | 16 | 24.729 | 6.63× | 10.59× | 74.54 | 14,369,161 |
| grid-rgba | original | 1 | 318.942 | 0.69× | 1.00× | 94.00 | 15,333,794 |
| grid-rgba | paeth | 1 | 221.232 | 1.00× | 1.44× | 94.00 | 15,333,794 |
| grid-rgba | rattle-png | 1 | 191.547 | 1.15× | 1.67× | 94.01 | 15,333,794 |
| grid-rgba | stripes | 1 | 190.467 | 1.16× | 1.67× | 94.00 | 15,333,794 |
| grid-rgba | stripes | 2 | 108.191 | 2.04× | 2.95× | 80.25 | 15,328,857 |
| grid-rgba | stripes | 4 | 63.232 | 3.50× | 5.04× | 92.28 | 15,335,335 |
| grid-rgba | stripes | 8 | 40.752 | 5.43× | 7.83× | 98.01 | 15,339,540 |
| grid-rgba | stripes | 16 | 118.546 | 1.87× | 2.69× | 98.14 | 15,344,498 |
| 2160p | original | 1 | 86.017 | 0.67× | 1.00× | 64.73 | 60,783 |
| 2160p | paeth | 1 | 57.995 | 1.00× | 1.48× | 64.73 | 60,783 |
| 2160p | rattle-png | 1 | 39.243 | 1.48× | 2.19× | 64.73 | 60,783 |
| 2160p | stripes | 1 | 39.367 | 1.47× | 2.19× | 64.79 | 60,783 |
| 2160p | stripes | 2 | 22.480 | 2.58× | 3.83× | 64.75 | 61,039 |
| 2160p | stripes | 4 | 12.369 | 4.69× | 6.95× | 65.50 | 58,158 |
| 2160p | stripes | 8 | 8.033 | 7.22× | 10.71× | 67.50 | 56,413 |
| 2160p | stripes | 16 | 19.842 | 2.92× | 4.34× | 71.43 | 56,154 |

## Earlier single-IDAT prototype

The initial 8-round sweeps used a merged zlib buffer and serial CRC.
At 8 threads the 24 photos averaged 2.399 ms and the 4K gradient took
6.881 ms in the first run. Scalar controls also ran faster in that run.
Use the interleaved framing comparison above to assess the design change.
In the two historical files the driver named `stripes` is the single-IDAT
prototype. [Photos and synthetic inputs](stripes-single.csv.gz) ·
[4K inputs](stripes-single-grid.csv.gz)

The five archives contain 5,700 timed samples across encode and component
measurements. They include input hashes and no image data. Regenerate any
table from the repository root with the corresponding archive path.

```sh
python3 bench/stripes/report.py bench/results/stripes-framing.csv.gz
```
