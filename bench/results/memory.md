# Can a reusable PNG encoder stay below 8 MiB?

**Seven workers met all three corpus targets in four sweeps** of the same
24 Kodak photographs. The compact planner with owned input reuse encoded
10.21–13.49× as fast as a warmed v0.1.0, averaged 0.83% more bytes and
reached a maximum observed process peak of 7.730 MiB. This configuration
averaged **665,056 bytes** per PNG against **659,586** for v0.1.0.

The result applies to one in-memory encode on a running team. It requires
AVX-512 and permission to overwrite the input pixels. The public library
and CLI still use the serial codec. See the [earlier fresh-call study](team.md)
for the cost of starting workers per image.

## Repeatability of the seven-worker result

The two studies varied the competing configurations and their order.
All four measured the same compact driver with input reuse. Each speedup
uses the serial control from that sweep. Times are means of per-photo
medians. P95 is the nearest-rank 95th percentile of individual timed calls.

| Study and rounds | v0.1.0 ms | Compact ms | P95 ms | vs v0.1.0 | vs current | Max RSS | Photos meeting both speed and size |
|---|---:|---:|---:|---:|---:|---:|---:|
| [Memory, 14](memory-a.csv.gz) | 10.893 | 0.918 | 1.422 | 11.87× | 6.72× | 7.730 MiB | 12/24 |
| [Memory, 28](memory-b.csv.gz) | 10.744 | 0.859 | 1.398 | 12.51× | 7.15× | 7.730 MiB | 12/24 |
| [Search, 11](balanced-a.csv.gz) | 10.818 | 0.802 | 1.246 | 13.49× | 7.57× | 7.730 MiB | 13/24 |
| [Search, 22](balanced-b.csv.gz) | 11.174 | 1.094 | 2.201 | 10.21× | 5.83× | 7.730 MiB | 8/24 |

**The size target is an aggregate.** Only 13 of the 24 files stayed
within 1% individually. The largest increase was 2.16% on `kodim13`.
Scheduling and CPU load vary on this shared host. Neither 10× on a new
workload nor a hard RSS limit follows from these results.

## Where the memory went

The [storage patch](../stripes/compact.patch) cuts the maximum token
queue from 65,536 to 16,384 entries, saving 192 KiB per worker at full
capacity. For these stripes it halves the hash table from 65,536 to
32,768 entries and keeps a ring of 8,192 recent link positions plus
padding. It also sizes the lead arrays for the active search. These
changes affect compression decisions. Every emitted copy still needs
to satisfy the DEFLATE proof.

The [worker team](../stripes/src/team.rt) can also reuse the raw input
for the final PNG once all workers have finished reading. That choice
preserves the exact encoded bytes for a given planner and worker count.
The 28-round sweep separated the effects of the two changes.

| Planner | Workers | Reuse input | Mean ms | Median peak MiB | Max peak MiB | Size change |
|---|---:|:---:|---:|---:|---:|---:|
| Full | 8 | No | 0.760 | 13.60 | 13.891 | +0.44% |
| Full | 7 | No | 0.880 | 12.36 | 12.641 | +0.36% |
| Full | 7 | Yes | 0.882 | 11.34 | 11.594 | +0.36% |
| Compact | 7 | No | 0.818 | 8.65 | 9.051 | +0.83% |
| Compact | 7 | Yes | 0.859 | 7.72 | 7.730 | +0.83% |
| Compact | 6 | Yes | 0.959 | 7.13 | 7.145 | +0.68% |
| Compact | 8 | Yes | 0.799 | 8.28 | 8.285 | +0.91% |

At seven workers the two changes together reduced the maximum observed
peak by 39%. The eight-worker compact run still exceeded the budget.
Six workers left more memory free but the speedup fell to 9.77× in
the last search sweep.

## Spending some of the savings on compression

The balanced build raises the compact token limit to 24,576 and restores
65,536 hash slots. With six workers it kept **23/24** files within 1%.
Only `kodim13` exceeded that threshold (+1.79%). The mean PNG shrank
to 661,419 bytes (+0.28%). The 22-round repeat missed the speed target.

| Configuration with reuse | 11 rounds | 22 rounds | Max RSS across both | Files within 1% |
|---|---:|---:|---:|---:|
| Balanced, 5 workers | 9.73× | 8.54× | 8.359 MiB | 24/24 |
| Balanced, 6 workers | 11.17× | 9.58× | 7.891 MiB | 23/24 |
| Balanced, 7 workers | 12.57× | 10.21× | 8.590 MiB | 22/24 |
| Compact, 7 workers | 13.49× | 10.21× | 7.730 MiB | 13/24 |

## Reproduce and interpret

Follow the [build and test instructions](../stripes/README.md#memory-experiments)
to repeat the study. The host was a shared AMD Ryzen AI Max+ 395 under
Linux with affinity to CPUs 0–15. The [sequence protocol](team.md#measurement-details)
uses packed RGB8 frames, fixed Paeth and level 6 search. Each process
encodes a priming image followed by one orientation group, one image
at a time. The timer includes worker dispatch, filtering, compression,
checksums, gathering, assembly and any zero-fill for input reuse. It
excludes startup, file and pipe I/O, and decoding.

The [runner](../stripes/measure_team.py) checks residuals, CRCs, decoded
pixels and output digests against independent calls. The four archives
contain 24,726 samples including priming frames. Priming contributes
to peak memory only. The report's Peak MiB is the median of process
high-water marks. Max MiB is the largest sampled Linux VmHWM over all
processes for that row. It includes input storage, resident thread stacks
and retained allocations. The reported memory is specific to these image
sizes and the allocator on this machine.

```sh
for study in memory-a memory-b balanced-a balanced-b; do
    python3 bench/stripes/team_report.py "bench/results/$study.csv.gz"
done
```

The planner builds check the revised array bounds and reject a deliberately
undersized lead array. Buffer reuse and worker coordination are covered
by differential tests. The full PNG round trip remains an open proof.
