# How much faster can the verified PNG paths run?

The two default changes together cut average single-photo latency from
11.638 to 7.623 ms for encoding and from 6.498 to 2.657 ms for decoding.
Those are **1.53× and 2.45×** on this workload. All default PNG bytes and
decoded pixels matched the original. Peak process RSS barely moved.
The experiment found two places where a factor of ten was achievable.

- **One operation.** On 3 MiB of RGB noise, CRC-32 alone went from 16.427
  to 0.915 ms (17.95×). On the same input a complete PNG decode improved
  4.09×. CRC cost depends on compressed bytes, so the effect was much
  smaller on highly compressible gradients.
- **Many independent images.** With 16 workers the new code completed
  96 photo encodes in 81.7 ms and decodes in 55.5 ms, respectively 15.69×
  and 14.54× faster than sequential execution of the original. At equal
  concurrency the gains over the original 16 workers were 1.25× and 1.33×.
  Parallelism uses more CPU and memory. The benchmark runs concurrent processes
  outside the library. A single codec call remains single-threaded.

## Changes and controls

| Build | Change |
|---|---|
| `original` | Baseline codec from v0.1.0 with a CRC timer added in `fd345f6` |
| `byte` | One lookup per byte, as in `275129b` |
| `four` | Four independent lookup contributions per block, `4415018` |
| `sliced` | Eight contributions for inputs of at least 4096 bytes, `4dd570e` |
| `paeth` | Slicing plus two Paeth thresholds, the default in `66c8acd` |
| `avx512` | Same PNG code with Rattle's optional assembly zlib variant |

The [CRC proof](../../png/proofs/Slicing.antt) derives the lookup and
block formulas from the original bit recurrence. Tables are generated
locally. Below 512 bytes the implementation skips table setup entirely.
The [Paeth predictor](../../png/src/predict.rt) compares three times the
corner sample with the two trisection thresholds. AnTT checks this against
the original distance formula, including ties. Neither change extends the
existing proof to a full PNG round trip.

A separate Linux perf profile of `kodim01` used 16 calls per operation
and sampled user cycles every 50,000 events. The original CRC function
accounted for about 28% of encode samples and 59% of decode samples.
The new large-buffer CRC loop accounted for about 3% and 17%. The largest
named compression cost was `deflate::planned::plan_long` (35% of encode).
`inflate::symbols::fast` accounted for 33% of decode. Inlining puts several
other costs together under `driver::main`. These percentages are indicative
and specific to this image.

## Run the experiment

