# Keeping level 6 within a 1% size budget

**Eight reusable workers met both targets on average** across 24 Kodak photos.
The speedup over a warmed v0.1.0 encoder was **10.15× and 10.47×**
across two sweeps. Mean file size grew
**0.44%**. The tradeoff was a higher process peak of about **13.5 MiB**
against **6.0 MiB**. A fresh call that created its own workers fell short
of 10× in both runs.

This [Rattle prototype](../stripes/README.md#reusing-workers) keeps level 6
search, uses AVX-512 kernels and splits each image across a fixed number of
workers. The caller compresses one stripe. No two images are in flight
together. The public library and CLI still use a single thread.

## Choosing a worker count

The table compares separate runs of 12 and 18 rounds. Each entry in the
time columns is the mean of 24 per-photo medians. Speedups use the matching
v0.1.0 run and process lifetime. Peak RSS comes from the 18-round run.

| Encoder | Workers | 12 rounds | 18 rounds | Speedup in each run | Peak RSS | Mean bytes | Change |
|---|---:|---:|---:|---:|---:|---:|---:|
| Warm v0.1.0 | 1 | 11.300 ms | 11.287 ms | 1.00× / 1.00× | 5.99 MiB | 659,586 | 0.00% |
| Warm current library | 1 | 6.497 ms | 6.368 ms | 1.74× / 1.77× | 5.99 MiB | 659,586 | 0.00% |
| Warm AVX-512 | 1 | 4.920 ms | 4.909 ms | 2.30× / 2.30× | 6.08 MiB | 659,477 | −0.02% |
| Warm AVX-512 | 5 | 1.428 ms | 1.365 ms | 7.91× / 8.27× | 11.32 MiB | 660,527 | +0.14% |
| Warm AVX-512 | 6 | 1.174 ms | 1.188 ms | 9.63× / 9.50× | 11.25 MiB | 660,826 | +0.19% |
| Warm AVX-512 | **8** | **1.114 ms** | **1.078 ms** | **10.15× / 10.47×** | **13.57 MiB** | **662,502** | **+0.44%** |
| Warm AVX-512 | 16 | 1.331 ms | 1.224 ms | 8.49× / 9.22× | 21.65 MiB | 665,204 | +0.85% |
| Fresh v0.1.0 | 1 | 12.349 ms | 12.166 ms | 1.00× / 1.00× | 4.92 MiB | 659,586 | 0.00% |
| Fresh AVX-512 | 6 | 2.262 ms | 2.209 ms | 5.46× / 5.51× | 8.00 MiB | 660,826 | +0.19% |
| Fresh AVX-512 | 8 | 2.413 ms | 2.389 ms | 5.12× / 5.09× | 9.50 MiB | 662,502 | +0.44% |

- **Eight workers** were fastest on average in both warm sweeps. Against
  the current warm library the gains were 5.83× and 5.91×. The 95th
  percentile across individual calls was 2.171 and 1.997 ms. On this shared
  machine the average gives a poor estimate of the slowest calls.
- **Per image**, 16 of 24 and 14 of 24 met both goals with eight workers.
  Only `kodim13` exceeded the size threshold (+2.17%). Five workers kept
  all 24 within 1% (largest increase +0.69%). Neither result guarantees a
  limit for other inputs. Independent stripes lose match history.
- **Fresh calls** include spawning and joining the worker threads. Six
  workers were fastest among the fresh variants tested. The earlier
  [adaptive search](adaptive.md) reached 10× in fresh calls with a 5.93%
  size increase. Those timings came from separate runs.

## Measurement details

Both runs used Linux on a shared AMD Ryzen AI Max+ 395, CPUs 0–15, the
same pinned Rattle revision and fixed Paeth filtering on packed RGB8.
The [runner](../stripes/measure_team.py) rotates driver order and shuffles
the photos within each shape. The [serial controls](../stripes/serial.rt)
link the original and current codecs to identical sequence drivers.
The v0.1.0 codec sources match commit `fd345f6`.

A fresh process loads one input before the clock starts. In warm runs,
each driver processes a sequence of 18 landscape or 6 portrait photos
in one process. Position zero encodes the last photo once to prime the
process and is excluded from timing statistics. The team starts before
priming. The timer includes dispatch, filtering, compression, synchronization,
checksums and assembly into a contiguous PNG. It excludes process startup,
file and pipe I/O and decoding. Reuse also warms allocator and CPU state,
so the timing difference cannot be attributed entirely to thread creation.

Peak RSS is the median whole-process high-water mark across processes,
including the priming frame and retained allocations. For each sequence
the report takes the maximum sampled Linux VmHWM. It never subtracts the
memory of waiting workers. File growth is the change in total encoded
bytes divided by the v0.1.0 total. The per-image counts use each photo's
own size and median time.

Preflight checks the exact Paeth rows, PNG framing, CRCs, zlib stream
and decoded RGB with the Rust png crate. Every timed and priming output
must match the digest of its independently encoded reference. Both sweeps
produced identical files. Worker coordination and whole-file correctness
remain covered by tests. The existing proofs for scanlines, CRC and open
DEFLATE prefixes have the same scope as before.

[12-round data](team-a.csv.gz) and [18-round data](team-b.csv.gz) contain
12,840 rows including priming calls. Regenerate all tables from the repo root.

```sh
python3 bench/stripes/team_report.py bench/results/team-a.csv.gz
python3 bench/stripes/team_report.py bench/results/team-b.csv.gz
```
