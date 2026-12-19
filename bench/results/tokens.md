# Can the fast token loop defer checking its successor?

**Late Both is the most promising candidate for reducing CPU
time.** It beat Lead Fast on scheduled CPU time in 11 of 12
paired rotations and cut branch misses by 31.37% on landscape
photos. Pooled CPU savings were 0.90% in the primary run and
0.85% in the follow-up. Mean latency moved in opposite directions.

Keep Lead Fast as the latency reference. No variant sustained
13× over warmed v0.1.0. These builds are isolated experiments.
The public CLI and library remain serial.

## What the variants do

The original Lead Fast path loads the next plan word before
emitting the current token. It can fall back to the general
`follow` loop if this future word has an unusable length.
[Late](../stripes/cost/late.patch) keeps the early load and
checks the length once the word is selected for use. A leading
literal may advance the cursor before selection. A length of zero
or two cannot trigger this advance.

Starting from Late, [Late Limit](../stripes/cost/late-limit.patch)
moves the two-byte reservation test to the loop condition.
[Late Early](../stripes/cost/late-early.patch) allows the fast
path on mixed parts before 32 KiB of history is available.
It checks the match distance before reading the source bytes.
Late Both combines these two changes. The builds use the same
Shift 8 boundaries, eight workers and level 6 compression policy.

## Timing

Each of [8280](tokens-8280.csv.gz), [8281](tokens-8281.csv.gz),
[8282](tokens-8282.csv.gz) and [8283](tokens-8283.csv.gz) ran 28
rounds of 24 Kodak images on a shared Ryzen AI Max+ 395. All seven
builds appeared in every position in both directions twice per
sweep. With four sweeps that gives eight paired rotations and
2,688 timed calls per build. Two tasks shared each four-core set
in the parallel builds.

Elapsed and CPU times average 24 per-image medians across all
rounds. CPU time sums scheduled runtime across tasks. P95 uses the
nearest rank across all timed calls. Wait is the P95 of the largest
run queue delay among tasks during a call.

| Build | Mean ms | CPU ms | P95 ms | Wait ms | vs v0.1.0 |
|---|---:|---:|---:|---:|---:|
| v0.1.0 | 15.678 | 15.291 | 20.822 | 4.696 | 1.00× |
| Current serial | 9.725 | 9.501 | 12.573 | 2.470 | 1.61× |
| Lead Fast | **3.043** | 7.662 | 7.235 | 5.546 | **5.15×** |
| Late | 3.169 | 7.658 | 7.487 | 5.865 | 4.95× |
| Late Limit | 3.116 | 7.633 | **7.010** | 5.413 | 5.03× |
| Late Early | 3.148 | 7.611 | 7.232 | 5.952 | 4.98× |
| Late Both | 3.104 | **7.593** | 7.169 | 5.600 | 5.05× |

Lead Fast mean latency ranged from 1.274 to 4.803 ms across
sweeps. Run queue delays varied substantially on this host.
Late Both used less CPU time on 20 of 24 pooled image medians
and in all eight rotations. It reduced mean elapsed time in
three rotations and increased pooled mean latency by 1.98%.

The following comparisons use the control in each 14-round
rotation. The last two columns report scheduled CPU time.

| Control | Trial | Lower CPU | Median change | Range |
|---|---|---:|---:|---:|
| Lead Fast | Late | 4/8 | −0.32% | −0.98% to +1.04% |
| Lead Fast | Late Limit | 6/8 | −1.00% | −4.38% to +0.48% |
| Lead Fast | Late Early | 6/8 | −0.68% | −3.97% to +0.08% |
| Lead Fast | Late Both | 8/8 | −1.08% | −2.49% to −0.85% |
| Late | Late Limit | 7/8 | −0.58% | −3.44% to +0.01% |
| Late | Late Early | 7/8 | −0.85% | −3.03% to +0.67% |
| Late | Late Both | 8/8 | −1.24% | −1.87% to −0.01% |
| Late Limit | Late Both | 5/8 | −0.55% | −1.45% to +2.42% |
| Late Early | Late Both | 5/8 | −0.29% | −1.09% to +1.98% |

## Follow-up under lower queue delays

We added [8290](tokens-8290.csv.gz) and [8291](tokens-8291.csv.gz)
after reviewing the primary results, when host load was falling.
The binaries and settings were unchanged. These 56 rounds are
reported separately. The median maximum queue delay for Lead Fast
fell from 1.872 ms in the primary run to 0.165 ms here.

