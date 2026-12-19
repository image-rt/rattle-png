# Can the long-match planner skip unchanged words?

**Reach 4 saved a small amount of CPU time.** Against Single Write
it saved 0.37% in the main study and 0.39% in the follow-up.
It used less CPU in 11 of 12 paired rotations. Mean latency
improved in only six. Keep Single Write as the latency reference
and retain Reach 4 for experiments on CPU efficiency.

No build reached 13× over warmed v0.1.0 here. Scheduling delays
were substantial. The median maximum wait for Single Write was
2.493 ms in the main study and 2.664 ms in the follow-up, compared
with a mean elapsed time below 4 ms in both. The public CLI and
library remain serial.

## What changed

The [Single Write](writes.md) baseline marks steps of at least
eight bytes in a bitmap and scans it backwards. A match can also
extend to earlier positions. We kept eight workers, Shift 8 cuts,
token emission and the large-match path fixed.

* **Flags 16** reads 16 offsets at a time instead of 32. In this
  x86-64 build, every 32 flags need two `vpmovmskb` instructions
  instead of three. They also need two 16-bit bitmap stores
  instead of one 32-bit store.
* **Reach 4** skips three of the four masked vector updates when
  the match reaches back at most three positions. The first vector
  includes the current position.
* **Both** combines the two changes. The second comparison against
  each individual change helps isolate interactions.

## Kodak timing

The main study used [8320](reach-8320.csv.gz),
[8321](reach-8321.csv.gz), [8322](reach-8322.csv.gz) and
[8323](reach-8323.csv.gz). Each sweep contains two complete
12-round rotations of the six builds in both directions, giving
2,304 timed encodes per build over 24 photos. The follow-up
used [8330](reach-8330.csv.gz) and [8331](reach-8331.csv.gz)
for 1,152 more per build on the same shared Ryzen AI Max+ 395.
Every parallel process ran two tasks in each of four CPU sets.

Mean elapsed and scheduled CPU time average the per-photo medians.
CPU time sums all tasks. P95 uses all timed calls. Wait is the
P95 of the longest run queue delay among tasks in a call.

### Main study, 96 rounds

| Build | Mean ms | CPU ms | P95 ms | Wait ms | vs v0.1.0 |
|---|---:|---:|---:|---:|---:|
| v0.1.0 | 16.171 | 15.597 | 20.191 | 4.086 | 1.00× |
| Current serial | 10.062 | 9.742 | 12.627 | 2.539 | 1.61× |
| Single Write | 3.783 | 7.748 | 6.821 | 5.143 | 4.28× |
| Flags 16 | 3.859 | 7.765 | 6.631 | 5.224 | 4.19× |
| Reach 4 | 3.832 | 7.719 | 6.677 | 5.145 | 4.22× |
| Both | 3.892 | 7.731 | 6.907 | 5.293 | 4.15× |

Reach 4 reduced CPU time by 0.37% against Single Write and
used less CPU on 17 of 24 images. Mean time rose 1.30% while
P95 fell 2.12%. The table below counts complete rotations
with a lower cost. CPU change is the median paired difference.

| Control | Trial | Lower mean | Lower CPU | CPU change | Lower P95 |
|---|---|---:|---:|---:|---:|
| Single Write | Flags 16 | 4/8 | 2/8 | +0.23% | 7/8 |
| Single Write | Reach 4 | 2/8 | 8/8 | −0.37% | 5/8 |
| Single Write | Both | 2/8 | 4/8 | −0.18% | 4/8 |
| Flags 16 | Both | 2/8 | 6/8 | −0.39% | 2/8 |
| Reach 4 | Both | 2/8 | 3/8 | +0.16% | 2/8 |

### Follow-up, 48 rounds

| Build | Mean ms | CPU ms | P95 ms | Wait ms | vs v0.1.0 |
|---|---:|---:|---:|---:|---:|
| v0.1.0 | 16.135 | 15.683 | 20.066 | 3.525 | 1.00× |
| Current serial | 10.062 | 9.793 | 12.611 | 2.372 | 1.60× |
| Single Write | 3.947 | 7.782 | 6.858 | 5.041 | 4.09× |
| Flags 16 | 3.907 | 7.774 | 6.968 | 5.247 | 4.13× |
| Reach 4 | 3.833 | 7.752 | 7.064 | 5.336 | 4.21× |
| Both | 3.940 | 7.740 | 6.905 | 5.324 | 4.09× |

Reach 4 now took 2.88% less elapsed time than Single Write,
winning all four rotations. P95 rose in all four, up 3.00%
overall. Its CPU time fell on 15 of 24 images and in three
rotations. Both changes together gave the lowest pooled CPU
time here, but the combination beat Reach 4 on CPU in only
five of twelve rotations across the two studies.

## CPU and memory

We collected [user-mode events](reach-hw.csv.gz) and
[Zen 5 load/store dispatch counts](reach-ops.csv.gz) in separate
passes on CPUs 0–15. Counts are medians per frame over eight
processes per build, including startup and I/O. Each process
encoded the 18 landscape photos six times. Peak RSS comes from
the separate mixed sequence test.

| Build | Instructions M | Cycles M | Branch misses | Memory ops M | Peak KiB |
|---|---:|---:|---:|---:|---:|
| Single Write | 85.721 | 34.457 | 57,896 | 33.641 | 8,144 |
| Flags 16 | 86.275 | 34.902 | 57,622 | 34.493 | 8,148 |
| Reach 4 | 85.264 | 34.431 | 62,547 | 33.600 | 8,156 |
| Both | 85.015 | 34.615 | 62,132 | 33.618 | 8,152 |

