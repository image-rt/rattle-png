# Does breaking the dependency between adjacent suffixes help?

**Use Plain 8 as the next experimental latency reference, with
Single Write as a control.** In this study Plain 8 won 17 of 20
rotations on mean elapsed time. Staged used the least pooled CPU
time. Expanding the recurrence shortened the dependency chain
but used more CPU than Staged in 17 of 20 rotations.

Across 240 Kodak rounds Plain 8 averaged 1.918 ms per image,
7.51× over warmed v0.1.0. The fastest 24-round sweep was
Single Write at 12.67×. No sweep reached 13×. The CLI and public
library remain serial.

## What the pair computes

[Plain 8](settle.md) processes eight ordinary positions from right
to left. Each position first finds its best match, including the
possibility of shortening the match by one byte. It compares that
match with a literal followed by the winning suffix to its right.
The upper 32 bits of a word hold the price. The low 32 bits hold
the first token and break ties. Only the price carries forward.

Both new builds use the Plain 8 loop for parts with no special
cover markers and its original fallback otherwise. They change
only the eight ordinary steps, forming four adjacent pairs. All
four parallel builds use the same eight workers and Shift 8 cuts.

For two consecutive positions, let `L` and `R` be the packed match
candidates, `a` and `b` the packed literal prices, and `s` the
incoming suffix price. Write `P(x)` for clearing the low 32 bits.
All minima in the equations compare complete unsigned words.

[Staged](../stripes/layout/staged.patch) computes both matches
before storing either winner, retaining the dependency between
the two literal choices.

```text
right = min(R, s + b)
left  = min(L, P(right) + a)
```

[Expanded](../stripes/layout/expanded.patch) distributes the
left minimum over the two ways to start with a literal. Now
both minima can consume `s` directly.

```text
local = min(L, P(R) + a)
both  = P(b) + a
right = min(R, s + b)
left  = min(local, s + both)
```

The [earlier paired experiment](suffix.md) kept separate step
and price arrays and included a SIMD minimum. These builds use
scalar instructions and a fused table. The x86-64 disassembly
shows the two uses of the incoming price in Expanded. Counting
from the first instruction of the ordinary loop through its
backward jump gives the following static counts.

| Build | Instructions per eight positions | Conditional moves |
|---|---:|---:|
| Plain 8 | 124 | 16 |
| Staged | 128 | 16 |
| Expanded | 160 | 20 |

## Kodak timings

Each 24-round sweep includes two rotations through all six build
positions in both directions. Each timed round covers 24 photos.
Eight workers share four sets of four logical CPUs on a Ryzen AI
Max+ 395. The serial controls and parallel drivers all use warmed
processes. Builds and proof checks finished before measurement.

Mean and CPU time average the 24 per-photo medians. CPU time
sums scheduled runtime across tasks. P95 covers all timed calls.
Wait is the P95 of the largest run queue delay among tasks during
a call. Speedup uses v0.1.0 measured in the same series.

### Main study, 96 rounds

[8370](adjacent-8370.csv.gz), [8371](adjacent-8371.csv.gz),
[8372](adjacent-8372.csv.gz) and [8373](adjacent-8373.csv.gz)
contribute 2,304 timed calls per build.

| Build | Mean ms | CPU ms | P95 ms | Wait ms | vs v0.1.0 |
|---|---:|---:|---:|---:|---:|
| v0.1.0 | 15.060 | 14.874 | 17.209 | 1.089 | 1.00× |
| Current serial | 9.282 | 9.165 | 10.676 | 0.674 | 1.62× |
| Single Write | 2.059 | 7.204 | 4.496 | 3.130 | 7.31× |
| Plain 8 | 2.031 | 7.167 | 4.357 | 3.024 | 7.41× |
| Staged | 2.099 | 7.127 | 4.514 | 3.087 | 7.17× |
| Expanded | 2.103 | 7.233 | 4.544 | 3.065 | 7.16× |