| Build | Mean ms | CPU ms | P95 ms | vs v0.1.0 |
|---|---:|---:|---:|---:|
| v0.1.0 | 10.914 | 10.767 | 12.582 | 1.00× |
| Current serial | 6.204 | 6.119 | 7.350 | 1.76× |
| Lead Fast | 1.004 | 5.192 | 2.906 | 10.87× |
| Late | **0.957** | 5.204 | 2.951 | **11.41×** |
| Late Limit | 0.979 | 5.207 | 2.903 | 11.15× |
| Late Early | 1.012 | **5.141** | 2.902 | 10.78× |
| Late Both | 0.989 | 5.147 | **2.785** | 11.03× |

Late had the lowest pooled mean but a higher P95 than Lead Fast
in all four rotations. Late Both reduced pooled latency by 1.46%
and improved P95 in all four rotations. Its individual sweep
speedups over warmed v0.1.0 were 12.80× and 8.89×. Against Lead
Fast it reduced CPU time and mean latency in three rotations each.
The CPU savings are more consistent across the two experiments
than the changes in elapsed time.

## Where the work moved

The [hardware counters](tokens-hw.csv.gz) are median user-mode
events per frame over ten processes per build. Each process
encoded the 18 landscape Kodak photos six times, including
startup and I/O in the counts. All tasks inherited CPUs 0–15
in both hardware studies.

| Build | Instructions M | Cycles M | Branches M | Branch misses |
|---|---:|---:|---:|---:|
| Lead Fast | 85.300 | 32.675 | 5.180 | 84,094 |
| Late | 84.390 | 32.525 | 4.951 | 82,356 |
| Late Limit | 83.711 | 33.481 | 4.725 | 82,534 |
| Late Early | 87.178 | 33.617 | 5.195 | 58,212 |
| Late Both | 86.306 | 33.087 | 4.904 | 57,712 |

Late Limit retired the fewest instructions. Entering the fast
loop before the full history window was available reduced branch
misses at the expense of extra instructions. Late Both cut
branch misses by 31.37% against Lead Fast but used slightly more
cycles on this separate landscape workload.

The [cycle profile](tokens-profile.csv.gz) sampled every 100,003
user cycles in two passes of 360 landscape frames per build.
The second pass reversed the build order. Shares use all symbols,
including unresolved samples, as the denominator.

| Build | Samples | In `hurry` | In `follow` | Combined share |
|---|---:|---:|---:|---:|
| Lead Fast | 209,822 | 27,926 | 18,535 | 22.14% |
| Late | 216,664 | 28,199 | 19,375 | 21.96% |
| Late Limit | 207,671 | 26,461 | 18,930 | 21.86% |
| Late Early | 222,459 | 39,189 | 8,273 | 21.34% |
| Late Both | 224,880 | 37,928 | 8,334 | 20.57% |

Early entry moved work from `follow` to `hurry`. Late Both more
than halved the fallback samples relative to Lead Fast but the
fast loop gained about 10,000 samples. Together the two loops
accounted for 46,262 samples, close to Lead Fast's 46,461.
The smaller share alone does not establish a speedup.

## Proofs and output checks

The new [loop invariant](../stripes/cost/late.patch) ties the
preloaded plan word to the cursor. Reusing the previous index
after the cursor advances stays in bounds, yet fails the proof.
We also checked that allowing the two-step path on the last
reserved byte or removing the short-history distance check
causes a proof failure. These checks concern local safety and
cursor tracking. Whole-stream identity is tested separately.

All five builds matched the [Shift 8 digests](recovery-choices.csv.gz)
on 52 originals and 156 derived images. We compared PNG buffers
directly across builds and decoded the common output with Rust png.
The 52 originals stayed within 1% of v0.1.0 individually, with
total size 0.036% smaller. All 20,160 timed parallel encodes also
matched the archived input digests, output digests and PNG sizes.

The [mixed sequences](tokens-sizes.csv.gz) checked 317 positions
per build, including repeated calls on changing content.
Peak RSS ranged from 8,144 to 8,152 KiB. This two-page spread
does not establish a memory advantage. Median pre-call RSS was
7,556 KiB for all five parallel builds in both timing studies.

## Replay

Follow the [build and measurement instructions](../stripes/README.md#deferring-the-next-token-check)
or read the archived files from the repository root.

```sh
for series in 828 829; do
    sweeps=(bench/results/tokens-"${series}"*.csv.gz)
    python3 bench/stripes/team_report.py "${sweeps[@]}"
    python3 bench/stripes/cost_study.py --tokens --windows "${sweeps[@]}"
done
python3 bench/stripes/cost_study.py --tokens --report bench/results/tokens-hw.csv.gz
python3 bench/stripes/branch_study.py --tokens --report bench/results/tokens-profile.csv.gz
python3 bench/stripes/index_study.py --tokens --report bench/results/tokens-sizes.csv.gz
```
