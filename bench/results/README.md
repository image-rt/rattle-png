# Single-call PNG measurements for v0.1.0

See the [runtime experiments](runtime.md) for the newer CRC and Paeth paths.

On 24 Kodak photographs at fixed Paeth and level 6, rattle-png encoded in
12.34 ms per image versus 58.50 ms for Rust `png`. Its files averaged
1.2% smaller. At level 1 the timings were close (7.83 and 7.64 ms), with
5.7% smaller files for rattle-png. Rust `png` decoded the shared photo
streams fastest at both levels.

The synthetic images change the picture. On the 4K RGBA ramp at level 6,
Rust `png` encoded and decoded faster and wrote smaller files. Rattle's
peak process RSS was 64.73 MiB for encoding and 63.74 MiB for decoding.
The other three codecs stayed below 35 MiB on both operations. For scale,
one raw 4K RGBA image occupies 31.64 MiB. The current Rattle
[encoder](../../pngcodec/src/write.rt) and [decoder](../../pngcodec/src/read.rt)
both retain a full filtered image alongside the pixels. Reducing that
buffer is a clear first target for large-image memory use.

These are local observations from one machine. They describe single calls
with fixed Paeth. Compression levels have different meanings across codecs.
A long-running service, adaptive filtering or other CPUs may give different
rankings. No host image pipeline was timed.

## Reproduce the tables

- Run date 2026-12-19. AMD Ryzen AI MAX+ 395, Linux 7.2.15, logical CPU 12,
  performance governor, ordinary system load, eight interleaved rounds.
- Codec tree at `1d87de9` (v0.1.0), benchmark drivers and runner at
  `b19b19d`. Rattle `3237c1496bb7566637d2bacf51c67d8c984d4e56`,
  whole-program O3 build with the standard target and no processor override.
- Rust 1.99.1 release, `png` 0.18.1, flate2 1.1.11 with miniz_oxide 0.9.1,
  fdeflate 0.3.7. GCC 16.2.1 with O3, system libpng 1.6.59, libspng 0.7.4,
  system zlib 1.4. Python 3.14.10 and ImageMagick 7.1.2-36.
- Three generated fixtures plus Kodak `kodim01.png` through `kodim24.png`,
  each 768×512 or 512×768 RGB8. Only measurements and input hashes are
  included. See the [runner and methodology](../README.md) for generating
  fresh results and interpreting the columns.

[Level 6 samples](level6.csv.gz) · [Level 1 samples](level1.csv.gz)

```sh
python3 bench/report.py bench/results/level6.csv.gz
python3 bench/report.py bench/results/level1.csv.gz
```

## Level 6 · 8 rounds

| Group | Images | Codec | Encode ms | Decode ms | Encode MiB/s | Decode MiB/s | Encode RSS MiB | Decode RSS MiB | PNG bytes/image | PNG/raw |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| noise | 1 | rattle-png | 26.55 | 24.34 | 113.0 | 123.3 | 13.53 | 12.31 | 3,147,060 | 100.042% |
| noise | 1 | image-png | 59.04 | 5.45 | 50.8 | 550.3 | 11.45 | 8.54 | 3,147,315 | 100.050% |
| noise | 1 | libpng | 62.57 | 6.58 | 47.9 | 455.9 | 8.89 | 8.75 | 3,152,388 | 100.212% |
| noise | 1 | libspng | 65.00 | 7.45 | 46.2 | 402.7 | 8.73 | 8.61 | 3,152,388 | 100.212% |
| 1080p | 1 | rattle-png | 20.34 | 17.29 | 388.8 | 457.5 | 16.96 | 16.21 | 21,446 | 0.259% |
| 1080p | 1 | image-png | 10.26 | 10.67 | 771.2 | 741.4 | 10.59 | 10.46 | 10,915 | 0.132% |
| 1080p | 1 | libpng | 23.83 | 25.02 | 332.0 | 316.1 | 10.96 | 10.72 | 10,835 | 0.131% |
| 1080p | 1 | libspng | 28.34 | 25.36 | 279.1 | 311.9 | 10.74 | 10.54 | 10,835 | 0.131% |
| 2160p | 1 | rattle-png | 81.09 | 71.47 | 390.2 | 442.7 | 64.73 | 63.74 | 60,783 | 0.183% |
| 2160p | 1 | image-png | 42.01 | 45.14 | 753.1 | 701.0 | 34.38 | 34.22 | 38,084 | 0.115% |
| 2160p | 1 | libpng | 95.22 | 100.61 | 332.3 | 314.5 | 34.73 | 34.47 | 38,147 | 0.115% |
| 2160p | 1 | libspng | 115.39 | 102.63 | 274.2 | 308.3 | 34.57 | 34.35 | 38,147 | 0.115% |
| photos | 24 | rattle-png | 12.34 | 7.55 | 91.2 | 149.1 | 4.94 | 3.90 | 659,586 | 55.914% |
| photos | 24 | image-png | 58.50 | 4.50 | 19.2 | 250.2 | 4.80 | 4.31 | 667,781 | 56.609% |
| photos | 24 | libpng | 81.55 | 7.21 | 13.8 | 156.0 | 4.64 | 4.55 | 673,323 | 57.078% |
| photos | 24 | libspng | 82.17 | 7.29 | 13.7 | 154.4 | 4.48 | 4.40 | 673,323 | 57.078% |

