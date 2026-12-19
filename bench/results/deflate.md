# Single-threaded DEFLATE for PNG

**The fastest practical choice depends on the image.** For ordinary photos,
existing level 1 already cut mean encode time from 8.494 to 3.112 ms
relative to level 6, with files 3.58% larger. The experimental `stride`
policy reduced it further to 2.370 ms and used 4.18 MiB peak RSS. Files
grew 5.96% against level 6 or 2.30% against level 1.

On a five-row repeating pattern, that same policy produced a **1,472,339
byte** PNG where level 6 needed only **28,073 bytes**. This result rules
out a blanket switch to fixed-stride search. The public library, CLI and
their compression levels are unchanged.

## Findings

- **Photos**. On all 24 Kodak photos, `stride` beat levels 1 and 6 in
  per-photo median latency in both sweeps. The full PNG speedups against
  level 6 were 3.58× and 3.53×. Both sweeps gave 1.31× against level 1.
  The `plain` control ran even faster on photos but turned a 60,783 byte
  4K gradient into a 4,156,021 byte PNG.
- **Long runs**. Adding one index entry at the end of a match reduced the
  4K gradient from 155,364 bytes with `quick` to 38,724 with `stride`.
  Existing level 3 produced the smallest file in this group at 38,033
  bytes. The fastest isolated compressor need not win on complete PNGs.
  In the follow-up, `carry` took 4.151 ms for zlib versus 41.214 ms at
  level 6, a 9.93× ratio. The full encode speedup was **2.75×**.
- **Repeating rows**. A full DEFLATE copy advances by 258 bytes, shifting an
  eight-byte sampling grid by two. Retrying the last distance after a full
  copy lets `carry` continue even if the new position has no useful entry.
  Compare it directly with `seeded`, which already searches adjacent keys.
  The five-row image shrank from 68,768 to 29,838 bytes and time fell from
  0.942 to 0.736 ms. Level 6 took 3.021 ms. On photos `carry` took 3.213 ms
  against 3.121 ms for level 1 and produced slightly larger files.
- **Transparent tiles**. On the generated RGBA tiles, `carry` encoded in
  1.365 ms and used 156,613 bytes. Level 1 took 1.476 ms and 157,113 bytes.
  The difference is small on a shared machine. Fixed-stride search missed
  repeats and needed 498,805 bytes.

For the stable interface, use level 1 when photo latency matters and level 6
when the smaller photo output warrants more CPU. The experiments suggest
testing content selection on a separate corpus before exposing any new
policy. [Source, policy definitions, proof boundaries and commands](../photo/README.md)

## Method

A Linux perf profile of 32 level 6 zlib calls on Paeth-filtered `kodim01`
sampled user cycles every 40,000 events. Of 9,705 samples, 41.75% landed in
`plan_long`, 11.88% in `follow`, 10.43% in `put_pairs` and 10.38% in
`Links::add`. This motivated measuring the cost of planning and searching
separately from filtering. The profile covers one photograph.

All four runs used one logical CPU (12) on a shared AMD Ryzen AI Max+ 395
running Linux x86-64, AVX2 build. A fresh process loads its input, waits
for a start signal, times one operation and waits again before exporting
bytes. Each policy rotates through each position once per 13-round sweep
and twice in the 10-round follow-up. Compare times within a table. Host
load varied across runs. No samples were discarded.

- The zlib column times a call on prefiltered rows, including allocation
  and Adler-32. PNG time includes filtering, compression, framing and CRC.
  The two operations were timed separately. Peak MiB is whole-process
  Linux VmHWM for encoding before output I/O, including input.
- Values are medians per image, then arithmetic means across images.
  Ratios use the unrounded means. Size is the full PNG byte count.
- Each driver first passes a zlib bound check, exact PNG and compressed
  payload comparison, independent inflation, CRC and row checks, and a
  Rust png decode. Each timed output must match the preflight digest.
  Input and output hashes of the shared controls matched across sweeps.
- Photos are 24 RGB8 Kodak images at 768×512 or 512×768. Generated cases
  include 1024×1024 RGB noise, 1080p and 2160p RGBA ramps, two RGB band
  widths, RGBA tiles alternating with transparent regions, and five RGB
  rows repeated 100 times. The stress inputs were added after tuning the
  initial policies. The five-row result motivated `carry`, so its re-test
  measures the fix on a known case.

## Data

