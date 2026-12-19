# Reducing PNG encode latency with Linux CPU sets

**Two workers sharing four cores lowered mean encode time in all
12 matched rotations and P95 in 10 of them.** Giving each worker
its own pair of cores yielded the lowest pooled P95, down 52% from
5.669 to 2.723 ms. Both configurations used slightly more CPU time.
The best individual sweep reached 14.35× over warmed v0.1.0. No
configuration sustained 13× across the six confirmation sweeps.

This is a Linux benchmark on one shared Ryzen AI Max+ 395. It uses
eight persistent workers, including the caller, and the [Shift 8
encoder](shift.md). The public library and CLI remain serial.

## Which CPU assignment helped?

All four entries run **the same binary with the same arguments**.
The Linux harness restricts each task to a set of allowed logical
CPUs before warmup. The 16 CPUs in this test correspond to distinct
physical cores. Each row below uses all 16, with equal numbers of
tasks per set. The assignments rotate each round. Each task may
move freely inside its set.

The following table pools 144 rounds across seeds 8224–8229, or
3,456 timed frames per configuration. Mean time is the average of
24 per-photo medians. CPU time uses the same calculation on the sum
of scheduled task times. P95 uses the nearest rank of the individual
frames. Wait P95 uses each frame's largest per-task increase in Linux
run queue delay. It includes preemption during encoding. The two
percentiles can come from different frames.

| Workers per CPU set | Mean ms | P95 ms | Wait P95 ms | CPU ms | vs v0.1.0 | vs current serial |
|---|---:|---:|---:|---:|---:|---:|
| 8 on 16 cores | 0.960 | 5.669 | 4.026 | 5.571 | 11.59× | 6.63× |
| 1 on 2 cores | 0.939 | 2.723 | 1.695 | 5.713 | 11.84× | 6.78× |
| 2 on 4 cores | 0.934 | 3.107 | 1.993 | 5.623 | 11.91× | 6.81× |
| 4 on 8 cores | 0.928 | 3.998 | 2.823 | 5.601 | 11.98× | 6.85× |

Each 24-round sweep contains two full rotations of six drivers in
both directions. Each rotation compares a candidate with the shared
16-core control in the same 12 rounds. The two serial controls averaged
11.121 and 6.362 ms across all six sweeps.

| Workers per set | Mean wins | Median change | P95 wins | Median P95 change |
|---|---:|---:|---:|---:|
| 1 on 2 cores | 11/12 | −2.82% | 11/12 | −24.43% |
| 2 on 4 cores | 12/12 | −3.51% | 10/12 | −22.44% |
| 4 on 8 cores | 10/12 | −5.57% | 9/12 | −25.19% |

Two workers per four cores look promising for a dedicated test
on similar hardware. Its pooled P95 fell 45.2% while CPU time rose
0.9%. For latency-sensitive callers, one worker per pair merits a
separate trial. Its CPU time rose 2.5%. The much larger pooled tail
improvement than the median rotation improvement shows how much a
few busy intervals influence P95.

## How often did the encoder reach 13×?

Each entry shows the speedup over warmed v0.1.0, the count of
individual Kodak images reaching 13× in parentheses, and P95 in ms
after the slash. Counts use unrounded medians. Every Kodak image
stayed within 1% of the original PNG size. Links contain the raw CSV.

| Confirmation seed | Shared | 1 on 2 | 2 on 4 | 4 on 8 |
|---|---:|---:|---:|---:|
| [8224](pools-8224.csv.gz) | 11.41× (0) / 6.087 | 11.58× (0) / 2.891 | 11.76× (1) / 3.268 | 11.79× (0) / 4.029 |
| [8225](pools-8225.csv.gz) | 11.53× (4) / 2.673 | 12.05× (1) / 2.088 | 12.44× (4) / 2.555 | 13.12× (12) / 3.387 |
| [8226](pools-8226.csv.gz) | 11.98× (2) / 3.469 | 12.02× (1) / 2.904 | 12.55× (5) / 3.565 | 12.96× (12) / 3.754 |
| [8227](pools-8227.csv.gz) | 14.11× (20) / 1.334 | 14.35× (21) / 1.786 | 14.27× (23) / 1.465 | 14.12× (22) / 1.141 |
| [8228](pools-8228.csv.gz) | 12.24× (5) / 4.754 | 12.01× (1) / 2.118 | 12.61× (9) / 2.507 | 12.05× (3) / 3.752 |
| [8229](pools-8229.csv.gz) | 11.76× (7) / 8.017 | 13.07× (14) / 3.064 | 11.18× (6) / 3.919 | 8.93× (2) / 5.118 |

In sweep 8227, two workers per four cores cleared 13× on 23 of
24 photos. Only `kodim20` fell short at 12.46×. The control already
reached 14.11× overall and had lower P95 than the four-core sets.
The lowest pooled mean came from the eight-core sets, which also
had the slowest mean of the four configurations in sweep 8229.

