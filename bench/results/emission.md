# Consuming a leading literal during DEFLATE token emission

**Lead Fast reduced CPU time by 1.91% and mean latency by 2.40%
against Shift 8 with identical PNG output.** It saved CPU time in
all eight paired rotations and on 23 of 24 photos. Lead Tail used
more CPU time in every rotation. Keep Lead Fast as a candidate for
a quieter host. The public library and CLI remain serial.

## Matched Kodak sweeps

We ran four 24-round sweeps with seeds [8250](emission-8250.csv.gz),
[8251](emission-8251.csv.gz), [8252](emission-8252.csv.gz)
and [8253](emission-8253.csv.gz). Each build encoded 2,304 timed
frames. We rotated the driver order and gave each one the same
photo order and priming frames. The eight workers shared two
tasks per four-core CPU set. Each parallel build used Shift 8 row
boundaries and writable input. Both serial controls were warmed.

Mean elapsed and CPU time average the 24 per-photo medians after
pooling observations. CPU time sums scheduled runtime over all
tasks. Max wait is the largest per-task increase in Linux run
queue delay during the call. P95 uses the nearest rank over
individual observations. The wall and wait percentiles can refer
to different frames.

| Build | Mean ms | CPU ms | P95 ms | Median max wait ms | P95 max wait ms | vs v0.1.0 |
|---|---:|---:|---:|---:|---:|---:|
| v0.1.0 | 16.126 | 15.653 | 19.695 | 0.306 | 3.592 | 1.00× |
| Current serial | 10.063 | 9.797 | 12.774 | 0.208 | 2.423 | 1.60× |
| Shift 8 | 4.106 | 7.982 | 7.894 | 2.815 | 6.197 | 3.93× |
| Lead Fast | 4.008 | 7.830 | 7.860 | 2.731 | 6.136 | 4.02× |
| Lead Tail | 4.144 | 8.078 | 8.201 | 2.825 | 6.453 | 3.89× |
| Lead Both | 4.084 | 7.932 | 7.847 | 2.762 | 6.176 | 3.95× |

The host was busy. Even the unchanged Shift 8 averaged 4.106 ms
here versus 0.895 ms in the [earlier experiment](recovery.md).
Its P95 maximum queue delay rose from 0.871 to 6.197 ms.
No build approached a 13× speedup in this run. The paired
comparisons below use the Shift 8 control from the same rotation.

Each cell gives the number of 12-round rotations that improved
and the median relative change across the eight rotations.

| Build | Mean time | CPU time | P95 |
|---|---:|---:|---:|
| Lead Fast | 6/8 (−4.42%) | 8/8 (−1.63%) | 5/8 (−2.32%) |
| Lead Tail | 4/8 (+0.17%) | 0/8 (+1.42%) | 1/8 (+3.03%) |
| Lead Both | 4/8 (−0.10%) | 7/8 (−0.58%) | 4/8 (+1.03%) |

Lead Fast CPU changes ranged from −2.66% to −1.43%. Its P95
changes ranged from −13.09% to +10.73%, with a pooled change of
−0.44%. There is little evidence for a consistent P95 improvement.

## Hardware counters

The [counter run](emission-hw.csv.gz) measured eight processes
per build. Each encoded 18 landscape photos six times. The values
are median user-mode events per frame including startup and I/O.
All tasks inherited CPUs 0–15 without the four-core grouping.

| Build | Instructions M | Cycles M | Branches M | Branch misses |
|---|---:|---:|---:|---:|
| Shift 8 | 87.966 | 36.576 | 5.173 | 81,875 |
| Lead Fast | 85.301 | 35.914 | 5.180 | 82,311 |
| Lead Tail | 88.346 | 36.840 | 5.078 | 76,821 |
| Lead Both | 85.683 | 36.438 | 5.086 | 77,938 |

Lead Fast retired 3.03% fewer instructions and used 1.81% fewer
cycles. Lead Tail reduced branch misses by 6.17% but used 0.72%
more cycles. An [earlier pilot](emission-pilot.csv.gz) overlapped
local verification and saw lower cycle counts for all variants
relative to Shift 8. We kept those results separate.

## How the leading literal works

In a Shift 8 cycle sample over 360 landscape frames, 14.7% of user
cycles landed in `hurry` and 9.2% in `follow`. These loops walk
the plan and produce tokens before the separate Huffman writer
packs their bits. Each step's length determines the next plan
address. Many steps emit a single literal.

[Lead Fast](../stripes/cost/lead-fast.patch) fetches the next
adjacent plan word before it knows whether the current token is
a literal. When it is, the loop takes that literal and uses the
adjacent word for the ordinary step. Otherwise the ordinary step
uses the current word. The generated x86 code selected the plan
word with a conditional move. A separate sample put 13.4% of
Lead Fast cycles in `hurry` and 9.6% in `follow`.

[Lead Tail](../stripes/cost/lead-tail.patch) conditionally consumes
a literal before the ordinary step in `follow`. This loop also
handles complete parts when the fast loop is disabled. Lead Both
uses both changes. Every proposed match still requires validation.
The samples describe where each build spent time. Their percentages
alone cannot establish a speedup.

## Output, memory and verification

All builds matched the [Shift 8 digests](recovery-choices.csv.gz)
on 52 originals, vertical flips, repeated rows and horizontal
mirrors. The four related images from each source ran through a
single persistent encoder per build. We compared the PNG buffers
directly and checked the shared output with Rust png. All 208
inputs matched. On the 52 originals the largest increase over
v0.1.0 was 0.996% and total bytes fell 0.036%.

The [mixed sequences](emission-sizes.csv.gz) checked 317 frame
positions per build. Every size and SHA-256 matched Shift 8.
Peak process RSS reached 8,148 KiB for Lead Fast and Lead Tail,
and 8,152 KiB for Lead Both and Shift 8. A difference of one
4 KiB page gives little evidence for a memory saving.

Rattle checked the combined build for the configured x86-64
target. It rejected 11 mutations including reducing the remaining
space check from two bytes to one independently in each loop.
The proofs cover safe access and the DEFLATE contracts. Equality
to Shift 8, speed and memory use are measured properties.

## Reproduction

See the [build and workload instructions](../stripes/README.md#taking-a-literal-before-the-ordinary-token-step).
To analyze the archived files from the repository root, run

```sh
sweeps=(bench/results/emission-825*.csv.gz)
python3 bench/stripes/team_report.py "${sweeps[@]}"
python3 bench/stripes/cost_study.py --emission --windows "${sweeps[@]}"
python3 bench/stripes/cost_study.py --emission --report bench/results/emission-hw.csv.gz
python3 bench/stripes/index_study.py --emission --report bench/results/emission-sizes.csv.gz
```