Plain 8 had the lowest mean elapsed time and P95. Staged used
1.07% less CPU than Single Write and won on CPU in all eight
paired rotations. Its mean elapsed time rose 1.95%. Compared
with Staged, Expanded used more CPU in all eight rotations.
Its median paired increase was 1.61%.

### Follow-up, 48 rounds

[8380](adjacent-8380.csv.gz) and [8381](adjacent-8381.csv.gz)
add 1,152 timed calls per build using the same binaries.

| Build | Mean ms | CPU ms | P95 ms | Wait ms | vs v0.1.0 |
|---|---:|---:|---:|---:|---:|
| v0.1.0 | 14.487 | 14.164 | 18.334 | 1.973 | 1.00× |
| Current serial | 8.897 | 8.578 | 11.594 | 1.507 | 1.63× |
| Single Write | 2.087 | 7.221 | 5.131 | 3.698 | 6.94× |
| Plain 8 | 1.989 | 7.112 | 4.972 | 3.561 | 7.28× |
| Staged | 2.031 | 7.106 | 5.179 | 3.864 | 7.13× |
| Expanded | 2.069 | 7.254 | 5.525 | 4.228 | 7.00× |

Plain 8 again had the lowest mean elapsed time. Staged averaged
7.106 ms of CPU time, close to Plain 8 at 7.112 ms. Expanded
used more CPU than both in all four rotations.

### Confirmation, 96 rounds

Plain 8 had now beaten Single Write on elapsed time in all
12 rotations, a stronger result than in the earlier study.
We added [8390](adjacent-8390.csv.gz), [8391](adjacent-8391.csv.gz),
[8392](adjacent-8392.csv.gz) and [8393](adjacent-8393.csv.gz)
to check that pattern in 2,304 more calls per build.

| Build | Mean ms | CPU ms | P95 ms | Wait ms | vs v0.1.0 |
|---|---:|---:|---:|---:|---:|
| v0.1.0 | 13.507 | 13.226 | 17.128 | 1.022 | 1.00× |
| Current serial | 8.105 | 7.921 | 10.821 | 0.732 | 1.67× |
| Single Write | 1.836 | 6.730 | 4.301 | 2.997 | 7.36× |
| Plain 8 | 1.791 | 6.643 | 4.486 | 3.124 | 7.54× |
| Staged | 1.815 | 6.662 | 4.357 | 3.083 | 7.44× |
| Expanded | 1.814 | 6.812 | 4.279 | 3.001 | 7.45× |

Plain 8 still took 2.43% less elapsed time than Single Write,
but the win count dropped to five of eight rotations. CPU time
fell 1.29% and P95 rose 4.30%. Staged beat Expanded on CPU in
five of eight rotations.

### All 240 rounds

Pooling all 5,760 observations per build before taking the
per-photo medians gives the following results. Scheduling
varied between sweeps. Single Write averaged 1.042 ms in 8371
and 2.859 ms in 8373.

| Build | Mean ms | CPU ms | P95 ms | Wait ms | vs v0.1.0 |
|---|---:|---:|---:|---:|---:|
| v0.1.0 | 14.413 | 14.126 | 17.381 | 1.314 | 1.00× |
| Current serial | 8.863 | 8.669 | 10.906 | 0.990 | 1.63× |
| Single Write | 1.942 | 7.057 | 4.564 | 3.178 | 7.42× |
| Plain 8 | 1.918 | 7.011 | 4.524 | 3.144 | 7.51× |
| Staged | 1.953 | 6.977 | 4.586 | 3.179 | 7.38× |
| Expanded | 1.974 | 7.097 | 4.610 | 3.227 | 7.30× |

Compared with Single Write, Plain 8 saved 1.23% elapsed time
and 0.65% CPU time. Staged saved 1.13% CPU time but took 0.56%
longer. The wall time differences are small relative to the
run queue delays on this shared machine.