The archives contain **13,578 timed calls**. The initial policies were
measured at `75785a6` with the stress generator added in `1c5a22b`.
The follow-up uses the distance reuse policy from `7a892c1`. Regenerate a
table with `python3 bench/photo/report.py bench/results/deflate.csv.gz`
or another archive below.

## Initial sweep

[Raw samples](deflate.csv.gz)

### noise (1 image, 13 rounds)

| Policy | zlib ms | PNG ms | PNG vs L6 | PNG vs L1 | Peak MiB | PNG bytes | Size vs L6 |
|---|---:|---:|---:|---:|---:|---:|---:|
| level-1 | 3.474 | 6.224 | 1.49× | 1.00× | 12.64 | 3,147,060 | +0.00% |
| level-2 | 3.452 | 6.414 | 1.44× | 0.97× | 12.86 | 3,147,060 | +0.00% |
| level-3 | 10.607 | 13.575 | 0.68× | 0.46× | 13.02 | 3,147,060 | +0.00% |
| level-6 | 6.504 | 9.262 | 1.00× | 0.67× | 13.53 | 3,147,060 | +0.00% |
| literals | 3.034 | 5.562 | 1.67× | 1.12× | 12.65 | 3,147,060 | +0.00% |
| sampled | 4.369 | 7.256 | 1.28× | 0.86× | 12.66 | 3,147,060 | +0.00% |
| sparse | 3.554 | 6.352 | 1.46× | 0.98× | 12.67 | 3,147,060 | +0.00% |
| plain | 2.483 | 5.456 | 1.70× | 1.14× | 12.52 | 3,147,060 | +0.00% |
| dense | 4.261 | 6.972 | 1.33× | 0.89× | 12.59 | 3,147,060 | +0.00% |
| quick | 2.916 | 5.935 | 1.56× | 1.05× | 12.59 | 3,147,060 | +0.00% |
| phased | 3.236 | 6.208 | 1.49× | 1.00× | 12.59 | 3,147,060 | +0.00% |
| seeded | 3.248 | 6.136 | 1.51× | 1.01× | 12.59 | 3,147,060 | +0.00% |
| stride | 2.947 | 5.790 | 1.60× | 1.07× | 12.59 | 3,147,060 | +0.00% |

### 1080p (1 image, 13 rounds)

| Policy | zlib ms | PNG ms | PNG vs L6 | PNG vs L1 | Peak MiB | PNG bytes | Size vs L6 |
|---|---:|---:|---:|---:|---:|---:|---:|
| level-1 | 1.096 | 4.237 | 3.39× | 1.00× | 16.52 | 13,306 | -37.96% |
| level-2 | 1.149 | 4.356 | 3.30× | 0.97× | 16.55 | 13,289 | -38.04% |
| level-3 | 1.427 | 4.208 | 3.41× | 1.01× | 16.67 | 10,821 | -49.54% |
| level-6 | 11.390 | 14.367 | 1.00× | 0.29× | 16.97 | 21,446 | +0.00% |
| literals | 11.539 | 15.319 | 0.94× | 0.28× | 18.46 | 1,039,459 | +4746.87% |
| sampled | 1.238 | 4.603 | 3.12× | 0.92× | 16.54 | 40,862 | +90.53% |
| sparse | 1.101 | 4.393 | 3.27× | 0.96× | 16.55 | 40,827 | +90.37% |
| plain | 10.472 | 14.310 | 1.00× | 0.30× | 18.34 | 1,039,459 | +4746.87% |
| dense | 1.060 | 4.393 | 3.27× | 0.96× | 16.53 | 41,289 | +92.53% |
| quick | 0.946 | 4.313 | 3.33× | 0.98× | 16.52 | 41,168 | +91.96% |
| phased | 0.938 | 3.951 | 3.64× | 1.07× | 16.52 | 39,691 | +85.07% |
| seeded | 0.928 | 4.157 | 3.46× | 1.02× | 16.42 | 11,078 | -48.34% |
| stride | 0.894 | 4.100 | 3.50× | 1.03× | 16.42 | 11,186 | -47.84% |

### 2160p (1 image, 13 rounds)

