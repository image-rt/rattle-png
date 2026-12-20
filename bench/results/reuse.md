# Can caching two suffix prices save time?

**Keep Plain 8 and Single Write as the experimental controls.**
Caching neighboring prices saved loads but added stores and
instructions. Ring 256 used 6.68% more CPU time than Plain 8,
and Ring 8 used 8.04% more. Both lost on CPU in every paired
rotation and on every photo. The library and CLI remain serial.

## Kodak timings

Each sweep used the same 24 images for 24 rounds on a Ryzen AI
Max+ 395. All six builds used warm processes. The parallel builds
shared the same Shift 8 cuts and eight workers in four CPU pools.
Builds, proofs and GDB probes finished before measurement.

The first 96 rounds used [8400](reuse-8400.csv.gz),
[8401](reuse-8401.csv.gz), [8402](reuse-8402.csv.gz) and
[8403](reuse-8403.csv.gz). The follow-up used identical executables
for [8410](reuse-8410.csv.gz) and [8411](reuse-8411.csv.gz).
Each sweep contains two full 12-round rotations of build order.
All 13,824 timed parallel PNGs matched the inputs, output digests
and sizes in the [Shift 8 reference](recovery-choices.csv.gz).

The pooled table uses 3,456 timed calls per build. Mean and CPU
are averages of per-photo medians. CPU sums scheduled time over
all tasks. P95 covers all elapsed times. Wait is the P95 of the
largest task run queue delay per call. Speedup uses warmed
v0.1.0 in the same sweeps.

| Build | Mean ms | CPU ms | P95 ms | Wait ms | vs v0.1.0 |
|---|---:|---:|---:|---:|---:|
| v0.1.0 | 15.726 | 15.430 | 19.201 | 3.063 | 1.00× |
| Current serial | 9.791 | 9.600 | 12.202 | 2.049 | 1.61× |
| Single Write | 2.849 | 7.593 | 6.401 | 4.832 | 5.52× |
| Plain 8 | 2.897 | 7.533 | 6.172 | 4.608 | 5.43× |
| Ring 256 | 3.066 | 8.036 | 6.556 | 5.051 | 5.13× |
| Ring 8 | 3.073 | 8.138 | 6.724 | 5.109 | 5.12× |

Ring 256 took 5.82% longer than Plain 8 and Ring 8 took 6.08%
longer. They won on elapsed time in two and three rotations
respectively. Neither saved CPU time in any of the 12 rotations.
All four parallel builds reached the same peak RSS of 7,632 KiB
in these timed processes.

| Period | Plain 8 mean | Plain 8 P95 wait | Ring 256 CPU change | Ring 8 CPU change |
|---|---:|---:|---:|---:|
| First 96 rounds | 2.171 ms | 4.131 ms | +6.73% | +7.95% |
| Next 48 rounds | 3.831 ms | 5.033 ms | +6.96% | +8.20% |

Run queue delays increased on this shared machine. Single Write
had the lowest pooled mean time. Plain 8 used 0.79% less CPU and
had a 3.58% lower P95 than Single Write. They split the elapsed
time wins six to six. The fastest sweep reached 7.69× over
v0.1.0 with Plain 8. None reached 13×.

## What changes in the planner

[Plain 8](settle.md) walks each 4,096-position part backwards.
At position `j`, it can shorten a match of length `n` by one byte.
It reads the winning suffixes at `j+n-1` and `j+n`. Each word has
a 32-bit price and a 32-bit token. Only the prices matter here.

[Ring 256](../stripes/layout/ring256.patch) puts both prices in a
single 64-bit word. After settling position `j`, the worker stores
the prices at `j` and `j+1` in slot `(j+1) % 256`. A later lookup
of slot `(j+n) % 256` gives both prices. The original table still
gets the complete token for subsequent emission.