Each paired rotation covers 12 rounds. The changes below are
medians of 20 paired percentage changes. These give each
rotation equal weight and can differ from the pooled estimates.

| Control | Trial | Lower mean | Mean change | Lower CPU | CPU change | Lower P95 |
|---|---|---:|---:|---:|---:|---:|
| Single Write | Plain 8 | 17/20 | −2.11% | 16/20 | −0.92% | 9/20 |
| Single Write | Staged | 12/20 | −1.72% | 15/20 | −1.55% | 6/20 |
| Single Write | Expanded | 7/20 | +2.00% | 8/20 | +0.21% | 9/20 |
| Plain 8 | Staged | 9/20 | +0.91% | 13/20 | −0.70% | 8/20 |
| Plain 8 | Expanded | 7/20 | +2.72% | 5/20 | +0.97% | 10/20 |
| Staged | Expanded | 7/20 | +1.74% | 3/20 | +1.61% | 11/20 |

### Comparison with the previous study

Single Write and Plain 8 have the same executable digests as in
the [previous 240 rounds](settle.md). Plain 8 had lower elapsed
time in 11 of those 20 rotations and lower CPU time in 13.
Across both studies that gives 28 of 40 for elapsed time and
29 of 40 for CPU. P95 improved in only 20 of 40. The two studies
used different neighboring builds in the rotation and ran under
different loads. We count wins within each study and keep the
absolute timings separate.

## Hardware counts and memory

We measured [user-mode events](adjacent-hw.csv.gz) and
[Zen 5 memory dispatches](adjacent-ops.csv.gz) in separate
passes with CPUs 0–15 available. Each process encoded the 18
landscape photos six times. Counts are medians per frame over
eight processes per build, including startup and I/O. Peak RSS
comes from the separate mixed-input test.

| Build | Instructions M | Cycles M | Branches M | Misses | Memory ops M | Peak KiB |
|---|---:|---:|---:|---:|---:|---:|
| Single Write | 85.720 | 34.093 | 4.903 | 60,857 | 33.771 | 8,152 |
| Plain 8 | 81.916 | 33.851 | 3.681 | 61,262 | 33.857 | 8,152 |
| Staged | 82.459 | 34.004 | 3.681 | 60,540 | 33.866 | 8,148 |
| Expanded | 86.801 | 33.594 | 3.681 | 61,253 | 33.910 | 8,144 |

Against Staged, Expanded retired 5.27% more instructions and
used 1.21% fewer cycles in this pass. The extra work did not
translate into a consistent saving in the matched photo runs.
The number of operations dispatched to the load/store unit
includes read-modify-write operations. This event does not tell
us how many bytes reached DRAM. Peak RSS varied by two pages.

The [cycle profile](adjacent-profile.csv.gz) samples every
100,003 user cycles across forward and reverse passes of 360
landscape frames per build. The planner remained near one quarter
of all samples, including unresolved symbols in the total.

| Build | Total samples | add_up | Share | lengthen | Share |
|---|---:|---:|---:|---:|---:|
| Single Write | 186,436 | 48,193 | 25.85% | 15,927 | 8.54% |
| Plain 8 | 181,178 | 46,727 | 25.79% | 15,636 | 8.63% |
| Staged | 198,829 | 49,766 | 25.03% | 17,448 | 8.78% |
| Expanded | 209,598 | 53,583 | 25.56% | 18,123 | 8.65% |

### Sensitivity to input length

The [one-worker study](adjacent-runs.csv.gz) pinned the process
to CPU 5 and encoded 16 RGB rows of 65,536 pixels per trial.
Inverting first-row Paeth gives controlled pairs of repeated
strings. The mixed case varies lengths from 8 through 23. These
are input lengths, and the planner can choose different matches.

Each cell is the median paired change in user cycles over eight
rounds against Single Write. On three-byte repeats, Staged used
fewer cycles in six of eight pairs. On eight-byte repeats it
won only twice. Even the noise control varied widely, so these
measurements have limited precision.