| Policy | zlib ms | PNG ms | PNG vs L6 | PNG vs L1 | Peak MiB | PNG bytes | Size vs L6 |
|---|---:|---:|---:|---:|---:|---:|---:|
| level-1 | 5.278 | 17.701 | 3.20× | 1.00× | 64.07 | 43,328 | -28.72% |
| level-2 | 5.267 | 18.223 | 3.11× | 0.97× | 64.25 | 43,301 | -28.76% |
| level-3 | 5.866 | 18.583 | 3.05× | 0.95× | 64.34 | 38,033 | -37.43% |
| level-6 | 38.363 | 56.611 | 1.00× | 0.31× | 64.73 | 60,783 | +0.00% |
| literals | 43.005 | 62.610 | 0.90× | 0.28× | 71.89 | 4,156,021 | +6737.47% |
| sampled | 5.097 | 17.566 | 3.22× | 1.01× | 64.39 | 154,259 | +153.79% |
| sparse | 5.126 | 18.474 | 3.06× | 0.96× | 64.40 | 154,672 | +154.47% |
| plain | 38.707 | 54.233 | 1.04× | 0.33× | 71.76 | 4,156,021 | +6737.47% |
| dense | 4.887 | 17.544 | 3.23× | 1.01× | 64.32 | 155,141 | +155.24% |
| quick | 4.121 | 17.250 | 3.28× | 1.03× | 64.32 | 155,364 | +155.60% |
| phased | 5.437 | 17.764 | 3.19× | 1.00× | 64.33 | 152,532 | +150.95% |
| seeded | 4.824 | 17.603 | 3.22× | 1.01× | 63.98 | 38,509 | -36.65% |
| stride | 4.734 | 17.814 | 3.18× | 0.99× | 63.98 | 38,724 | -36.29% |

### photos (24 images, 13 rounds)

| Policy | zlib ms | PNG ms | PNG vs L6 | PNG vs L1 | Peak MiB | PNG bytes | Size vs L6 |
|---|---:|---:|---:|---:|---:|---:|---:|
| level-1 | 2.419 | 3.112 | 2.73× | 1.00× | 4.20 | 683,210 | +3.58% |
| level-2 | 3.062 | 3.765 | 2.26× | 0.83× | 4.42 | 681,453 | +3.32% |
| level-3 | 5.984 | 6.713 | 1.27× | 0.46× | 4.56 | 678,000 | +2.79% |
| level-6 | 7.790 | 8.494 | 1.00× | 0.37× | 4.94 | 659,586 | +0.00% |
| literals | 1.828 | 2.505 | 3.39× | 1.24× | 4.24 | 696,245 | +5.56% |
| sampled | 2.600 | 3.238 | 2.62× | 0.96× | 4.26 | 702,995 | +6.58% |
| sparse | 1.967 | 2.640 | 3.22× | 1.18× | 4.26 | 699,547 | +6.06% |
| plain | 1.523 | 2.187 | 3.88× | 1.42× | 4.11 | 697,055 | +5.68% |
| dense | 2.437 | 3.126 | 2.72× | 1.00× | 4.19 | 703,203 | +6.61% |
| quick | 1.695 | 2.372 | 3.58× | 1.31× | 4.18 | 699,517 | +6.05% |
| phased | 2.226 | 2.894 | 2.93× | 1.08× | 4.17 | 691,658 | +4.86% |
| seeded | 2.443 | 3.091 | 2.75× | 1.01× | 4.15 | 686,829 | +4.13% |
| stride | 1.722 | 2.370 | 3.58× | 1.31× | 4.18 | 698,892 | +5.96% |

## Initial stress inputs

[Raw samples](deflate-stress.csv.gz)

### bands-1021 (1 image, 13 rounds)

| Policy | zlib ms | PNG ms | PNG vs L6 | PNG vs L1 | Peak MiB | PNG bytes | Size vs L6 |
|---|---:|---:|---:|---:|---:|---:|---:|
| level-1 | 0.173 | 0.491 | 3.60× | 1.00× | 3.55 | 6,772 | -23.27% |
| level-2 | 0.175 | 0.488 | 3.62× | 1.01× | 3.61 | 6,772 | -23.27% |
| level-3 | 0.283 | 0.589 | 3.00× | 0.83× | 3.73 | 5,087 | -42.36% |
| level-6 | 1.447 | 1.767 | 1.00× | 0.28× | 4.10 | 8,826 | +0.00% |
| literals | 1.491 | 1.937 | 0.91× | 0.25× | 4.21 | 198,777 | +2152.18% |
| sampled | 0.150 | 0.491 | 3.60× | 1.00× | 3.55 | 10,550 | +19.53% |
| sparse | 0.159 | 0.480 | 3.68× | 1.02× | 3.55 | 11,143 | +26.25% |
| plain | 1.316 | 1.782 | 0.99× | 0.28× | 4.09 | 198,790 | +2152.32% |
| dense | 0.137 | 0.460 | 3.84× | 1.07× | 3.53 | 10,925 | +23.78% |
| quick | 0.142 | 0.453 | 3.90× | 1.08× | 3.52 | 11,648 | +31.97% |
| phased | 0.153 | 0.472 | 3.74× | 1.04× | 3.52 | 11,714 | +32.72% |
| seeded | 0.155 | 0.477 | 3.71× | 1.03× | 3.51 | 5,720 | -35.19% |
| stride | 0.142 | 0.463 | 3.82× | 1.06× | 3.50 | 5,720 | -35.19% |