Use the [build prerequisites](../../README.md#build-and-test), a full Git
clone with the revisions above, tar and GNU coreutils. Historical packages
are extracted in a temporary directory and built alongside the working
tree. The working tree supplies the `paeth` variant. To reproduce its
recorded code, use the commit containing this report.

```sh
python3 bench/build_compare.py
python3 bench/compare.py --smoke --rounds 2 --output .work/smoke.csv
python3 bench/delta.py .work/smoke.csv
```

For the complete run use an x86-64-v4 processor with AVX-512 VBMI, VBMI2,
VNNI and VPOPCNTDQ. Omit both `--avx512` flags on other machines.
Adjust the CPU set, worker count and temporary storage to local capacity.
ImageMagick 7 reads trusted photos before timing.

```sh
python3 bench/build_compare.py --avx512
TMPDIR=/dev/shm taskset -c 0-15 python3 bench/compare.py \
  --photos /path/to/kodak --cpu 12 --rounds 8 --workers 16 \
  --avx512 --intermediate byte four --output .work/runtime.csv
python3 bench/delta.py .work/runtime.csv
```

## Sample definitions

This run used the same [host and images](README.md#reproduce-the-tables)
as the first comparison, with a fresh interleaved baseline. All builds
used fixed Paeth and level 6. For each image we took the median over eight
rounds, then averaged over images. Single-call timings use logical CPU 12
and the [in-memory protocol](../README.md#what-the-numbers-mean). Every
decoder received the same Python zlib stream. AVX-512 produced different
compressed bytes on photos, so we checked identical inflated scanlines
and framing before using its own output hash. This option only affects
the benchmark build when explicitly enabled.

Batch rows show median wall-clock milliseconds for the entire batch.
The 24 Kodak photos were each processed four times per batch on CPUs 0–15,
one hardware thread per physical core. The runner includes worker launch,
process startup, input reads and output writes to tmpfs. It checks every
output hash after timing. Batch peak RSS was not collected. The 1,824
[recorded samples](runtime.csv.gz) include 1,760 individual calls and
64 batches. All ratios use the corresponding original one-worker result.

```sh
python3 bench/delta.py bench/results/runtime.csv.gz
```

| Group | Op | Build | Workers | ms | Speedup | RSS MiB | Output bytes |
|---|---|---|---:|---:|---:|---:|---:|
| 1080p | decode | avx512 | 1 | 10.251 | 1.45× | 16.21 | 8,294,400 |
| 1080p | decode | original | 1 | 14.860 | 1.00× | 16.21 | 8,294,400 |
| 1080p | decode | paeth | 1 | 10.327 | 1.44× | 16.21 | 8,294,400 |
| 1080p | decode | sliced | 1 | 14.824 | 1.00× | 16.21 | 8,294,400 |
| 1080p | encode | avx512 | 1 | 14.359 | 1.41× | 17.00 | 21,446 |
| 1080p | encode | original | 1 | 20.284 | 1.00× | 16.97 | 21,446 |
| 1080p | encode | paeth | 1 | 14.452 | 1.40× | 16.96 | 21,446 |
| 1080p | encode | sliced | 1 | 20.149 | 1.01× | 16.97 | 21,446 |
| 2160p | decode | avx512 | 1 | 40.749 | 1.45× | 63.75 | 33,177,600 |
| 2160p | decode | original | 1 | 59.019 | 1.00× | 63.75 | 33,177,600 |
| 2160p | decode | paeth | 1 | 41.622 | 1.42× | 63.75 | 33,177,600 |
| 2160p | decode | sliced | 1 | 59.025 | 1.00× | 63.76 | 33,177,600 |
| 2160p | encode | avx512 | 1 | 57.992 | 1.41× | 64.77 | 60,783 |
| 2160p | encode | original | 1 | 81.965 | 1.00× | 64.73 | 60,783 |
| 2160p | encode | paeth | 1 | 59.093 | 1.39× | 64.73 | 60,783 |
| 2160p | encode | sliced | 1 | 81.590 | 1.00× | 64.73 | 60,783 |
| batch | decode | original | 1 | 806.950 | 1.00× | — | — |
| batch | decode | original | 16 | 73.723 | 10.95× | — | — |
| batch | decode | paeth | 1 | 388.328 | 2.08× | — | — |
| batch | decode | paeth | 16 | 55.509 | 14.54× | — | — |
| batch | encode | original | 1 | 1282.053 | 1.00× | — | — |
| batch | encode | original | 16 | 102.480 | 12.51× | — | — |
| batch | encode | paeth | 1 | 878.910 | 1.46× | — | — |
| batch | encode | paeth | 16 | 81.719 | 15.69× | — | — |
| noise | crc32 | byte | 1 | 4.738 | 3.47× | 3.30 | 4 |
| noise | crc32 | four | 1 | 1.723 | 9.53× | 3.30 | 4 |
| noise | crc32 | original | 1 | 16.427 | 1.00× | 3.30 | 4 |
| noise | crc32 | sliced | 1 | 0.915 | 17.95× | 3.31 | 4 |
| noise | decode | avx512 | 1 | 5.444 | 4.11× | 12.32 | 3,145,728 |
| noise | decode | original | 1 | 22.385 | 1.00× | 12.32 | 3,145,728 |
| noise | decode | paeth | 1 | 5.472 | 4.09× | 12.32 | 3,145,728 |
| noise | decode | sliced | 1 | 6.878 | 3.25× | 12.33 | 3,145,728 |
| noise | encode | avx512 | 1 | 8.201 | 3.17× | 13.57 | 3,147,060 |
| noise | encode | original | 1 | 26.020 | 1.00× | 13.54 | 3,147,060 |
| noise | encode | paeth | 1 | 8.476 | 3.07× | 13.53 | 3,147,060 |
| noise | encode | sliced | 1 | 10.650 | 2.44× | 13.54 | 3,147,060 |
| photos | decode | avx512 | 1 | 2.646 | 2.46× | 3.90 | 1,179,648 |
| photos | decode | original | 1 | 6.498 | 1.00× | 3.90 | 1,179,648 |
| photos | decode | paeth | 1 | 2.657 | 2.45× | 3.90 | 1,179,648 |
| photos | decode | sliced | 1 | 3.247 | 2.00× | 3.91 | 1,179,648 |
| photos | encode | avx512 | 1 | 6.005 | 1.94× | 4.96 | 659,477 |
| photos | encode | original | 1 | 11.638 | 1.00× | 4.94 | 659,586 |
| photos | encode | paeth | 1 | 7.623 | 1.53× | 4.94 | 659,586 |
| photos | encode | sliced | 1 | 8.384 | 1.39× | 4.95 | 659,586 |
