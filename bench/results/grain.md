# Does splitting the work into sixteen stripes help?

**Keep eight stripes with [Assist](steal.md) for further experiments.**
At sixteen stripes, letting idle workers take extra jobs reduced mean
latency by 8.39% and 3.27% against fixed pairs on the two CPU layouts.
Assist still beat both sixteen-stripe policies on typical and mean
latency in every matched rotation. Six of 52 originals exceeded the
1% file size limit at sixteen stripes.

## What changed

Each parallel encoder uses eight persistent workers including the
caller. Plain 8 gives each worker one stripe. Assist also lets the
caller claim unstarted stripes. The [new driver](../stripes/lanes/grain.patch)
splits the image into sixteen contiguous stripes. It reuses one
DEFLATE workspace per worker and keeps a separate result for each
stripe. Once worker i finishes stripe i, it immediately proceeds
to the second half of the image.

* **Paired 16** assigns the worker stripe 8 + i.
* **Take 16** starts with the same job, then checks every other
  stripe of matching parity in the second half. The alternating
  hash table widths make parity important. Each probe skips busy
  or completed jobs. Workers can only take jobs that have yet to start.

Both policies use the same binary. A completion barrier keeps all
results in place until every worker finishes scanning. The caller
then collects in image order. Changing from eight stripes to sixteen
also changes DEFLATE boundaries, workspace use and synchronization.
The comparison between Paired 16 and Take 16 isolates the scheduling
choice within the new driver.

## Matched timings

The shared Ryzen AI Max+ 395 had a one-minute load average of
131–186 at sweep starts. Compare rows within each table. The
[previous sweeps](steal.md) ran under different conditions.
Each row below covers 72 rounds of 24 Kodak photos, or 1,728
timed encodes after warmup. Both serial controls used CPUs 0–15.

Typical latency and CPU time average the per-photo medians. CPU
time adds scheduled runtime across tasks. Mean includes every timed
call. P99 uses nearest rank. Wait is the P95 of the largest task
run queue delay in a call. Peak is maximum process RSS. Speedup
uses all-call mean relative to warmed v0.1.0.

### Two workers per four physical cores

| Policy | Typical ms | Mean ms | CPU ms | P99 ms | Wait ms | Peak KiB | Speedup |
|---|---:|---:|---:|---:|---:|---:|---:|
| v0.1.0 | 17.355 | 18.467 | 15.689 | 36.309 | 10.607 | 6,144 | 1.00× |
| Current serial | 10.927 | 11.556 | 9.829 | 22.171 | 7.279 | 6,144 | 1.60× |
| Plain 8 | 4.837 | 5.299 | 7.800 | 12.038 | 7.546 | 7,628 | 3.49× |
| Assist | 4.593 | 4.903 | 7.762 | 11.067 | 6.176 | 8,036 | 3.77× |
| Paired 16 | 5.170 | 5.683 | 8.068 | 13.511 | 7.820 | 7,788 | 3.25× |
| Take 16 | 4.880 | 5.206 | 8.095 | 12.312 | 7.318 | 9,124 | 3.55× |

### One worker per pair of physical cores with SMT

| Policy | Typical ms | Mean ms | CPU ms | P99 ms | Wait ms | Peak KiB | Speedup |
|---|---:|---:|---:|---:|---:|---:|---:|
| v0.1.0 | 17.933 | 19.264 | 15.619 | 39.286 | 12.118 | 6,144 | 1.00× |
| Current serial | 11.521 | 12.310 | 9.830 | 24.658 | 8.000 | 6,144 | 1.56× |
| Plain 8 | 4.044 | 4.603 | 7.822 | 13.589 | 7.323 | 7,632 | 4.19× |
| Assist | 3.711 | 4.113 | 7.784 | 11.493 | 6.234 | 8,432 | 4.68× |
| Paired 16 | 3.970 | 4.546 | 8.103 | 14.342 | 8.015 | 7,788 | 4.24× |
| Take 16 | 3.823 | 4.397 | 8.119 | 12.949 | 8.172 | 8,840 | 4.38× |