[Ring 8](../stripes/layout/ring8.patch) keeps eight slots and
uses the original table for lengths above eight. Both builds
zero the buffer at the start of each ordinary part. Parts with
cover markers use the unchanged Plain 8 fallback.

### How often can eight slots serve a lookup?

An [untimed GDB probe](../stripes/suffix/lengths.py) sampled the
low byte of each step on entry to `add_up`. Two passes produced
identical [per-photo counts](reuse-lengths.csv.gz). The 24 Kodak
images had 6,473 ordinary parts and 425 with markers. The counts
include the whole part, including padding. They describe the
options the planner examined before choosing tokens.

| Ordinary step | Positions | Share |
|---|---:|---:|
| No match | 13,336,505 | 50.30% |
| 3 bytes | 5,030,919 | 18.98% |
| 4 bytes | 1,317,301 | 4.97% |
| 5 bytes | 3,700,796 | 13.96% |
| 6 bytes | 1,665,180 | 6.28% |
| 7 bytes | 715,388 | 2.70% |
| 8 bytes | 363,232 | 1.37% |
| Longer | 384,087 | 1.45% |

Only 1.45% of the 26,513,408 positions need the long path.
In 94.65% of aligned groups of eight, all positions take the
short path. Half of the positions have no match and the literal
wins regardless of either suffix price.

### Generated code

The table counts instructions along one steady-state iteration
of eight ordinary steps in the x86-64 disassembly. For Ring 8
it follows the short path on all eight steps. Frame sizes include
saved registers and exclude the caller's return address.

| Build | Instructions | Branches | Stores | Buffer bytes | Frame bytes |
|---|---:|---:|---:|---:|---:|
| Plain 8 | 124 | 1 | 8 | 0 | 88 |
| Ring 256 | 210 | 1 | 16 | 2,048 | 2,136 |
| Ring 8 | 212 | 9 | 16 | 64 | 152 |

Each iteration still performs 16 conditional moves. Packing the
two prices adds shifts, address calculations and one extra store
per position. Across the 18 landscape images, the trace averages
265 ordinary parts per image. That predicts 1,085,440 fewer suffix
loads with Ring 256 and about 1,066,667 fewer with Ring 8. Both
add 1,085,440 stores before initialization costs.

## Did one fewer lookup offset the extra store?

The [hardware counters](reuse-hw.csv.gz) and [load/store counters](reuse-ops.csv.gz)
cover eight trials per build. Each process encoded six passes over
the 18 landscape images, including startup and I/O. Values are
median user events per frame in millions, except branch misses and
peak RSS. Peak RSS comes from the separate mixed sequence test.

| Build | Instructions | Cycles | Loads | Stores | All memory ops | Branch misses | Peak KiB |
|---|---:|---:|---:|---:|---:|---:|---:|
| Single Write | 85.721 | 33.859 | 25.336 | 6.868 | 33.794 | 59,911 | 8,152 |
| Plain 8 | 81.914 | 34.109 | 25.466 | 6.907 | 34.005 | 62,367 | 8,148 |
| Ring 256 | 93.623 | 36.111 | 24.333 | 8.009 | 33.965 | 61,741 | 8,144 |
| Ring 8 | 93.895 | 37.615 | 24.573 | 8.042 | 34.240 | 78,070 | 8,152 |

Relative to Plain 8, Ring 256 saved 1.133 million dispatched loads
and added 1.103 million stores per image. Ring 8 saved 0.893 million
loads and added 1.136 million stores. These whole-process events
include work outside the reverse loop. The total also includes
read-modify-write operations. DRAM traffic cannot be inferred from these dispatch counts.

Ring 256 reduced total memory operations by only 0.12% while
retiring 14.29% more instructions. Ring 8 increased instructions
by 14.63% and branch misses by 25.18%. Peak RSS spread across all
four builds was eight KiB. The buffers are local to each worker.
Their combined storage at eight concurrent calls is 16 KiB for
Ring 256 and 512 bytes for Ring 8, within existing thread stacks.

