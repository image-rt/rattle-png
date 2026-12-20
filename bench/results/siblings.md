# Which CPU sets help Plain 8?

**One worker per two physical cores with both SMT threads eligible
had the lowest typical and all-call mean latency.** Compared with
the four-core control, this placement reduced typical latency by
4.15% and the all-call mean by 7.36%. CPU time increased 2.21%.
Two workers per four cores with SMT had the lowest P95 and P99.

The best typical result was **12.16×** over warmed v0.1.0.
The same placement reached **8.60×** when all slow calls counted
in the arithmetic mean. No placement sustained 13× across this
shared machine's changing load. These results apply to the
experimental benchmark driver. The public API remains serial.

## Results across 240 rounds

Each row contains 5,760 timed calls. Typical time is the mean of
the 24 per-photo medians used in previous studies. All-call mean
is the arithmetic mean over every timed encode. Each speedup
uses the corresponding statistic for v0.1.0.

| Placement | Typical ms | Typical speedup | All-call mean ms | All-call speedup | CPU ms | Peak KiB |
|---|---:|---:|---:|---:|---:|---:|
| v0.1.0 | 11.796 | 1.00× | 12.768 | 1.00× | 11.669 | 6,144 |
| Current serial | 6.882 | 1.71× | 7.636 | 1.67× | 6.793 | 6,144 |
| 4 cores | 1.012 | 11.66× | 1.602 | 7.97× | 6.200 | 7,632 |
| 2 cores | 1.068 | 11.05× | 1.714 | 7.45× | 6.244 | 7,632 |
| 4 cores + SMT | 1.009 | 11.69× | 1.495 | 8.54× | 6.499 | 7,632 |
| 2 cores + SMT | 0.970 | 12.16× | 1.484 | 8.60× | 6.338 | 7,632 |

All 24 images had lower pooled median latency with two cores
plus SMT than with the control. Speedup over v0.1.0 ranged
from 10.80× on `kodim20` to above 13× on one image. Eighteen
reached 12×. Only one image used less CPU time than the control.

### Long calls

| Placement | P95 ms | P99 ms | Wait P95 ms | Calls >2 ms | Calls >4 ms |
|---|---:|---:|---:|---:|---:|
| 4 cores | 3.869 | 5.964 | 2.606 | 1,391 | 251 |
| 2 cores | 4.220 | 6.445 | 3.189 | 1,660 | 345 |
| 4 cores + SMT | 3.614 | 5.664 | 2.345 | 1,146 | 205 |
| 2 cores + SMT | 3.693 | 6.422 | 2.494 | 1,123 | 231 |

Two cores plus SMT reduced P95 by 4.55% and raised P99 by 7.69%
relative to the control. Four cores plus SMT reduced both.
Its all-call mean was only 0.011 ms higher than for two cores
plus SMT, but it used the most CPU. Keep both placements for
latency experiments and the original control for CPU comparisons.
These results do not justify a global affinity policy.

### How often did the gains repeat?

Each cell counts rotations with a lower metric than the four-core
control. We compare the same 12 rounds within each rotation.
For two cores plus SMT, the median paired change in typical
latency was −7.63%. The change ranged from −22.27% to +15.47%.

| Placement | Typical | CPU | P95 | Wait P95 |
|---|---:|---:|---:|---:|
| 2 cores | 12/20 | 4/20 | 8/20 | 7/20 |
| 4 cores + SMT | 11/20 | 0/20 | 15/20 | 15/20 |
| 2 cores + SMT | 15/20 | 2/20 | 15/20 | 15/20 |

Allowing SMT within the same two-core sets reduced typical
latency in 16 of 20 rotations. With SMT available, narrowing the
sets from four cores to two reduced typical latency and CPU time
in 17 rotations each. This isolates the two placement decisions.
It does not establish which CPUs the scheduler actually chose.

## Sensitivity to starting placement

The first six sweeps started on the same CPU pair. The last four
offset that pair by 1, 3, 5 and 7 respectively, keeping the order
of drivers fixed. Two cores plus SMT won on typical latency
against the original control in 9 of 12 initial rotations and 6
of 8 confirmation rotations. Load also changed between sweeps.

Each cell below gives typical speedup over warmed v0.1.0 measured
in the same 24 rounds. The control reached 13.43× in one sweep.
Two cores plus SMT cleared 10× in eight of ten sweeps. All four
placements fell below 10× in the final two sweeps.

