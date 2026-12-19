# Can one queue count update cover two token stores?

**Use Single Write as the next experimental baseline for CPU work.**
Its pooled CPU time was 1.57% lower than Late Both in the main
study and 1.24% lower in a separate follow-up. It dispatched
3.33% fewer memory operations on landscape photos. Memory use
was essentially unchanged. Its P95 latency rose in the main
study and fell in the follow-up.

The fastest individual sweep reached 12.97× over warmed v0.1.0.
No build sustained 13×. The CLI and library remain serial.

## How the writes differ

The [previous study](tokens.md) found lower scheduled CPU time
with Late Both than with Lead Fast. This experiment keeps both
references and changes only the Late Both path. All six parallel
builds use eight workers and Shift 8 boundaries.

| Build | Operation being measured |
|---|---|
| Lead Fast | Original leading literal and ordinary token |
| Late Both | Deferred successor check, precomputed reservation limit and early history checks |
| Delay | Wait for the ordinary token to pass validation before committing the optional literal |
| Group | Move the leading literal's histogram update after the ordinary token and its counts |
| Group Cache | Reuse the old index in each push helper, including other callers of those helpers |
| Single Write | Start from Group and advance the queue count once for the whole group |

Single Write still stores two token words. If the leading literal
is absent, both stores target the same slot. On this x86-64 build
the fast loop in `deflate::planned::hurry` reads the queue count
once and writes it back once. Group Cache retains an intermediate
write. The [patch and proof](../stripes/cost/singlewrite.patch)
also group the three histogram increments. Two equal literals
must both contribute to the same counter.

## Matched timing

The [8300](writes-8300.csv.gz), [8301](writes-8301.csv.gz),
[8302](writes-8302.csv.gz) and [8303](writes-8303.csv.gz) sweeps
rotate eight builds through all positions in both directions.
Each sweep has 32 rounds of 24 Kodak photos. This gives eight
paired 16-round rotations and 3,072 timed calls per build. On
the shared Ryzen AI Max+ 395, each parallel encoder uses four
sets of four CPUs with two tasks per set.

Mean elapsed and CPU times average the 24 per-image medians.
CPU time sums scheduled runtime over tasks. P95 uses the nearest
rank across all timed calls. Wait is the P95 of the maximum run
queue delay among tasks during a call.

| Build | Mean ms | CPU ms | P95 ms | Wait ms | vs v0.1.0 |
|---|---:|---:|---:|---:|---:|
| v0.1.0 | 14.987 | 14.746 | 17.502 | 1.264 | 1.00× |
| Current serial | 9.196 | 9.079 | 11.116 | 1.081 | 1.63× |
| Lead Fast | 2.054 | 7.348 | 4.827 | 3.432 | 7.30× |
| Late Both | 2.038 | 7.282 | 4.796 | 3.381 | 7.35× |
| Delay | 2.016 | 7.234 | **4.731** | 3.319 | 7.44× |
| Group | 1.993 | 7.303 | 4.858 | 3.298 | 7.52× |
| Group Cache | 2.005 | 7.344 | 5.195 | 3.654 | 7.47× |
| Single Write | **1.961** | **7.167** | 4.978 | 3.667 | **7.64×** |

Single Write reduced pooled CPU time by 1.57% and mean elapsed
time by 3.78% against Late Both. CPU time was lower on 20 of 24
photos. Pooled P95 rose 3.80%. Run queue delays varied substantially.
Single Write averaged 0.982 to 3.009 ms across individual sweeps.

Within each rotation the two controls answer different questions.
Lead Fast measures the combined effect of the previous and current
changes. Late Both isolates this round of work. CPU changes below
are the median across paired rotations.

| Control | Trial | Lower mean | Lower CPU | CPU change | Lower P95 |
|---|---|---:|---:|---:|---:|
| Lead Fast | Single Write | 6/8 | 8/8 | −1.97% | 5/8 |
| Late Both | Delay | 4/8 | 5/8 | −0.74% | 4/8 |
| Late Both | Group | 5/8 | 1/8 | +0.43% | 5/8 |
| Late Both | Group Cache | 3/8 | 1/8 | +1.37% | 2/8 |
| Late Both | Single Write | 4/8 | 6/8 | −0.60% | 4/8 |
| Group | Single Write | 5/8 | 7/8 | −1.41% | 2/8 |
| Group Cache | Single Write | 6/8 | 7/8 | −1.55% | 6/8 |

## Follow-up with shorter scheduling delays

After reviewing the first four sweeps we ran two more,
[8310](writes-8310.csv.gz) and [8311](writes-8311.csv.gz),
with the same settings and binaries. The median maximum queue
delay for Late Both fell from 0.997 ms in the main study to
0.006 ms here. The following results cover these 64 rounds only.

| Build | Mean ms | CPU ms | P95 ms | vs v0.1.0 |
|---|---:|---:|---:|---:|
| v0.1.0 | 11.544 | 11.271 | 15.289 | 1.00× |
| Current serial | 6.662 | 6.524 | 9.399 | 1.73× |
| Lead Fast | 0.934 | 5.628 | 2.013 | 12.36× |
| Late Both | 0.935 | 5.631 | 2.080 | 12.34× |
| Delay | 0.924 | 5.575 | 2.204 | 12.49× |
| Group | 0.942 | 5.615 | 2.095 | 12.25× |
| Group Cache | 0.940 | 5.638 | 1.994 | 12.29× |
| Single Write | **0.921** | **5.561** | **1.944** | **12.54×** |