Against Single Write, Reach 4 retired 0.53% fewer instructions
but recorded 8.03% more branch misses. Total dispatched memory
operations fell just 0.12%. Loads fell from 25.234 to 25.150
million while stores rose from 6.832 to 6.845 million. The total
includes read-modify-write operations. These events cannot tell
us how many DRAM bytes were transferred. The full RSS range was
three 4 KiB pages.

The [cycle profile](reach-profile.csv.gz) sampled every 100,003
user cycles in two passes of 360 landscape frames per build.
Shares include unresolved samples. Reach 4 lowered the share of
`lengthen` even though its raw sample count rose. Whole-process
counts varied substantially between these separate runs.

| Build | Total samples | lengthen | Share | add_up | Share |
|---|---:|---:|---:|---:|---:|
| Single Write | 200,612 | 18,209 | 9.08% | 48,555 | 24.20% |
| Flags 16 | 203,333 | 18,851 | 9.27% | 49,100 | 24.15% |
| Reach 4 | 214,523 | 18,436 | 8.59% | 50,424 | 23.51% |
| Both | 213,493 | 17,845 | 8.36% | 51,252 | 24.01% |

## Where the branch helps

The [repeat study](reach-runs.csv.gz) uses one worker pinned to
CPU 5. Each process encodes 16 RGB images, each a single row of
65,536 pixels. We invert first-row Paeth to make the filtered
stream contain two copies of a random string separated by one
byte. Two different bytes follow the pair. The mixed case draws
a fresh length from 8 through 23 for each pair. These are input
lengths. The planner can choose different matches.

Each number is the median of eight paired changes in user cycles
per process against Single Write. The last column counts pairs
where the combined build used fewer cycles. Counts include process
startup and I/O. Each output was compared byte for byte and the
common result decoded before profiling.

| Repeated bytes | Flags 16 | Reach 4 | Both | Both lower |
|---|---:|---:|---:|---:|
| Random noise | −0.93% | −1.96% | +2.79% | 2/8 |
| 7 | +3.67% | +2.34% | +1.97% | 2/8 |
| 8 | −1.34% | −4.17% | −3.41% | 8/8 |
| 11 | −0.60% | −1.20% | −2.16% | 7/8 |
| 12 | +1.19% | −2.73% | −1.57% | 5/8 |
| 15 | +0.16% | −0.95% | −1.61% | 7/8 |
| 16 | −0.48% | −1.76% | −1.15% | 6/8 |
| 23 | −0.26% | −1.91% | −0.59% | 5/8 |
| 24 | +3.42% | −0.17% | −0.78% | 5/8 |
| 40 | −1.16% | −1.44% | −0.93% | 7/8 |
| Mixed | +0.80% | +3.02% | −0.56% | 5/8 |

For eight-byte repeats the combination retired 13.47 million
instructions per frame against 13.72 million for Single Write.
For mixed lengths, Reach 4 alone saved about 25,000 instructions
per frame but branch misses rose from 10,950 to 12,725. This is
one reason to check variable lengths. On random noise all four
builds retired almost identical instruction counts and paired
cycle changes still spread over several percentage points.
Small differences in this test need caution.

## Proof scope and output checks

In [Flags 16](../stripes/layout/flags16.patch), group `g` starts
at bit `56 + 16*g` in the padded array. The contract establishes
this alignment and enough space for both bytes. Rattle rejected
a one-byte shift toward the start of the array.

In [Reach 4](../stripes/layout/reach4.patch), a lane reads mask
index `16 + behind - less + lane`. The first 16 entries are zero.
If the branch skips the last three vectors, Rattle proves the
index is below 16 for every lane 0–3 and every displacement
7–15. Raising the threshold to five fails at `behind = 4`,
`less = 7`, `lane = 3`. That lane must still be updated.

These proofs cover index arithmetic. The table contents, SIMD
bit ordering and equality of complete PNG streams are checked
separately through inspection and tests. The four parallel builds
gave identical PNG buffers on 52 originals and 156 derived
inputs. Each common result decoded to the original pixels with
Rust png. The [317 mixed sequence positions](reach-sizes.csv.gz)
matched the earlier Shift 8 sizes and digests. All 52 originals
stayed within 1% of v0.1.0 and their aggregate size fell 0.036%.
The input digest, PNG digest and byte count matched the
[Shift 8 reference](recovery-choices.csv.gz) for all 13,824
timed parallel encodes.

## Replay

[Build and run the variants](../stripes/README.md#long-match-flags-and-backward-updates)
or summarize the archives from the repository root with Bash.

```sh
for series in 832 833; do
    sweeps=(bench/results/reach-"${series}"*.csv.gz)
    python3 bench/stripes/team_report.py "${sweeps[@]}"
    python3 bench/stripes/cost_study.py --reach --windows "${sweeps[@]}"
done
python3 bench/stripes/cost_study.py --reach --report bench/results/reach-hw.csv.gz
python3 bench/stripes/cost_study.py --reach --memory-ops --report bench/results/reach-ops.csv.gz
python3 bench/stripes/branch_study.py --reach --report bench/results/reach-profile.csv.gz
python3 bench/stripes/index_study.py --reach --report bench/results/reach-sizes.csv.gz
python3 bench/stripes/reach_study.py --report bench/results/reach-runs.csv.gz
```