### Where the extra work appears

The [cycle profile](reuse-profile.csv.gz) sampled every 100,003 user
cycles across 360 landscape frames per build. Unresolved samples
remain in the denominator.

| Build | Total samples | In `add_up` | Share |
|---|---:|---:|---:|
| Single Write | 208,583 | 53,102 | 25.46% |
| Plain 8 | 201,846 | 50,648 | 25.09% |
| Ring 256 | 224,359 | 65,711 | 29.29% |
| Ring 8 | 216,285 | 66,679 | 30.83% |

A [single-worker check](reuse-runs.csv.gz) on CPU 5 compared
16 first-row Paeth inputs per trial, each 65,536 RGB pixels
wide. We varied the repeated string length in the residuals.
Actual DEFLATE matches can differ from the input length.

The table gives the median of eight paired changes in user cycles
relative to Plain 8. Both buffers cost more cycles in every trial
at lengths 8 and 9. That puts the slowdown on both sides of the
Ring 8 cutoff, even without coordination between workers.

| Repeat length | Ring 256 | Ring 8 |
|---|---:|---:|
| Noise | −0.47% | −0.29% |
| 3 | +6.67% | +7.32% |
| 4 | +6.13% | +6.58% |
| 7 | +11.28% | +11.78% |
| 8 | +7.27% | +9.40% |
| 9 | +6.88% | +7.98% |
| 10 | +2.79% | +5.03% |
| 15 | +9.77% | +6.37% |
| 23 | +15.46% | +10.78% |
| 24 | −1.58% | −1.16% |
| 258 | +0.05% | +0.24% |
| Mixed 8–23 | +10.92% | +16.54% |

## Verification

Rattle checked the bounds on both paths and proved that each
packed lane equals the upper 32 bits of its input. Ring 8's
negative checks include shifting by 31 and admitting an end
index of 7 for an eight-position group.

The [separate Z3 model](../stripes/suffix/ring.py) checks the
last writer and untouched padding for match lengths from three
through the smaller of the buffer width and 255. It compares
the packed and original match arithmetic, including signed
shortening and complete token tags. On a miss, the sentinel
loses even if a stale slot contributes a price, given the
[price bounds](../stripes/suffix/adjacent.py). Swapping lanes,
shifting the write index and using Ring 8 for length ten all
produce counterexamples. The model assumes the planner supplies
valid lengths and prices. It is independent of the Rattle proofs.

[Tests](../stripes/test_reuse.py) exercise every slot, padding,
the eight-byte cutoff, retries and repeated worker use. Each
parallel build reproduced 208 archived Shift 8 PNGs, including
52 originals and 156 transformations. Rust png decoded them
back to the source pixels. All [317 mixed sequence positions](reuse-sizes.csv.gz)
matched the earlier sizes and digests. Aggregate size on the
52 originals fell 0.036% relative to v0.1.0 and each image was
within 1%.

## Replay

See the [build and measurement commands](../stripes/README.md#caching-adjacent-suffix-prices)
or replay the archives from the repository root.

```sh
for series in 840 841 84; do
    sweeps=(bench/results/reuse-"${series}"*.csv.gz)
    python3 bench/stripes/team_report.py "${sweeps[@]}"
    python3 bench/stripes/cost_study.py --reuse --windows "${sweeps[@]}"
done
python3 bench/stripes/cost_study.py --reuse --report bench/results/reuse-hw.csv.gz
python3 bench/stripes/cost_study.py --reuse --memory-ops --report bench/results/reuse-ops.csv.gz
python3 bench/stripes/branch_study.py --reuse --report bench/results/reuse-profile.csv.gz
python3 bench/stripes/index_study.py --reuse --report bench/results/reuse-sizes.csv.gz
python3 bench/stripes/reach_study.py --reuse --report bench/results/reuse-runs.csv.gz
```