### bands-1024 (1 image, 13 rounds)

| Policy | zlib ms | PNG ms | PNG vs L6 | PNG vs L1 | Peak MiB | PNG bytes | Size vs L6 |
|---|---:|---:|---:|---:|---:|---:|---:|
| level-1 | 0.174 | 0.491 | 3.69× | 1.00× | 3.56 | 6,786 | -18.82% |
| level-2 | 0.177 | 0.494 | 3.67× | 1.00× | 3.62 | 6,786 | -18.82% |
| level-3 | 0.289 | 0.614 | 2.96× | 0.80× | 3.74 | 5,097 | -39.02% |
| level-6 | 1.496 | 1.815 | 1.00× | 0.27× | 4.11 | 8,359 | +0.00% |
| literals | 1.502 | 1.945 | 0.93× | 0.25× | 4.22 | 199,367 | +2285.06% |
| sampled | 0.156 | 0.476 | 3.81× | 1.03× | 3.56 | 10,954 | +31.04% |
| sparse | 0.160 | 0.466 | 3.90× | 1.06× | 3.56 | 11,055 | +32.25% |
| plain | 1.317 | 1.764 | 1.03× | 0.28× | 4.10 | 199,380 | +2285.21% |
| dense | 0.136 | 0.476 | 3.81× | 1.03× | 3.54 | 11,407 | +36.46% |
| quick | 0.146 | 0.466 | 3.90× | 1.06× | 3.54 | 11,540 | +38.05% |
| phased | 0.154 | 0.468 | 3.88× | 1.05× | 3.54 | 11,664 | +39.54% |
| seeded | 0.160 | 0.484 | 3.75× | 1.02× | 3.52 | 5,734 | -31.40% |
| stride | 0.144 | 0.454 | 4.00× | 1.08× | 3.52 | 5,745 | -31.27% |

### tiles (1 image, 13 rounds)

| Policy | zlib ms | PNG ms | PNG vs L6 | PNG vs L1 | Peak MiB | PNG bytes | Size vs L6 |
|---|---:|---:|---:|---:|---:|---:|---:|
| level-1 | 0.534 | 1.003 | 3.08× | 1.00× | 5.11 | 157,113 | +2.35% |
| level-2 | 0.473 | 0.992 | 3.12× | 1.01× | 5.18 | 157,067 | +2.32% |
| level-3 | 0.785 | 1.289 | 2.40× | 0.78× | 5.34 | 155,715 | +1.44% |
| level-6 | 2.631 | 3.094 | 1.00× | 0.32× | 5.62 | 153,502 | +0.00% |
| literals | 4.846 | 6.028 | 0.51× | 0.17× | 7.68 | 1,586,517 | +933.55% |
| sampled | 0.574 | 1.197 | 2.58× | 0.84× | 5.18 | 264,469 | +72.29% |
| sparse | 0.913 | 1.592 | 1.94× | 0.63× | 5.60 | 479,417 | +212.32% |
| plain | 2.865 | 4.078 | 0.76× | 0.25× | 7.66 | 1,640,586 | +968.77% |
| dense | 0.542 | 1.165 | 2.66× | 0.86× | 5.10 | 264,469 | +72.29% |
| quick | 0.686 | 1.354 | 2.28× | 0.74× | 5.52 | 480,217 | +212.84% |
| phased | 0.383 | 0.927 | 3.34× | 1.08× | 5.06 | 161,244 | +5.04% |
| seeded | 0.409 | 0.910 | 3.40× | 1.10× | 5.05 | 158,914 | +3.53% |
| stride | 0.704 | 1.336 | 2.32× | 0.75× | 5.55 | 498,805 | +224.95% |

### periodic (1 image, 13 rounds)