### Earlier CPU assignment trials

These four exploratory sweeps overlapped local proof or test work.
They predate run queue measurements. They are kept separate from
the six confirmation sweeps, which ran without concurrent builds or
proof checks. Other users' activity varied throughout both series.

| Pilot seed | Shared | 1 on 2 | 2 on 4 | 4 on 8 |
|---|---:|---:|---:|---:|
| [8220](pools-8220.csv.gz) | 4.60× (0) / 9.332 | 6.64× (0) / 6.927 | 5.68× (0) / 7.873 | 4.95× (0) / 8.382 |
| [8221](pools-8221.csv.gz) | 3.19× (0) / 10.305 | 5.75× (0) / 11.864 | 5.18× (0) / 8.966 | 3.69× (0) / 13.105 |
| [8222](pools-8222.csv.gz) | 9.91× (2) / 7.802 | 11.18× (5) / 7.004 | 9.30× (0) / 5.766 | 10.58× (4) / 8.213 |
| [8223](pools-8223.csv.gz) | 6.94× (0) / 6.163 | 10.86× (2) / 4.164 | 8.44× (1) / 4.199 | 9.34× (0) / 5.238 |

In these eight rotations, the four-core sets reduced P95 eight
times with a median change of −20.16%. The two-core sets lowered
mean time in every rotation but lowered P95 in only four.

## Did smaller start barriers help?

A separate experiment varied how the caller releases the seven
background workers. The [grouped driver](../stripes/lanes/dispatch.patch)
keeps all 16 CPUs available to every task. It splits the workers
round-robin across two, four or seven barriers and visits them in
order after routing. The control uses one shared start barrier.

| Seed | Shared barrier | 2 groups | 4 groups | 7 groups |
|---|---:|---:|---:|---:|
| [8210](dispatch-8210.csv.gz) | 4.78× (0) / 8.507 | 4.37× (0) / 9.629 | 4.84× (0) / 8.218 | 5.17× (0) / 8.556 |
| [8211](dispatch-8211.csv.gz) | 3.84× (0) / 8.142 | 3.85× (0) / 8.293 | 4.06× (0) / 8.072 | 3.70× (0) / 8.323 |
| [8212](dispatch-8212.csv.gz) | 2.56× (0) / 9.188 | 2.49× (0) / 9.521 | 2.42× (0) / 9.495 | 2.65× (0) / 9.086 |
| [8213](dispatch-8213.csv.gz) | 10.95× (0) / 2.897 | 11.21× (0) / 2.645 | 10.71× (0) / 2.130 | 10.66× (0) / 2.197 |
| [8214](dispatch-8214.csv.gz) | 12.05× (4) / 1.803 | 11.48× (1) / 1.938 | 11.51× (0) / 1.840 | 11.18× (0) / 2.028 |

The first three seeds used the initial implementation with the
participant count inline. A local build overlapped seed 8211. The
last two used the checked helper and recorded queue delay. In these
last 48 rounds, four groups cut pooled P95 from 2.490 to 2.027 ms
but increased the mean from 0.972 to 0.998 ms and CPU time from
5.743 to 5.950 ms. All three variants had higher pooled mean time
than the shared barrier. We kept the shared barrier in every CPU
placement run. The two experiments do not measure an interaction
between placement and grouping.

## Output and memory

The [CPU set](pools-sizes.csv.gz) and [grouped start](dispatch-sizes.csv.gz)
checks each covered 317 frame positions per configuration, including
noise and changes between images. All PNG hashes and byte counts
matched the [prior Shift 8 results](shift-sizes.csv.gz). Distinct
PNGs also passed independent pixel decoding. All 52 tuning images
stayed within 1% of their individual v0.1.0 sizes, with aggregate
growth of −0.036%. The maximum measured RSS was 8,156 KiB for the
two-core sets and at most 8,152 KiB elsewhere. The smallest margin
was 36 KiB under 8 MiB. These are observed peaks on the tested inputs.

See the [build and measurement instructions](../stripes/README.md#worker-wakeup-and-cpu-placement).
To replay the confirmation data from the repository root, run

```sh
python3 bench/stripes/team_report.py bench/results/pools-822[4-9].csv.gz
python3 bench/stripes/cost_study.py --pools --windows bench/results/pools-822[4-9].csv.gz
python3 bench/stripes/team_report.py bench/results/dispatch-821[34].csv.gz
python3 bench/stripes/cost_study.py --dispatch --windows bench/results/dispatch-821[34].csv.gz
for study in dispatch pools; do
    python3 bench/stripes/index_study.py "--$study" --report "bench/results/$study-sizes.csv.gz"
done
```
