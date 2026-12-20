# Can a zero run skip DEFLATE hash lookups?

**Yes, on graphics with long runs of zero Paeth residuals.** In the
three-way comparison, Look cut mean encoding time by 27.93% and CPU
time by 24.25% on five synthetic RGBA graphics. Both new implementations
beat [Assist](steal.md) on both measures in every six-round window
for that group. The 24 Kodak photos showed no consistent latency
benefit. Keep the optimization experimental until it has been measured
on real graphics and screenshots.

## How the link update works

The level 6 planner stores the low 16 bits of the most recent
position in each hash slot. It also records the previous head at
each position. A zero word maps to slot zero for every prefix length
and hash table width. For 64 successive zero words, only the first
link needs the old head. Each remaining link points one byte back.

* **Assist** updates the hash table for every position.
* [**Blank**](../stripes/layout/blank.patch) checks 71 consecutive
  bytes, enough for 64 overlapping eight-byte words. On a hit it
  generates two vectors of 32 predecessor indices, restores the first
  link and writes the final head once. On a miss it processes up to
  256 positions normally before trying again.
* [**Look**](../stripes/layout/look.patch) samples a word 256 positions
  ahead after a miss. If a new batch there is impossible, it uses
  the scalar loop for the rest of the 4,096-byte part. Every batch
  still requires the full 71-byte check.

The eight-stripe schedule, 16-position lookahead, filter, hash widths
and match selection are unchanged. Both variants reuse existing
buffers. On this target the compiler emitted four 256-bit additions
for the two vectors.

## Three-way comparison

Each policy ran 96 rounds on the same shared Ryzen AI Max+ 395.
Every six rounds used all six orders of the three policies. The
[generator](../stripes/blank_study.py) produces a solid color,
horizontal bands, tiles, grid lines and small opaque squares on
transparency. Each is a single 768 × 512 RGBA image. The gradient,
half-noise frame and uniform random noise are separate controls.
The photos are the 24 Kodak RGB images.

| Input | Policy | Mean ms | CPU ms | P99 ms | Peak KiB | Mean change | CPU change |
|---|---|---:|---:|---:|---:|---:|---:|
| Graphics | Assist | 1.943 | 2.823 | 5.768 | 10,148 | — | — |
| Graphics | Blank | 1.494 | 2.129 | 4.743 | 10,248 | −23.12% | −24.60% |
| Graphics | Look | 1.400 | 2.139 | 3.897 | 10,256 | −27.93% | −24.25% |
| Photos | Assist | 4.374 | 7.556 | 10.118 | 8,032 | — | — |
| Photos | Blank | 4.312 | 7.601 | 10.332 | 8,236 | −1.42% | +0.60% |
| Photos | Look | 4.401 | 7.555 | 10.203 | 8,240 | +0.61% | −0.01% |

Mean is the arithmetic mean of all timed calls after warmup. CPU
is the average of per-image medians of summed task runtime. P99
uses nearest rank. Peak is the maximum process RSS observed at
those calls. Every shape shares a process across its shuffled images
within one round, so the RGBA peak can reflect a previous noise frame.
All workers used the same placement as Assist on CPUs 0–15.

| Input | Blank mean change | Look mean change | Blank CPU change | Look CPU change |
|---|---:|---:|---:|---:|
| Solid color | −24.59% | −29.61% | −25.34% | −23.14% |
| Bands | −31.29% | −26.63% | −25.89% | −26.52% |
| Tiles | −12.47% | −27.76% | −25.65% | −26.35% |
| Grid lines | −25.18% | −31.10% | −24.03% | −23.61% |
| Sparse squares | −22.33% | −24.93% | −22.25% | −21.69% |
| Gradient | −23.09% | −22.57% | −25.13% | −26.56% |
| Half noise | −5.04% | −4.78% | −4.19% | −0.61% |
| Random noise | −1.84% | +7.73% | +1.38% | +1.55% |

The sample reduced the CPU penalty on photos. On the half-noise
frame, taking the scalar path for a whole part can miss a later
zero run. Both builds increased CPU time on random noise. For
photos, Blank won 10 of 16 windows on mean latency and seven on
CPU. Look won seven and eight respectively. Scheduling varied
substantially, so the difference between the two new policies on
elapsed time deserves another test.

## Initial two-way comparison

Before adding Look we ran four 24-round sweeps alternating the
order of Assist and Blank. On graphics, mean time fell from
1.423 to 1.067 ms (−25.00%) and CPU time from 2.718 to 2.029 ms
(−25.33%). Blank won 15 of 16 windows on mean and all 16 on CPU.
On photos both measures increased by 1.04%. The one-minute load
average at sweep starts was 62–65 here and 100–114 in the three-way
study. Each comparison uses its own Assist control.

## Output and proof scope

All 15,360 timed PNGs matched a fresh Plain 8 reference by length
and SHA-256. Rust png decoded the reference images to the original
pixels. The [mixed sequences](look-sizes.csv.gz) matched the
[previous results](steal-sizes.csv.gz) at all 317 positions per
policy. Peak RSS reached 9,224 KiB for Assist, 9,216 for Blank and
9,224 for Look. All 52 original files stayed within 1% of v0.1.0,
with aggregate size down 0.036%. The three builds matched the
archived Shift 8 PNG digests on 208 original and transformed inputs.

Rattle accepted both builds for the configured x86 target and
rejected a probe contract shortened by one byte. The independent
[Z3 model](../stripes/layout/blank.py) checks that the guard covers
every word and that the vector formula matches 64 sequential updates
for arbitrary 16-bit starting positions and old heads. Moving the
last probe back one byte, shifting the second vector by one position
or forgetting the old head each yields a counterexample. The model
does not verify the compiled loop end to end. [Tests](../stripes/test_blank.py)
exercise part edges, index wraparound, workspace reuse, malformed
measurements and PNG equality. The library and CLI remain serial.

## Replay

See the [build and measurement instructions](../stripes/README.md#batching-zero-runs-in-deflate).
Run these commands at the repository root to read the archived data.

```sh
python3 bench/stripes/blank_study.py --report bench/results/blank-849*.csv.gz
python3 bench/stripes/blank_study.py --look --report bench/results/look-850*.csv.gz
python3 bench/stripes/index_study.py --blank --report bench/results/blank-sizes.csv.gz
python3 bench/stripes/index_study.py --look --report bench/results/look-sizes.csv.gz
```