## Level 1 · 8 rounds

| Group | Images | Codec | Encode ms | Decode ms | Encode MiB/s | Decode MiB/s | Encode RSS MiB | Decode RSS MiB | PNG bytes/image | PNG/raw |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| noise | 1 | rattle-png | 23.86 | 23.29 | 125.7 | 128.8 | 12.64 | 12.31 | 3,147,060 | 100.042% |
| noise | 1 | image-png | 10.36 | 5.37 | 289.6 | 559.1 | 11.46 | 8.55 | 3,149,737 | 100.127% |
| noise | 1 | libpng | 58.74 | 6.33 | 51.1 | 474.0 | 8.89 | 8.78 | 3,152,383 | 100.212% |
| noise | 1 | libspng | 60.03 | 7.34 | 50.0 | 408.6 | 8.71 | 8.60 | 3,152,383 | 100.212% |
| 1080p | 1 | rattle-png | 13.77 | 17.63 | 574.5 | 448.8 | 16.51 | 16.26 | 13,306 | 0.160% |
| 1080p | 1 | image-png | 2.17 | 10.84 | 3648.8 | 729.4 | 10.66 | 10.50 | 44,717 | 0.539% |
| 1080p | 1 | libpng | 16.26 | 15.32 | 486.4 | 516.4 | 10.99 | 10.74 | 39,230 | 0.473% |
| 1080p | 1 | libspng | 19.79 | 15.65 | 399.7 | 505.6 | 10.82 | 10.61 | 39,230 | 0.473% |
| 2160p | 1 | rattle-png | 62.00 | 78.43 | 510.4 | 403.4 | 64.06 | 63.96 | 43,328 | 0.131% |
| 2160p | 1 | image-png | 9.38 | 45.92 | 3372.4 | 689.1 | 34.66 | 34.32 | 165,959 | 0.500% |
| 2160p | 1 | libpng | 70.09 | 63.18 | 451.4 | 500.8 | 34.65 | 34.59 | 151,520 | 0.457% |
| 2160p | 1 | libspng | 86.76 | 63.33 | 364.7 | 499.6 | 34.51 | 34.46 | 151,520 | 0.457% |
| photos | 24 | rattle-png | 7.83 | 7.49 | 143.6 | 150.1 | 4.19 | 3.94 | 683,210 | 57.916% |
| photos | 24 | image-png | 7.64 | 4.47 | 147.3 | 251.7 | 4.91 | 4.33 | 724,761 | 61.439% |
| photos | 24 | libpng | 16.24 | 7.05 | 69.3 | 159.6 | 4.66 | 4.57 | 694,448 | 58.869% |
| photos | 24 | libspng | 16.53 | 7.29 | 68.0 | 154.4 | 4.50 | 4.43 | 694,448 | 58.869% |