Take 16 used about 4.3% more CPU time than Assist on both layouts.
Mean latency rose 6.18% and 6.89%, and P99 rose 11.24% and 12.67%.
The wait measurement includes OS scheduling effects. It cannot
separate the cost of the barrier from other sources of delay.

### How often did Take 16 win?

Each 12-round rotation runs all six encoders in both directions.
Counts below give rotations where Take 16 had the lower value.

| CPU set | Control | Typical | Mean | CPU | P99 |
|---|---|---:|---:|---:|---:|
| Four cores | Paired 16 | 6/6 | 6/6 | 1/6 | 3/6 |
| Four cores | Assist | 0/6 | 0/6 | 0/6 | 2/6 |
| Two + SMT | Paired 16 | 4/6 | 5/6 | 2/6 | 4/6 |
| Two + SMT | Assist | 0/6 | 0/6 | 0/6 | 2/6 |

A separate [trace](grain-owners.csv.gz) recorded 192 frames per
layout. On four-core sets, 487 of 1,536 second jobs changed owner
across 187 frames. One worker finished up to five stripes including
its primary. With SMT pairs, 320 of 1,536 changed owner across 172
frames and the maximum was four. Timed calls omitted owner tracing.

## Output and memory

The [mixed sequences](grain-sizes.csv.gz) covered 317 positions per
policy. Both eight-stripe policies matched the [previous outputs](steal-sizes.csv.gz).
The two sixteen-stripe policies matched each other. Across all
13,824 timed parallel encodes, input hashes, PNG hashes and byte
counts agreed with references for the corresponding stripe count.

| Policy | Mixed peak KiB | Total bytes on 52 originals | vs v0.1.0 | Within 1% |
|---|---:|---:|---:|---:|
| Plain 8 | 8,152 | 33,589,065 | −0.036% | 52/52 |
| Assist | 9,016 | 33,589,065 | −0.036% | 52/52 |
| Paired 16 | 8,392 | 33,688,139 | +0.259% | 46/52 |
| Take 16 | 10,216 | 33,688,139 | +0.259% | 46/52 |

Sixteen stripes added 99,074 bytes over eight stripes across the
52 originals. The six exceptions relative to v0.1.0 were kodim13
(+1.219%), picsum-111 (+1.214%), picsum-116 (+1.352%), picsum-129
(+1.004%), 1-black-moon (+1.515%) and 5-eyed (+1.436%).

## Verification scope

Rattle checked bounds and parity for the second job index and rejected
a mutant that could select the wrong workspace width. The [Z3 model](../stripes/lanes/grain.py)
checks coverage of compatible jobs and exactly one claim per second
job for teams of 2, 4, 6 and 8. It assumes serialized access to each
slot, a successful first probe on a free lock, publication before
unlock and completion of all scans before collection. A unit stride
can miss a compatible job. Early collection allows duplicate work.
The model does not prove thread progress or the entire implementation.

[Tests](../stripes/test_grain.py) cover requests for 1–16 workers,
short images, RGB and RGBA, frame reuse and forced transfers. An
even team of at most eight doubles its stripe count if every job
can have at least one row. Other cases use one stripe per worker.
For 208 original and transformed inputs, each new schedule matched
a fresh Plain 8 encode configured for sixteen stripes byte for byte.
Rust png decoded the results back to the input pixels. The public
library and CLI remain serial.

## Replay

The [measurement commands](../stripes/README.md#splitting-eight-workers-across-sixteen-stripes)
give the build steps and seed order. Replay the archives from the
repository root with Bash.

```sh
for prefix in 847 848; do
    mode=--grain
    if (( prefix == 848 )); then mode=--grain-smt; fi
    files=(bench/results/grain-"$prefix"*.csv.gz)
    python3 bench/stripes/team_report.py "${files[@]}"
    python3 bench/stripes/cost_study.py "$mode" --windows "${files[@]}"
done
python3 bench/stripes/index_study.py --grain --report bench/results/grain-sizes.csv.gz
python3 bench/stripes/grain_study.py --report bench/results/grain-owners.csv.gz --sizes bench/results/grain-sizes.csv.gz
```