Against Late Both, Single Write reduced mean time by 1.57%,
scheduled CPU time by 1.24% and P95 by 6.54%. It reduced CPU
time on 20 of 24 images and in three of four paired rotations.
P95 improved in all four rotations. Across both studies it
saved CPU time in nine of twelve rotations against Late Both
and eleven of twelve against Lead Fast.

Single Write's two sweep speedups were 12.97× and 12.16×.
On the pooled follow-up, 22 of 24 photos met both the 12×
speed target and the 1% output growth limit. Four met 13×
with the same size limit. The slowest relative speedup was
10.90× on `kodim20`.

## Memory operations and CPU counters

The two hardware counter passes used the 18 landscape Kodak images
six times per process. Each table reports median user-mode events
per frame over 12 processes per build, including startup and I/O.
All tasks inherited CPUs 0–15 in these passes.

The [Zen 5 dispatch counters](writes-ops.csv.gz) measure operations
sent to the load/store unit. A read-modify-write operation has its
own category. Totals use the separate `ls_dispatch.all` event.
Medians of the individual categories need not sum to its median.
These measurements do not give cache misses or DRAM traffic.

| Build | Loads M | Stores M | Read-modify-write M | All M |
|---|---:|---:|---:|---:|
| Lead Fast | 27.073 | 6.953 | 2.214 | 36.240 |
| Late Both | 25.960 | 7.257 | 1.672 | 34.889 |
| Delay | 26.138 | 6.905 | 1.952 | 34.995 |
| Group | 27.183 | 7.249 | 1.971 | 36.403 |
| Group Cache | 26.793 | 7.804 | 1.393 | 35.990 |
| Single Write | 25.290 | 6.854 | 1.585 | **33.728** |

Single Write dispatched 1.162 million fewer operations per frame
than Late Both, down 3.33%. Loads fell 2.58% and stores 5.56%.
Group Cache had the fewest read-modify-write operations but also
the most stores.

The [instruction and branch counters](writes-hw.csv.gz) show a
smaller reduction in total work. Single Write retired 0.68%
fewer instructions and used 1.01% fewer cycles than Late Both.

| Build | Instructions M | Cycles M | Branches M | Branch misses |
|---|---:|---:|---:|---:|
| Lead Fast | 85.300 | 30.548 | 5.180 | 83,950 |
| Late Both | 86.306 | 30.554 | 4.904 | 58,699 |
| Delay | 86.598 | 31.016 | 4.904 | 58,986 |
| Group | 87.477 | 30.750 | 4.904 | 58,948 |
| Group Cache | 87.625 | 31.260 | 4.904 | 59,838 |
| Single Write | 85.721 | 30.245 | 4.904 | 59,143 |

The [cycle profile](writes-profile.csv.gz) sampled every 100,003
user cycles in forward and reverse passes of 360 landscape frames
each. Shares include unresolved samples in the denominator.

| Build | All samples | Fast loop | Fallback | Combined share |
|---|---:|---:|---:|---:|
| Lead Fast | 209,864 | 28,619 | 18,841 | 22.61% |
| Late Both | 205,185 | 37,165 | 8,383 | 22.20% |
| Delay | 204,563 | 36,400 | 8,359 | 21.88% |
| Group | 204,884 | 38,653 | 8,327 | 22.93% |
| Group Cache | 209,277 | 40,877 | 8,484 | 23.59% |
| Single Write | 207,423 | 37,036 | 8,545 | 21.97% |

Together `hurry` and `follow` accounted for 45,581 samples in
Single Write and 45,548 in Late Both. This profile gives little
evidence of a change in the combined cost of those loops.

## Safety and output

The `put_group` contract specifies both array updates, including
the overwrite at a shared index. The AnTT proof composes the
optional literal with the ordinary token to show that the queue
stores a valid representation of the consumed input. The `tally`
contract checks which literal or length symbol to count and
whether to increment the distance frequency. Rattle rejected
each of these mutations.

* Always write the ordinary token to the second slot, even
  when the leading literal is absent.
* Count a literal using a length symbol.
* Skip the distance increment for a three-byte match.

These are local properties. The proof does not cover the full
histogram state. Differential tests check bitstream identity.
All six builds matched [archived Shift 8 digests](recovery-choices.csv.gz)
on 52 originals and 156 derived inputs. PNG buffers were compared
directly across builds and the common results decoded with Rust png.
All 52 originals were within 1% of v0.1.0 individually, with
aggregate size 0.036% smaller. All 27,648 timed parallel outputs across both studies
matched the archived input digests, output digests and sizes.

The [mixed sequences](writes-sizes.csv.gz) matched earlier Shift 8
results at all 317 positions. Peak RSS was 8,148 KiB for Lead Fast,
Late Both and Group, 8,152 KiB for Delay and Single Write, and
8,156 KiB for Group Cache. A difference of two pages across builds
does not establish memory savings.

## Replay

See [building and running the drivers](../stripes/README.md#grouping-token-writes-and-symbol-counts)
or analyze the archived results from the repository root.

```sh
for series in 830 831; do
    sweeps=(bench/results/writes-"${series}"*.csv.gz)
    python3 bench/stripes/team_report.py "${sweeps[@]}"
    python3 bench/stripes/cost_study.py --writes --windows "${sweeps[@]}"
done
python3 bench/stripes/cost_study.py --writes --report bench/results/writes-hw.csv.gz
python3 bench/stripes/cost_study.py --writes --memory-ops --report bench/results/writes-ops.csv.gz
python3 bench/stripes/branch_study.py --writes --report bench/results/writes-profile.csv.gz
python3 bench/stripes/index_study.py --writes --report bench/results/writes-sizes.csv.gz
```
