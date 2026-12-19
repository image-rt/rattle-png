# Can SIMD speed up the reverse DEFLATE planner?

**Checking eight cover flags together reduced pooled wall time by
6.0% against Handoff.** Guards won two of three sweeps and used
1.7% more CPU time overall. Computing two neighboring suffix minima
with SIMD was slower than Handoff in every sweep. Keep both paths in
the benchmark. The public library and CLI remain serial.

## Kodak on a busy host

Each of [A](suffix-a.csv.gz), [B](suffix-b.csv.gz) and
[C](suffix-c.csv.gz) rotated eight builds over 16 rounds, covering
each driver position in forward and reverse order. Columns A–C show
mean per-photo median times in ms. The remaining columns pool the
48 rounds before taking the medians. P95 includes all timed calls.
CPU time sums scheduled time across workers.

| Build | A ms | B ms | C ms | Pooled ms | P95 ms | CPU ms | vs v0.1.0 |
|---|---:|---:|---:|---:|---:|---:|---:|
| v0.1.0 | 17.335 | 17.035 | 16.119 | 16.599 | 30.333 | 15.832 | 1.00× |
| Current serial | 10.549 | 10.700 | 10.023 | 10.364 | 18.511 | 9.886 | 1.60× |
| Handoff | 7.158 | 8.235 | 5.973 | 7.316 | 11.017 | 8.326 | 2.27× |
| Quads | 8.279 | 8.300 | 6.409 | 7.550 | 10.792 | 8.387 | 2.20× |
| Ordered | 7.832 | 7.842 | 5.974 | 7.312 | 9.834 | 8.375 | 2.27× |
| Dual | 7.987 | 8.330 | 6.429 | 7.723 | 11.842 | 8.607 | 2.15× |
| Pair | 7.382 | 8.637 | 6.802 | 7.580 | 11.575 | 9.058 | 2.19× |
| Guards | 6.960 | 7.547 | 6.259 | 6.875 | 10.382 | 8.464 | 2.41× |

Guards was 2.8% faster in A and 8.4% faster in B, then 4.8% slower
in C. Ordered had the lowest pooled P95. Handoff used the least CPU
time in all three sweeps. Pair took 8.9–9.1% more CPU time than
Handoff in every sweep. No variant approached 10× on this run.

The shared Ryzen AI Max+ 395 had heavy concurrent load, including
background proof checks during the early measurements. Even the
unchanged Quads build went from 1.183 ms in the [earlier cost
study](cost.md) to 7.550 ms here. Use the controls within each
sweep for comparisons. This experiment cannot predict idle-host
latency. All parallel drivers use seven persistent workers including
the caller on CPUs 0–15, the AVX-512 target including VBMI and the
same [in-place timing boundaries](handoff.md#reproduction-and-scope).
Each call encodes one image and assembles a contiguous PNG.

## Why the two-lane version struggled

[User-space counters](suffix-hw.csv.gz) are medians per frame over
12 rotations of the six parallel drivers. Each process encoded the
18 landscape Kodak images six times. The counts include startup,
coordination and I/O, with PNG output sent to the null device.

| Build | Instructions M | Branches M | Mispredictions | Cycles M |
|---|---:|---:|---:|---:|
| Handoff | 88.335 | 5.179 | 78,204 | 36.786 |
| Quads | 87.659 | 5.177 | 127,928 | 37.095 |
| Ordered | 91.243 | 4.890 | 77,821 | 37.675 |
| Dual | 95.890 | 4.890 | 74,534 | 37.969 |
| Pair | 99.956 | 4.890 | 74,830 | 40.758 |
| Guards | 90.521 | 4.165 | 77,638 | 37.373 |

Ordered moved two match lookups ahead of the literal choices.
Expanding the recurrence in Dual added 4.65 million instructions per
frame. Computing both minima with SIMD in Pair added another 4.07
million. In the generated `wide_plan::add_up`, values move from
general registers to vector lanes and the next suffix cost moves
back. Compared with Handoff, Pair retired 13.2% more instructions
and used 10.8% more cycles. Guards kept the cost calculation scalar
and tested eight flags at once. It removed 19.6% of branches but
used 1.6% more cycles than Handoff.

## Correctness and process memory

[Six transition trials](suffix-transitions.csv.gz) checked every
frame against the other builds and all 52 image hashes against the
[fixed schedule](lanes-sizes.csv). The bytes matched, including on
the 108-frame alternating sequences in both orders. The new drivers
peaked at 8,112–8,116 KiB. Handoff reached 8,120 KiB. This left
at least 72 KiB below 8 MiB on the tested inputs. The 24 Kodak PNGs
averaged 658,367 bytes, 0.18% smaller than v0.1.0, with at most
0.770% growth per image. The existing exception on the larger
corpus remains `1-black-moon` at +1.384%.

The paired build passed Rattle verification and all seven negative
checks. The [Z3 model](../stripes/suffix/prove.py) proves the packed
minimum identity for independent candidates with explicit bounds.
Two tag mutations admit counterexamples. The model, its assumptions
and the Rattle proof scope are described in the [build notes](../stripes/README.md#paired-suffix-costs-and-cover-flags).
Pixel equality, PNG identity and worker behavior are tested separately.

## Reproduce the tables

```sh
python3 bench/stripes/team_report.py bench/results/suffix-{a,b,c}.csv.gz
python3 bench/stripes/cost_study.py --suffix --windows bench/results/suffix-{a,b,c}.csv.gz
python3 bench/stripes/cost_study.py --suffix --report bench/results/suffix-hw.csv.gz
python3 bench/stripes/workspace_study.py --suffix --timed --report bench/results/suffix-transitions.csv.gz
```