| Seed | Offset | 4 cores | 2 cores | 4 cores + SMT | 2 cores + SMT |
|---|---:|---:|---:|---:|---:|
| [8420](siblings-8420.csv.gz) | 0 | 9.44× | 11.82× | 10.58× | 12.18× |
| [8421](siblings-8421.csv.gz) | 0 | 12.11× | 12.03× | 11.66× | 12.05× |
| [8422](siblings-8422.csv.gz) | 0 | 11.51× | 11.90× | 11.42× | 12.21× |
| [8430](siblings-8430.csv.gz) | 0 | 12.03× | 12.24× | 11.93× | 12.27× |
| [8431](siblings-8431.csv.gz) | 0 | 12.61× | 12.66× | 11.84× | 12.46× |
| [8432](siblings-8432.csv.gz) | 0 | 9.91× | 10.71× | 11.95× | 12.78× |
| [8440](siblings-8440.csv.gz) | 1 | 11.75× | 11.81× | 11.76× | 12.00× |
| [8441](siblings-8441.csv.gz) | 3 | 13.43× | 5.10× | 11.74× | 11.69× |
| [8442](siblings-8442.csv.gz) | 5 | 7.35× | 6.93× | 8.09× | 8.11× |
| [8443](siblings-8443.csv.gz) | 7 | 5.21× | 5.05× | 6.24× | 6.40× |

## Experimental design

The [earlier CPU set study](dispatch.md) found that limiting
worker placement could reduce queue delays. Here we test it with
[Plain 8](settle.md) and add simultaneous multithreading (SMT).
All four parallel entries use the same executable, arguments,
eight persistent workers, row boundaries and compression settings.
The executable SHA-256 was
`2f3eb5e3a54f6b5e34ecc09f6b07cfad49dde55d825baf6250c3df377befd698`.

Each placement covers 16 physical cores on the same shared Ryzen
AI Max+ 395. The harness checks the Linux CPU topology and sets
affinity before the warmup frame. It reads each mask back from
the kernel. Actual CPU selection within each set belongs to the
scheduler. SMT here means the second hardware thread is eligible.
Other processes can use those hardware threads in every trial.

| Placement | Workers per set | Example allowed CPUs in first set | CSV driver |
|---|---:|---|---|
| 4 cores, control | 2 | 0–3 | `inplace-plain8` |
| 2 cores | 1 | 0–1 | `inplace-plain8-pair` |
| 4 cores + SMT | 2 | 0–3, 16–19 | `inplace-plain8-smt4` |
| 2 cores + SMT | 1 | 0–1, 16–17 | `inplace-plain8-smt2` |

Both serial controls use CPUs 0–15. Each sweep contains 24 rounds
of all 24 Kodak images. Each 12-round rotation visits all six
drivers in forward and reverse orders, shuffling the photos once
per round for all drivers. Worker placements rotate by one pair
every round. Each worker sees every pair three times per sweep
in the two-core configuration.

Typical time and CPU time average the per-image medians, with CPU
time summed across the tasks in each call. P95 covers individual
calls. Wait is the P95 of the largest per-task run queue delay
during each call, including preemption. The two percentiles can
come from different calls. Ratios use the same sweeps for the
candidate and warmed v0.1.0.

## Correctness and scope

The harness compared each PNG to a one-shot encode after checking
Paeth residuals and decoding with Rust png. All 23,040 timed
parallel encodes matched the [Shift 8 reference](recovery-choices.csv.gz)
on input digest, output digest and size. Each photo stayed within
1% of its v0.1.0 size. Total PNG size was 0.14% lower.

These changes apply to Linux benchmark child tasks. The public
library, CLI, Rattle source and proof obligations are unchanged.
[Harness tests](../stripes/test_siblings.py) check all CPU sets and
rotations, serial controls, unexpected topology, changed PNGs,
missing delays and zero-wait comparisons.

## Replay

See the [build and measurement instructions](../stripes/README.md#plain-8-on-physical-core-pairs-and-smt-siblings).
The archived data can also be checked without the benchmark hardware.

```sh
for phase in '84[23]' 844 84; do
    files=(bench/results/siblings-$phase*.csv.gz)
    python3 bench/stripes/team_report.py "${files[@]}"
    python3 bench/stripes/cost_study.py --siblings --windows "${files[@]}"
done
```
