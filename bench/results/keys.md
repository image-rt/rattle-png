# Limiting the size increase for each photograph

**All 24 Kodak photos stayed within 1% of their own v0.1.0 file size**
with six workers selecting DEFLATE match keys from Paeth residuals.
The largest increase was **0.826%** on `kodim10`. Total bytes fell
**0.077%**. On twelve separate photos, eleven met the target. The rule is
a heuristic calibrated on Kodak and carries no general size guarantee.

## What changed

The [balanced planner](memory.md) hashes three or five consecutive bytes
to find possible matches. The [sampled variant](../stripes/residual.rt)
looks at one filtered byte every 64 bytes, starting just after the first
filter tag in each stripe. It treats each sample as a signed byte and
averages the absolute values. At a mean of 8 or higher, both key choices
become three bytes. Otherwise, the planner keeps its original choices.
A match candidate must still be checked against the input before it can
be emitted. Each worker runs one search and produces one stripe.

We compared three-byte and five-byte key choices on Kodak before choosing
the threshold. For six workers, thresholds from 6 through 12 all passed
the size check when combining independently encoded control stripes.
The compiled driver uses 8. The other twelve photos were reserved until
after this rule was fixed.

| Encoder | Mean Kodak bytes | Total change | Worst growth | Within 1% |
|---|---:|---:|---:|---:|
| v0.1.0 serial reference | 659,586 | 0.000% | 0.000% | 24/24 |
| Balanced | 661,419 | +0.278% | +1.790% | 23/24 |
| Always short | 665,226 | +0.855% | +3.454% | 10/24 |
| Sampled | 659,080 | −0.077% | +0.826% | 24/24 |

On `kodim13`, the sampled policy reduced the balanced result from
857,381 to 847,765 bytes. The third of six stripes accounted for 9,110
of the 9,616 bytes saved. Across Kodak, the selector used short keys
for 37 of 144 stripes. The fixed short policy was costly on other inputs,
especially `kodim07`.

On the twelve additional RGB photos the sampled policy averaged 629,310
bytes (+0.172%). Its largest increase was 1.307% on `picsum-116`.
These were JPEGs decoded and center-cropped to the same 768 × 512 frame
size. They were used only for size and correctness checks.

## Dictionary control

The [size study](../stripes/key_study.py) also tested keeping the preceding
32 KiB of filtered history at every stripe boundary. This control used
Python's zlib 1.4 at level 6, with identical row boundaries and sync flushes.
It compares raw DEFLATE lengths. The result does not establish how much
the Rattle planner would save with a shared dictionary.

Reusing history saved 0.350% overall on Kodak but only 871 bytes (0.099%)
on `kodim13`. The Rattle implementation keeps independent histories and
the existing open-prefix proof. It changes the search keys without adding
a dependency between workers.

The [per-photo data](key-sizes.csv) includes input hashes, byte counts,
one decision per stripe (`S` for short and `B` for balanced), and both
zlib controls. For each image the harness reconstructs the sampled file
from the controls' individual IDAT chunks and checks exact bytes, Paeth
rows and decoded pixels. AnTT checks the selector can return only 3 or 5.
The full PNG round trip and worker coordination remain test-covered.

## Timing and memory

Two sweeps on CPUs 0–15 measured the cost of each key strategy with
the same process lifetime and fixed worker count. Speedups compare
means of per-photo median encode times with warmed v0.1.0 in that run.
The first two sweeps missed the combined target. Six workers met both
size and memory limits. Seven exceeded the memory budget.

| Sampled workers | Rounds | v0.1.0 ms | Sampled ms | P95 ms | Speedup | Max RSS | Worst growth |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 6 | [16](keys-a.csv.gz) | 11.629 | 1.210 | 1.907 | 9.61× | 7.891 MiB | +0.826% |
| 6 | [24](keys-b.csv.gz) | 12.063 | 1.355 | 6.671 | 8.91× | 7.891 MiB | +0.826% |
| 7 | 16 | 11.629 | 1.141 | 2.537 | 10.20× | 8.590 MiB | +0.910% |
| 7 | 24 | 12.063 | 1.307 | 7.813 | 9.23× | 8.590 MiB | +0.910% |

An [interleaved 16-round placement study](keys-affinity.csv.gz) tested
whether keeping six workers on cores sharing an L3 cache helped.
We applied each CPU mask to every driver, including both serial controls.

| Allowed CPUs | v0.1.0 ms | Sampled ms | Speedup | Max RSS |
|---|---:|---:|---:|---:|
| 0–15, both L3 groups | 12.064 | 1.311 | 9.20× | 7.895 MiB |
| 0–7, first group | 11.822 | 1.352 | 8.75× | 7.891 MiB |
| 8–15, second group | 12.555 | 2.043 | 6.15× | 7.895 MiB |
| 0–31, including SMT | 11.763 | 1.326 | 8.87× | 7.891 MiB |

The single-cache masks both ran slower here. Other work shared the
machine, so these timings cannot establish a hardware-only effect.

## Comparing the three candidates under 8 MiB

This [30-round comparison](keys-budget.csv.gz) ran the previous compact
and balanced candidates alongside the sampled policy on CPUs 0–15.
The original serial encoder took 12.007 ms and the current serial
encoder took 7.090 ms.

| Policy | Workers | Encode ms | vs original | Max RSS | Total growth | Worst growth | Within 1% |
|---|---:|---:|---:|---:|---:|---:|---:|
| Compact | 7 | 1.168 | 10.28× | 7.730 MiB | +0.83% | +2.163% | 13/24 |
| Balanced | 6 | 1.288 | 9.32× | 7.891 MiB | +0.28% | +1.790% | 23/24 |
| Sampled | 6 | 1.293 | 9.28× | 7.898 MiB | −0.08% | +0.826% | 24/24 |

**No row reached all three goals in this comparison.** The sampled
configuration needed about 0.092 ms less per encode to reach 10×.
Four photos reached 10× individually with this configuration.

## Reproduction

See the [instructions](../stripes/README.md#sampling-paeth-residuals) and
[measurement protocol](team.md#measurement-details). This study used Linux
on a shared AMD Ryzen AI Max+ 395 with AVX-512, reusable workers and
owned inputs. It measured one PNG at a time, including key selection,
synchronization, compression and assembly. As in the [memory study](memory.md),
the clock includes restoring writable input space. The peak is the largest
sampled process VmHWM, including priming calls. File growth uses the original
serial level 6 result for each input. P95 covers individual timed calls.

The size controls used ImageMagick 7.1.2-36 and Python zlib 1.4.
The JPEG inputs are identified by stem and decoded RGB hash in the
size table. The timing archives contain only Kodak data. Regenerate the
tables with the following command.

```sh
for run in a b affinity budget; do
    python3 bench/stripes/team_report.py "bench/results/keys-$run.csv.gz"
done
```