| Policy | zlib ms | PNG ms | PNG vs L6 | PNG vs L1 | Peak MiB | PNG bytes | Size vs L6 |
|---|---:|---:|---:|---:|---:|---:|---:|
| level-1 | 0.212 | 0.548 | 3.45× | 1.00× | 3.58 | 43,102 | +53.54% |
| level-2 | 0.229 | 0.531 | 3.56× | 1.03× | 3.65 | 42,347 | +50.85% |
| level-3 | 0.452 | 0.752 | 2.52× | 0.73× | 3.88 | 41,918 | +49.32% |
| level-6 | 1.571 | 1.891 | 1.00× | 0.29× | 4.10 | 28,073 | +0.00% |
| literals | 0.962 | 1.921 | 0.98× | 0.29× | 6.36 | 1,496,178 | +5229.60% |
| sampled | 0.269 | 0.620 | 3.05× | 0.88× | 3.78 | 88,552 | +215.43% |
| sparse | 1.773 | 2.713 | 0.70× | 0.20× | 6.34 | 1,472,339 | +5144.68% |
| plain | 0.744 | 1.661 | 1.14× | 0.33× | 6.23 | 1,496,178 | +5229.60% |
| dense | 0.258 | 0.620 | 3.05× | 0.88× | 3.71 | 89,072 | +217.29% |
| quick | 1.551 | 2.506 | 0.75× | 0.22× | 6.26 | 1,472,339 | +5144.68% |
| phased | 0.265 | 0.615 | 3.07× | 0.89× | 3.65 | 68,820 | +145.15% |
| seeded | 0.267 | 0.598 | 3.16× | 0.91× | 3.65 | 68,768 | +144.96% |
| stride | 1.564 | 2.510 | 0.75× | 0.22× | 6.26 | 1,472,339 | +5144.68% |

## Distance reuse

[Raw samples](deflate-carry.csv.gz)

### noise (1 image, 10 rounds)

| Policy | zlib ms | PNG ms | PNG vs L6 | PNG vs L1 | Peak MiB | PNG bytes | Size vs L6 |
|---|---:|---:|---:|---:|---:|---:|---:|
| level-1 | 2.980 | 5.842 | 1.34× | 1.00× | 12.64 | 3,147,060 | +0.00% |
| level-6 | 5.204 | 7.856 | 1.00× | 0.74× | 13.53 | 3,147,060 | +0.00% |
| stride | 2.017 | 4.913 | 1.60× | 1.19× | 12.59 | 3,147,060 | +0.00% |
| seeded | 2.375 | 4.843 | 1.62× | 1.21× | 12.59 | 3,147,060 | +0.00% |
| carry | 2.904 | 4.646 | 1.69× | 1.26× | 12.59 | 3,147,060 | +0.00% |

### 1080p (1 image, 10 rounds)

| Policy | zlib ms | PNG ms | PNG vs L6 | PNG vs L1 | Peak MiB | PNG bytes | Size vs L6 |
|---|---:|---:|---:|---:|---:|---:|---:|
| level-1 | 0.680 | 2.831 | 3.44× | 1.00× | 16.52 | 13,306 | -37.96% |
| level-6 | 8.056 | 9.740 | 1.00× | 0.29× | 16.97 | 21,446 | +0.00% |
| stride | 0.568 | 3.267 | 2.98× | 0.87× | 16.42 | 11,186 | -47.84% |
| seeded | 0.656 | 2.755 | 3.54× | 1.03× | 16.42 | 11,078 | -48.34% |
| carry | 0.650 | 2.661 | 3.66× | 1.06× | 16.43 | 11,002 | -48.70% |

### 2160p (1 image, 10 rounds)

| Policy | zlib ms | PNG ms | PNG vs L6 | PNG vs L1 | Peak MiB | PNG bytes | Size vs L6 |
|---|---:|---:|---:|---:|---:|---:|---:|
| level-1 | 4.104 | 17.883 | 2.71× | 1.00× | 64.06 | 43,328 | -28.72% |
| level-6 | 41.214 | 48.405 | 1.00× | 0.37× | 64.73 | 60,783 | +0.00% |
| stride | 3.713 | 13.238 | 3.66× | 1.35× | 63.98 | 38,724 | -36.29% |
| seeded | 3.763 | 17.021 | 2.84× | 1.05× | 63.98 | 38,509 | -36.65% |
| carry | 4.151 | 17.615 | 2.75× | 1.02× | 63.99 | 38,365 | -36.88% |