| Repeated bytes | Plain 8 | Staged | Expanded |
|---|---:|---:|---:|
| noise | +7.95% | +9.67% | +8.42% |
| 2 | −0.10% | +0.15% | −0.99% |
| 3 | −3.58% | −7.62% | −3.59% |
| 4 | −2.71% | −3.08% | −3.84% |
| 5 | −1.74% | −0.92% | −2.59% |
| 7 | +6.42% | −0.72% | +3.14% |
| 8 | +3.74% | +0.84% | +0.74% |
| 23 | −2.45% | −0.55% | +2.71% |
| 24 | −3.66% | +3.11% | −3.02% |
| 258 | −0.09% | −6.33% | −6.95% |
| mixed | −1.63% | −2.39% | −1.37% |

## Proof scope

In the fused table the left step at `j` reads `j + len` and
`j + len - 1`. Moving the read before the store at `j + 1` could
change the result at lengths 1 or 2. Ordinary match candidates
have a length of at least 3 and missing matches have a zero
low byte. Rattle checks the array bounds and that `prepend`
preserves the first word's low tag. Its new negative tests
admit a pair with no left position or omit the mask on the
next token. It rejected both.

The separate [Z3 model](../stripes/suffix/adjacent.py) uses
64-bit bit-vectors. It models the signed comparison of the
shortening adjustment, unsigned final minima, and the possible
change to the neighboring word. The model checks the entire
packed left result against the serial recurrence. The right
result is identical by construction.

* Under the modeled layout, a distance price and a length price
  are each bounded by 6,656 units of 1/256 bit. Unpriced entries
  use `1 << 60`. For suffix words below `1 << 61`, the model
  checks that raw steps are below the same bound and that match
  candidates are below `1 << 63`.
* The running price starts at zero. A literal costs at most
  3,328 units, so the winning price after `k` steps is at most
  `3328 * k`. The model checks the inductive step up to 4,096
  positions. These bounds leave room for both prefixed sums.
* Z3 found counterexamples when admitting lengths 1 and 2,
  removing the price bounds, or retaining either second tag.
  These cases exercise the assumptions of the model.

The model runs independently of the compiler. It does not prove
that every table producer establishes its assumptions. The
[differential tests](../stripes/test_adjacent.py) exercise
ties, short matches, all eight alignments, part boundaries,
retries and worker reuse. All four parallel builds agreed byte
for byte on 52 originals and 156 derived inputs. Rust png decoded
each common result back to the original pixels.

All [317 mixed sequence positions](adjacent-sizes.csv.gz) matched
the previous Shift 8 digests and sizes. All 52 originals were
within 1% of v0.1.0 individually. Aggregate size fell 0.036%.
All 23,040 timed parallel encodes matched the input digests,
output digests and PNG sizes in the [Shift 8 reference](recovery-choices.csv.gz).

## Replay

See [the build and test commands](../stripes/README.md#adjacent-suffixes-in-the-fused-table)
or replay the archives with Bash from the repository root.

```sh
python3 bench/stripes/cost_study.py --settle --windows bench/results/settle-83*.csv.gz
for series in 837 838 839 83; do
    sweeps=(bench/results/adjacent-"${series}"*.csv.gz)
    python3 bench/stripes/team_report.py "${sweeps[@]}"
    python3 bench/stripes/cost_study.py --adjacent --windows "${sweeps[@]}"
done
python3 bench/stripes/cost_study.py --adjacent --report bench/results/adjacent-hw.csv.gz
python3 bench/stripes/cost_study.py --adjacent --memory-ops --report bench/results/adjacent-ops.csv.gz
python3 bench/stripes/branch_study.py --adjacent --report bench/results/adjacent-profile.csv.gz
python3 bench/stripes/index_study.py --adjacent --report bench/results/adjacent-sizes.csv.gz
python3 bench/stripes/reach_study.py --adjacent --report bench/results/adjacent-runs.csv.gz
```