### photos (24 images, 10 rounds)

| Policy | zlib ms | PNG ms | PNG vs L6 | PNG vs L1 | Peak MiB | PNG bytes | Size vs L6 |
|---|---:|---:|---:|---:|---:|---:|---:|
| level-1 | 2.416 | 3.121 | 2.70× | 1.00× | 4.20 | 683,210 | +3.58% |
| level-6 | 7.894 | 8.440 | 1.00× | 0.37× | 4.94 | 659,586 | +0.00% |
| stride | 1.756 | 2.389 | 3.53× | 1.31× | 4.18 | 698,892 | +5.96% |
| seeded | 2.509 | 3.204 | 2.63× | 0.97× | 4.16 | 686,829 | +4.13% |
| carry | 2.519 | 3.213 | 2.63× | 0.97× | 4.16 | 686,829 | +4.13% |

## Distance reuse on stress inputs

[Raw samples](deflate-carry-stress.csv.gz)

### bands-1021 (1 image, 10 rounds)

| Policy | zlib ms | PNG ms | PNG vs L6 | PNG vs L1 | Peak MiB | PNG bytes | Size vs L6 |
|---|---:|---:|---:|---:|---:|---:|---:|
| level-1 | 0.229 | 0.749 | 3.70× | 1.00× | 3.55 | 6,772 | -23.27% |
| level-6 | 2.202 | 2.775 | 1.00× | 0.27× | 4.10 | 8,826 | +0.00% |
| stride | 0.200 | 0.727 | 3.82× | 1.03× | 3.51 | 5,720 | -35.19% |
| seeded | 0.212 | 0.711 | 3.90× | 1.05× | 3.51 | 5,720 | -35.19% |
| carry | 0.215 | 0.716 | 3.87× | 1.05× | 3.51 | 5,720 | -35.19% |

### bands-1024 (1 image, 10 rounds)

| Policy | zlib ms | PNG ms | PNG vs L6 | PNG vs L1 | Peak MiB | PNG bytes | Size vs L6 |
|---|---:|---:|---:|---:|---:|---:|---:|
| level-1 | 0.236 | 0.756 | 3.78× | 1.00× | 3.56 | 6,786 | -18.82% |
| level-6 | 2.307 | 2.856 | 1.00× | 0.26× | 4.11 | 8,359 | +0.00% |
| stride | 0.207 | 0.745 | 3.83× | 1.01× | 3.52 | 5,745 | -31.27% |
| seeded | 0.217 | 0.730 | 3.91× | 1.04× | 3.52 | 5,734 | -31.40% |
| carry | 0.217 | 0.741 | 3.85× | 1.02× | 3.52 | 5,734 | -31.40% |

### tiles (1 image, 10 rounds)

| Policy | zlib ms | PNG ms | PNG vs L6 | PNG vs L1 | Peak MiB | PNG bytes | Size vs L6 |
|---|---:|---:|---:|---:|---:|---:|---:|
| level-1 | 0.657 | 1.476 | 3.31× | 1.00× | 5.11 | 157,113 | +2.35% |
| level-6 | 4.153 | 4.892 | 1.00× | 0.30× | 5.62 | 153,502 | +0.00% |
| stride | 1.060 | 2.054 | 2.38× | 0.72× | 5.55 | 498,805 | +224.95% |
| seeded | 0.595 | 1.397 | 3.50× | 1.06× | 5.06 | 158,914 | +3.53% |
| carry | 0.583 | 1.365 | 3.58× | 1.08× | 5.06 | 156,613 | +2.03% |

### periodic (1 image, 10 rounds)

| Policy | zlib ms | PNG ms | PNG vs L6 | PNG vs L1 | Peak MiB | PNG bytes | Size vs L6 |
|---|---:|---:|---:|---:|---:|---:|---:|
| level-1 | 0.326 | 0.852 | 3.54× | 1.00× | 3.58 | 43,102 | +53.54% |
| level-6 | 2.611 | 3.021 | 1.00× | 0.28× | 4.10 | 28,073 | +0.00% |
| stride | 2.534 | 3.921 | 0.77× | 0.22× | 6.26 | 1,472,339 | +5144.68% |
| seeded | 0.421 | 0.942 | 3.21× | 0.91× | 3.65 | 68,768 | +144.96% |
| carry | 0.257 | 0.736 | 4.10× | 1.16× | 3.45 | 29,838 | +6.29% |
