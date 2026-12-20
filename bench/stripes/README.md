# Parallel encoding of one PNG

This experiment splits **one image** into horizontal stripes. The original
driver starts and joins its own Rattle threads on each call. The
[sequence driver](#reusing-workers) keeps the threads alive across calls.
The normal library and CLI use the verified 16-lane Paeth encoder on one
thread. The separate driver here is for trusted RGB8 and RGBA8 fixtures, fixed Paeth, compression level 6 and
1–16 requested threads. It caps the thread count at the number of rows.
Passing 0 to the original driver enables automatic worker selection.
The [adaptive study](../photo/ADAPTIVE.md)
adds level 1 and adaptive search to the same framing and worker tree.

[Latency, peak RSS and file sizes](../results/stripes.md) include the
original codec, scalar Paeth, SIMD and the multi-threaded prototype.

## How the stripes fit together

1. The [SIMD kernel](../../png/src/wide.rt) reads left, above and diagonal
   samples in parallel. Sixteen widened 16-bit lanes evaluate the Paeth
   thresholds without overflow. The scalar loop handles the first pixel and
   any remaining bytes. Decoding still depends on previously restored pixels.
2. A stripe borrows the preceding **raw** row, even across a thread boundary.
   Only the top of the whole image uses zeroes. Deflate match history starts
   fresh in every stripe. That can change the size of the result in either
   direction.
3. The [Rattle extension](fragment.patch) gives each non-final stripe a
   byte-aligned ending using an empty, non-final stored block. The last
   stripe uses the ordinary finalizing compressor. The driver writes a
   single zlib header and combines the stripe Adler-32 sums in row order.
4. Workers compute IDAT CRCs in parallel. The main thread writes a short
   IDAT for the zlib header, one per compressed stripe and one for the
   Adler trailer. All IDATs together carry **one zlib stream**. The extra
   framing costs 12 bytes per additional chunk. One worker retains the
   ordinary single-IDAT layout.

## Proof and test boundaries

The default [row proofs](../../png/proofs/Lib.antt) establish the scalar
prediction formula for every vector lane and the same reconstruction
relation after each batch. In a temporary build the experiment extends
Rattle's blocks and deflate crates. The new prefix contract says that
when the output fits, a decoder can continue on the following blocks
after emitting the stripe's filtered bytes. The stored-block contract also
establishes byte alignment. The upstream checkout and its normal final
stream contracts are unchanged.

Thread orchestration, combining the Adler sums, assembling the chunks and
the complete PNG round trip are checked by tests. They have no end-to-end
functional proof. The prototype asserts that its output buffer fits and
aborts on invalid arguments or resource exhaustion. Thread stacks, match
tables and the extra allocations can raise peak RSS.

## Reproduce

Use the [benchmark prerequisites](../README.md) and full local histories
for rattle-png and the pinned sibling Rattle checkout. The build reads
two crates from Rattle commit `3237c1496bb7566637d2bacf51c67d8c984d4e56`
and applies the [Apache-2.0](LICENSE.rattle) experiment patch inside a
temporary directory. The optional proof test sets BFINAL prematurely
and requires that build to fail after the good build succeeds.

```sh
./check.sh
python3 tests/check_proofs.py
./bench/build.sh
python3 bench/build_compare.py
python3 bench/stripes/build.py --check-proof
python3 bench/stripes/test_stripes.py -v
python3 bench/stripes/test_report.py -v
python3 bench/stripes/measure.py --smoke --rounds 2 --output .work/smoke-stripes.csv
python3 bench/stripes/report.py .work/smoke-stripes.csv
```

For a full run choose an allowed CPU set and fresh output paths.
Omit `--photos` for generated inputs alone. The second command needs
`kodim01.png` through `kodim24.png` in the given directory.

```sh
TMPDIR=/dev/shm taskset -c 0-15 python3 bench/stripes/measure.py \
    --photos /path/to/kodak --output .work/stripes.csv
TMPDIR=/dev/shm taskset -c 0-15 python3 bench/stripes/measure.py \
    --grid /path/to/kodak --output .work/grid.csv
```

The driver uses the [two-barrier protocol](../run.py). The fifth
argument after the executable name selects the worker count on the
stripe driver. The ordinary driver uses that argument for compression
level. Test outputs are decoded by rattle-png, Rust png, libpng and
libspng. Python also verifies framing, CRCs, Adler-32 and the exact
filtered rows across every IDAT boundary.

## Isolate the cost of framing

Rebuild the earlier single-IDAT prototype from `15fabfd` alongside the
split-IDAT driver above. Compare both layouts on exactly the same data.
Fourteen rounds put each encoder in each of seven positions twice, once
in each direction. Before timing, the harness verifies that the concatenated
zlib bytes for a given thread count match across both layouts.

```sh
python3 bench/stripes/build.py --single-idat
TMPDIR=/dev/shm taskset -c 0-15 python3 bench/stripes/measure.py \
    --framing --grid /path/to/kodak --rounds 14 --output .work/framing.csv
python3 bench/stripes/report.py .work/framing.csv
```

## Reusing workers

The [team experiment](../results/team.md) measures one level 6 PNG at a
time on the same workers. It requires Linux and a processor supporting
Rattle's `x86-64-v4+vbmi2+vnni+vpopcntdq` target including AVX-512 VBMI.
The separate wide binaries have no runtime fallback. Build the standard
drivers with `./bench/build.sh` and `python3 bench/build_compare.py` first.

```sh
python3 bench/build_compare.py --series
python3 bench/stripes/build.py --avx512 --check-proof
python3 bench/stripes/test_wide.py
python3 bench/stripes/test_team.py
python3 bench/stripes/test_team_report.py
taskset -c 0-15 python3 bench/stripes/measure_team.py \
    --photos /path/to/kodak --rounds 18 --output .work/team.csv
python3 bench/stripes/team_report.py .work/team.csv
```

The [team](src/team.rt) accepts a sequence of packed frames with identical
dimensions and channels. Each leaf of the worker tree owns one row range.
A barrier releases all workers after the caller loads the next frame.
A second wait precedes gathering the results in row order. Only the caller
reads and writes files. The [sequence harness](series.py) samples the
process before each dispatch and after assembly. It checks all PNG bytes
against separate calls through [the measurement script](measure_team.py).

The worker count includes the caller. The team and serial controls both
encode a priming frame per process. The report lists those sessions under
`warm` and fresh calls under `cold`. See the [measurement details](../results/team.md#measurement-details)
for timing boundaries, the image order and the peak RSS statistic.

## Memory experiments

The [memory study](../results/memory.md) measures two changes independently.
One bounds per-worker search and token storage. The other lets the caller
consume its owned raw pixels to build a single contiguous PNG. Both remain
experimental. The public encoder continues to borrow its input.

Start with the [sequence prerequisites](#reusing-workers), including
the standard and AVX-512 drivers and both serial controls. The following
commands build two additional variants in isolated directories. Each
build applies [the storage changes](compact.patch) after the verified
open-prefix patch. The balanced build then adjusts the hash width and
token capacity in both compression paths.

```sh
python3 bench/stripes/build.py --compact --check-proof
python3 bench/stripes/build.py --balanced --check-proof
python3 bench/stripes/test_compact.py
python3 bench/stripes/test_team.py
python3 bench/stripes/test_team_report.py
taskset -c 0-15 python3 bench/stripes/measure_team.py --memory \
    --photos /path/to/kodak --rounds 28 --output .work/memory.csv
taskset -c 0-15 python3 bench/stripes/measure_team.py --balanced \
    --photos /path/to/kodak --rounds 22 --output .work/balanced.csv
python3 bench/stripes/team_report.py .work/memory.csv
python3 bench/stripes/team_report.py .work/balanced.csv
```

For each worker, the level 6 planner uses two arrays of 4,096 lead
entries. The optional short-match search would need another two arrays.
The revised contract requires that space whenever the short search is
enabled. Both builds must reject a mutation that gives the regular planner
only one array. The smaller history ring stores candidate links. The
32 KiB DEFLATE distance limit and the proof obligations for actual
copies stay unchanged.

The `team` operation allocates a fresh output. The `recycle` operation
waits until the workers have released their read guards, takes the raw
vector under a write lock and passes it to the same assembly function.
It can grow to accommodate a PNG larger than the frame. The timer
includes zero-filling any missing space for the next input. The driver
writes only the encoded prefix and restores the frame length before
reading the next image. In the one-worker case the existing single-IDAT
wrapper still allocates its own output.

## Sampling Paeth residuals

The [key study](../results/keys.md) keeps the balanced memory budget and
changes how the DEFLATE search hashes candidate matches. It uses the same
sequence prerequisites, processor target and input reuse as the memory
experiments. Build the balanced and standard controls first.

```sh
python3 bench/stripes/build.py --short --check-proof
python3 bench/stripes/build.py --residual --check-proof
python3 bench/stripes/test_keys.py
python3 bench/stripes/test_team_report.py
python3 bench/stripes/key_study.py --photos /path/to/kodak \
    --holdout /path/to/other-jpegs > .work/key-sizes.csv
taskset -c 0-15 python3 bench/stripes/measure_team.py --keys \
    --photos /path/to/kodak --rounds 24 --output .work/keys.csv
python3 bench/stripes/team_report.py .work/keys.csv
```

The optional holdout consists of JPEGs center-cropped to 768 × 512 after
resizing to cover the frame. The size study verifies all four encoders
against decoded pixels, then reconstructs each sampled PNG from the exact
IDAT chunks of the two control encoders. It also runs a separate zlib
control with and without up to 32 KiB of prior filtered data per stripe.
The Rattle encoders retain independent match histories across stripes.

To reproduce the CPU placement comparison on the same topology, first
check `lscpu -e=CPU,CORE,CACHE`. CPUs 0–7 and 8–15 each share one L3.
CPUs 16–31 are their SMT siblings. Run the following command with all
32 logical CPUs available. The harness alternates CPU masks for each
orientation group and applies the same mask to serial and parallel runs.

```sh
python3 bench/stripes/measure_team.py --affinity --photos /path/to/kodak \
    --rounds 16 --output .work/keys-affinity.csv
python3 bench/stripes/team_report.py .work/keys-affinity.csv
```

The final paired comparison uses the same serial controls and the
three configurations that stayed below 8 MiB on this corpus.

```sh
taskset -c 0-15 python3 bench/stripes/measure_team.py --budget \
    --photos /path/to/kodak --rounds 30 --output .work/keys-budget.csv
python3 bench/stripes/team_report.py .work/keys-budget.csv
```

## In-place filtering

The [in-place study](../results/inplace.md) uses the same Linux, AVX-512
and serial driver prerequisites as [reusing workers](#reusing-workers).
Each worker owns writable storage for a preceding row, its packed pixels
and one extra byte per row. Before the workers start, the caller saves
each stripe's last raw row in the next stripe's prefix. The first prefix
is zero. This step runs inside the timer.

For a row of `b` bytes and a one-based row index `i`, the raw pixels
start at `b * i`. Each worker walks from bottom to top, computes Paeth
into a single scratch row and writes the filter tag at `b * i + i - 1`,
followed by the residuals. The [loop invariant](proofs/Invariants.antt)
and length contract let Rattle check the bounds and prove that the write
starts at or after the current raw row. Moving the write one byte earlier
must fail verification. This check covers the loop's memory accesses.
Worker coordination and end-to-end PNG equivalence rely on tests.

DEFLATE borrows the filtered slice directly. Workers still allocate
compressed fragments. Once all workers finish, the caller reuses its
stripe allocation for the contiguous PNG, restoring writable space for
the next frame. The one-worker wrapper allocates a separate output.
The driver reads directly into the stripes. Keeping a separate copy of
the original input would add memory and copying costs.

After building the [sequence controls](#reusing-workers), run from the
repository root. The output paths for timed runs must be new.

```sh
python3 bench/stripes/build.py --residual --check-proof
python3 bench/stripes/build.py --residual20 --check-proof
python3 bench/stripes/test_inplace.py
python3 bench/stripes/test_team_report.py
for n in 20 30; do
    taskset -c 0-15 python3 bench/stripes/measure_team.py --inplace \
        --photos /path/to/kodak --rounds "$n" --output ".work/inplace-$n.csv"
done
python3 bench/stripes/team_report.py .work/inplace-20.csv .work/inplace-30.csv
```

The optional size comparison also needs the balanced and short controls
and ImageMagick for the JPEG inputs.

```sh
python3 bench/stripes/build.py --balanced
python3 bench/stripes/build.py --short
python3 bench/stripes/key_study.py --inplace --photos /path/to/kodak \
    --holdout /path/to/other-jpegs > .work/inplace-sizes.csv
```

## Cross-stripe history

The [history experiment](../results/history.md) adds an optional dictionary
to the [in-place encoder](#in-place-filtering). Build its sequence controls
and `--residual20` first. These are isolated benchmark binaries for the
same Linux AVX-512 target. Only the history binaries take an extra argument
in bytes after the input path and before the sequence length.

```sh
python3 bench/stripes/build.py --history --check-proof
python3 bench/stripes/build.py --majority --check-proof
python3 bench/stripes/test_history.py
python3 bench/stripes/test_team_report.py
taskset -c 0-15 python3 bench/stripes/measure_team.py --history \
    --photos /path/to/kodak --rounds 20 --output .work/history.csv
python3 bench/stripes/team_report.py .work/history.csv
for n in 20 30; do
    taskset -c 0-15 python3 bench/stripes/measure_team.py --majority \
        --photos /path/to/kodak --rounds "$n" --output ".work/majority-$n.csv"
done
python3 bench/stripes/team_report.py .work/majority-20.csv .work/majority-30.csv
python3 bench/stripes/history_study.py --photos /path/to/kodak \
    --extra /path/to/other-jpegs --unseen /path/to/reserved-jpegs > .work/history-sizes.csv
```

The size study uses ImageMagick for both optional JPEG directories.
It checks both layouts against each other, compares exact Paeth rows and
stripe cuts, decodes pixels with Rust png, and runs raw zlib controls.
The tests also cover all four readers, repeated frames, the minimum
stripe height and a stream that needs the prior stripe to decode.

For a window of `k` bytes and `b` packed bytes per row, each worker after
the first recomputes `ceil(k / (b + 1))` Paeth rows. Before dispatch,
the caller copies these raw rows and their predecessor into the next
worker's buffer. Each worker then filters backwards as usual and drops
the excess filtered bytes at the front. A single worker, a zero window
or stripes too short for the overlap use independent compression.
The window must be a multiple of the 4 KiB planner part up to 32 KiB.

The [block writer and planner patch](history.patch) constructs a non-final
stored block for the history and starts the search after it. The planner
hashes those bytes and checks matches against the combined input.
The [driver](history-driver.patch) uses a [prefix check](overlap.rt)
for the header, length, complement and payload before skipping the
stored block in the IDAT.
It accounts for just the new bytes in the checksums. The PNG decoder has
already seen the same history in the preceding stripe. The file remains
one zlib stream and needs no external dictionary.

Rattle checks that the [seeded stream](history.rt), including its stored
prefix, represents the combined bytes when it fits. It checks both the
open and final cases. The mutation test restarts the search at zero and
must fail the planner precondition. The choice of overlap, equivalence
of the reconstructed history, removal of the prefix, thread coordination
and final PNG assembly are covered by runtime checks and tests. The
end-to-end composition of the PNG remains outside the proof.

## Bounded row transfers

The [scheduling experiment](../results/lanes.md) starts from the 4 KiB
majority profile. Build the [sequence controls](#reusing-workers) and
`--majority` first. Use the same Linux AVX-512 target as the history study.

```sh
python3 bench/stripes/build.py --lanes --check-proof
python3 bench/stripes/build.py --guarded
python3 bench/stripes/test_lanes.py
python3 bench/stripes/test_lane_report.py
python3 bench/stripes/test_team_report.py
for n in 20 30 24; do
    taskset -c 0-15 python3 bench/stripes/measure_team.py --lanes \
        --photos /path/to/kodak --rounds "$n" --output ".work/lanes-$n.csv"
done
python3 bench/stripes/team_report.py .work/lanes-20.csv .work/lanes-30.csv .work/lanes-24.csv
for run in a b; do
    taskset -c 0-15 python3 bench/stripes/measure_team.py --guarded \
        --photos /path/to/kodak --rounds 24 --output ".work/guard-$run.csv"
done
python3 bench/stripes/team_report.py .work/guard-a.csv .work/guard-b.csv
```

The [team](lanes/team.rt) reads the same initial row ranges on every
frame. Before releasing the workers, the caller [samples vertical
differences](lanes/plan.rt) at 511-byte intervals within each range.
Nearly flat regions get a weight of 72. Light texture gets 120,
moderate to high texture 106 and the remaining cases 100. These weights
are empirical and the samples precede Paeth. Each interior boundary
moves toward its heavier neighbor by half the weight gap in rows.
The selective policy skips gaps below 16. The margin is at most eight
rows, at most one eighteenth of a nominal stripe and small enough to
retain a full history and its Paeth predecessor. If the stripe cannot
support the history, transfers are disabled.

Both neighbors see the same boundary. The caller copies only needed
boundary pixels and the preceding rows into the preallocated margins.
The workers filter the chosen slices in place. Rattle checks that the
boundary calculation stays inside the margin. The mutation test adds
one to the largest right shift. Tests compare actual IDAT cuts with
a Python model and compare the whole PNG with a serial encoder that
reads the original contiguous frame. The parallel transfer protocol
and end-to-end PNG correctness remain test-covered.

The [short destination](lanes/driver.patch) first allows seven eighths
of the new filtered bytes, rounded up, plus the stored history prefix.
If a seeded fragment exceeds that space, it is encoded again using the
original capacity. The [noise check](lanes/guard.rt) uses the full size
immediately for inputs shorter than 32 KiB or when at most one in twelve
sampled residuals has magnitude below four. This check samples every
512 bytes starting after the filter tag. A wrong estimate can still
trigger the retry. The first stripe and stripes without history use
their previous output allocation.

### Separate diagnostics

In both scheduling binaries the numeric argument after the input path
selects fixed (0), eager (1) or selective (2) cuts. The sequence operation
is `inplace`. The `encode` operation supplies the serial reference.
Adding ten to the policy number enables worker timing in the sequence
driver. The timing sweeps above leave the diagnostic output disabled.

```sh
taskset -c 0-15 python3 bench/stripes/lane_study.py trace \
    --photos /path/to/kodak --rounds 24 > .work/trace.csv
taskset -c 0-15 python3 bench/stripes/lane_study.py noise \
    --guarded --rounds 24 > .work/noise.csv
python3 bench/stripes/lane_report.py .work/trace.csv .work/noise.csv
python3 bench/stripes/lane_study.py sizes --guarded --photos /path/to/kodak \
    --extra /path/to/other-jpegs --unseen /path/to/reserved-jpegs > .work/rows.csv
```

## Reusing DEFLATE storage

The [workspace study](../results/workspace.md) uses the Linux AVX-512
[sequence controls](#reusing-workers) and the fixed schedule from the
[noise check](#bounded-row-transfers). Build the standard and series
drivers first. Run each sweep separately on the same CPU set.

```sh
python3 bench/stripes/build.py --guarded
python3 bench/stripes/build.py --workspace --check-proof
python3 bench/stripes/build.py --reserved --check-proof
python3 bench/stripes/test_workspace.py
python3 bench/stripes/test_team_report.py
for id in a b c d; do
    taskset -c 0-15 python3 bench/stripes/measure_team.py --workspace \
        --photos /path/to/kodak --rounds 18 --output ".work/workspace-$id.csv"
done
for id in a b; do
    taskset -c 0-15 python3 bench/stripes/measure_team.py --reserved \
        --photos /path/to/kodak --rounds 28 --output ".work/reserved-$id.csv"
done
python3 bench/stripes/team_report.py .work/workspace-{a,b,c,d}.csv
python3 bench/stripes/team_report.py .work/reserved-{a,b}.csv
taskset -c 0-15 python3 bench/stripes/workspace_study.py \
    --photos /path/to/kodak --extra /path/to/other-jpegs \
    --unseen /path/to/reserved-jpegs --rounds 6 > .work/transitions.csv
python3 bench/stripes/workspace_study.py --report .work/transitions.csv
```

The transition report checks input and output digests against the fixed
rows of [lanes-sizes.csv](../results/lanes-sizes.csv). To use a different
corpus, supply `--reference` with a table produced by `lane_study.py sizes`
on those same images. Keep at least one landscape Kodak photo.

Both `inplace` drivers use the integer after the input path as a mask.
Add 1 for match links, 2 for planner storage, 4 for tokens and 8 for
Huffman tables. A mask of 0 releases them after every call. The
`encode` reference always uses fresh state. The [reserved variant](workspace/reserve.patch)
also allocates the maximum stripe destination up front and initializes
only the part needed by each attempt. This changes reserved capacity
even when RSS stays the same.

The [workspace patch](workspace/deflate.patch) keeps the final DEFLATE
contract and the open fragment contract. Seeded fragments include the
temporary history prefix in their specification. The [token checkout](workspace/writer.rt)
proves the requested length even if the saved vector has another size.
`--check-proof` tests this by weakening the length check to a check for
emptiness. It also reruns the five negative checks from the guarded
driver. Tests compare exact PNG bytes across frames, including a retry
after a misleading noise sample. End-to-end PNG correctness, concurrent
assembly and equivalence between masks remain outside the proof.
Retained scratch can contain previous frame data. The driver does
not provide secure erasure.

## Direct match lookup and smaller DEFLATE buffers

The [mixed-input study](../results/lean.md) uses the same Linux AVX-512
target and [sequence controls](#reusing-workers). Build `--guarded`,
`--workspace` and `--reserved` as in the [workspace study](#reusing-deflate-storage)
before running the tests and sweeps.

```sh
python3 bench/stripes/build.py --direct --check-proof
python3 bench/stripes/build.py --lean --check-proof
python3 bench/stripes/test_workspace.py
for id in a b c d; do
    taskset -c 0-15 python3 bench/stripes/measure_team.py --lean \
        --photos /path/to/kodak --rounds 24 --output ".work/lean-$id.csv"
done
python3 bench/stripes/team_report.py .work/lean-{a,b,c,d}.csv
for mode in fixed timed; do
    flags=()
    if [ "$mode" = timed ]; then flags+=(--timed); fi
    taskset -c 0-15 python3 bench/stripes/workspace_study.py --lean \
        "${flags[@]}" --rounds 8 --photos /path/to/kodak \
        --extra /path/to/other-jpegs --unseen /path/to/reserved-jpegs \
        > ".work/lean-$mode.csv"
    python3 bench/stripes/workspace_study.py --lean "${flags[@]}" \
        --report ".work/lean-$mode.csv"
done
```

All four parallel drivers use mask 15. The [direct patch](workspace/direct.patch)
reads a candidate from the current part of the link ring when the scalar
planner needs it. The [lean patch](workspace/lean.patch) also skips the
unused short-key table and reduces the bit writer's staging buffer to
2 KiB. Both drivers still reserve space for a retry on seeded stripes
and assemble one contiguous PNG before stopping the timer.

The removed scalar lookup table no longer needs the loop invariant
for filling it. A checked helper bounds the distance minus one below
32,768. The negative test accepts one extra distance and requires
Rattle to reject the modified helper. This replaces the old test for
an undersized lookup table in these two builds. The other five
negative checks and the DEFLATE postconditions remain in place.
Tests cover part boundaries, 16-bit index wraparound, retries and
all 16 reuse masks. PNG identity and the memory target are empirical.

## Worker placement and result handoff

The [handoff study](../results/handoff.md) keeps the [lean](#direct-match-lookup-and-smaller-deflate-buffers)
encoder, seven workers, fixed row ranges, mask 15 and one contiguous
PNG. Build the lean and earlier sequence controls first. The placement
commands assume CPUs 0–7 and 8–15 are two L3 groups with distinct
physical cores. Check `lscpu -e=CPU,CORE,CACHE` before interpreting
these host-specific measurements.

```sh
python3 bench/stripes/build.py --handoff --check-proof
python3 bench/stripes/test_handoff.py
for id in a b e f; do
    taskset -c 0-15 python3 bench/stripes/measure_team.py --placement \
        --photos /path/to/kodak --rounds 16 --output ".work/placement-$id.csv"
done
for id in c d; do
    taskset -c 0-15 python3 bench/stripes/measure_team.py --handoff \
        --photos /path/to/kodak --rounds 30 --output ".work/handoff-$id.csv"
done
taskset -c 0-15 python3 bench/stripes/handoff_study.py \
    --photos /path/to/kodak --rounds 16 > .work/handoff-trace.csv
taskset -c 0-15 python3 bench/stripes/workspace_study.py --handoff --timed \
    --photos /path/to/kodak --extra /path/to/other-jpegs \
    --unseen /path/to/reserved-jpegs --rounds 8 > .work/handoff-transitions.csv
```

In `stripes-handoff inplace` the integer after the input path selects
the completion policy. Code 0 waits at a second barrier after the work.
Code 1 lets the caller collect the stripes in order as soon as each
result is ready. Adding 10 enables diagnostic timestamps. The stress
CSV calls this argument `mask` for compatibility with the workspace
study. The `encode` operation uses the fixed serial reference.

Each worker locks its result slot before the dispatch barrier, publishes
its piece, releases the lock and can then approach the next barrier.
The next frame uses the opposite slot. A worker cannot get two frames
ahead because the caller must collect all pieces and join the next
dispatch first. Workers never hold another worker's output lock while
waiting to publish. The caller takes one result at a time and still
assembles the complete PNG before reporting elapsed time.

The per-thread affinity code runs in the Linux benchmark harness at
the first ready marker. It affects only the child process, checks
each assignment and uses only CPUs from the inherited mask. The
caller gets the first CPU of the layout, with other thread IDs taken
in numeric order. Each layout rotates the starting CPU by one per
round. The same L3 layout stays within that group. The split layout
alternates groups. CPU assignment is outside the encode timer.

The six negative proof checks from `--lean` still apply. Tests cover
single-frame termination, alternating slots, retries, thread counts
above the image height and repeated runs across both protocols. The
slot protocol itself has no formal deadlock or progress proof.

## DEFLATE loop costs

The [cost study](../results/cost.md) changes one loop at a time in the
handoff driver. Build the serial controls and `--handoff` as above.
All three experiments use the same seven workers, alternating slots,
level 6 parameters and fixed stripe boundaries. The literal patches
adapt the pinned planner under the [BSD license](cost/LICENSE.zstd).
The suffix-cost changes use the [Rattle license](LICENSE.rattle).

* [Literal](cost/literal.patch) branches on a length of one in
  `hurry`, skipping match validation and the dual token calculation.
* [Batch](cost/batch.patch) checks four adjacent planned lengths
  together in `hurry` and `follow`. Lengths zero and one take the literal
  path. Individual literal writes preserve the token histogram. The
  four bytes must fit before the stop position. In `hurry` there are
  at least 512 extra bytes of input and plan for speculative reads.
  In `follow` the bound check also guards the plan reads.
* [Quads](cost/quads.patch) tests four candidates during the reverse
  cost pass. With no proposed length and no covering match, it adds
  the four literal prices in reverse order, saving every suffix cost.

The batch negative test reduces the remaining length check from four
to three in `follow`. The build must reject the resulting proof goals.
The contracts cover DEFLATE validity and bounds. Equality to the
previous compressed bytes is checked separately on test inputs.

```sh
python3 bench/stripes/build.py --cost literal
python3 bench/stripes/build.py --cost batch --check-proof
python3 bench/stripes/build.py --cost quads
python3 bench/stripes/test_cost.py
for id in a b c d; do
    taskset -c 0-15 python3 bench/stripes/measure_team.py --cost \
        --photos /path/to/kodak --rounds 24 --output ".work/cost-$id.csv"
done
taskset -c 0-15 python3 bench/stripes/workspace_study.py --cost --timed \
    --photos /path/to/kodak --extra /path/to/medium \
    --unseen /path/to/reserved-jpegs --rounds 8 > .work/cost-transitions.csv
taskset -c 0-15 python3 bench/stripes/cost_study.py \
    --photos /path/to/kodak --rounds 8 > .work/cost-hw.csv
```

Only the last command requires Linux `perf` and access to grouped
user-space hardware counters. It runs 108 frames per process and
sends PNG output to the null device. The paired and transition runs
above capture complete PNGs. Reporting from archived CSVs requires
neither the hardware nor access to the original photos.

## Paired suffix costs and cover flags

The [suffix experiment](../results/suffix.md) compares two uses of SIMD in
the reverse DEFLATE planner. It reuses the handoff build and Quads
from the [cost study](#deflate-loop-costs) as controls. Each patch
changes only the isolated copy of `wide_plan.rt`.

* [Ordered](suffix/ordered.patch) checks two adjacent positions for
  a covering match, computes both match costs, then settles the two
  literal choices from right to left.
* [Dual](suffix/dual.patch) expands the earlier position into three
  alternatives. Take a match, emit a literal followed by a match,
  or emit two literals and pay the cost after the pair.
* [Pair](suffix/pair.patch) takes the two unsigned minima together
  in a `u64x2` vector and writes both costs and both tagged choices.
* [Guards](suffix/guards.patch) starts from handoff. It combines two
  four-lane vectors to test eight cover flags. When none are set it
  runs eight ordered scalar steps without checking each flag again.

A full match consumes at least three bytes. A shortened three-byte
match has a prohibitive price. The match alternatives that can win
therefore use suffixes beyond the pair. A covering match can change
earlier positions, so each variant returns to the original ordered
path when it encounters one. The end of the loop also uses that path.

The [independent Z3 model](suffix/prove.py) checks that expanding
the scalar minimum preserves the full 64-bit choice. The high word
holds the cost and the low word breaks ties. The model treats both
match candidates as fixed, assumes nonnegative inputs below 2⁶²
and a suffix with zero low word, and assigns both literals tag 1.
These bounds leave room for three terms. Z3 must find counterexamples
if either of the two discarded tags is kept. This proof covers the
algebra under those assumptions. It does not establish that every
planner input meets them or verify the generated machine code.

Build the serial controls, `--handoff` and `--cost quads` first.
The optional model uses uv to run the script with its pinned Z3
dependency. Rattle checks the actual DEFLATE and memory contracts.
The negative proof test weakens the minimum index for a pair from
two to one and requires verification to fail.

```sh
for variant in ordered dual guards; do
    python3 bench/stripes/build.py --suffix "$variant"
done
python3 bench/stripes/build.py --suffix pair --check-proof
uv run bench/stripes/suffix/prove.py
python3 bench/stripes/test_suffix.py
for id in a b c; do
    taskset -c 0-15 python3 bench/stripes/measure_team.py --suffix \
        --photos /path/to/kodak --rounds 16 --output ".work/suffix-$id.csv"
done
taskset -c 0-15 python3 bench/stripes/workspace_study.py --suffix --timed \
    --photos /path/to/kodak --extra /path/to/medium \
    --unseen /path/to/reserved-jpegs --rounds 6 > .work/suffix-transitions.csv
taskset -c 0-15 python3 bench/stripes/cost_study.py --suffix \
    --photos /path/to/kodak --rounds 12 > .work/suffix-hw.csv
```

## Planner storage and hash widths

The [layout study](../results/layout.md) starts with the handoff driver.
It tests two changes independently and together.

* [Shared](layout/shared.patch) uses one 4,096-element u16 array for
  two phases. The measuring pass consumes every near offset before the
  chooser overwrites that array with distances and long-match flags.
  This saves 8 KiB of declared storage per worker.
* [Fused](layout/fused.patch) removes a 4,608-element u64 cost table,
  saving 36 KiB per worker. The high 32 bits of a settled step carry
  its suffix cost. The low bits select the token. Cost lookups mask
  away those bits before arithmetic, including when a long match
  spans several 258-byte steps. The two cells before the step array
  and the 512 cells beyond the part remain available for lookahead.
* Packed combines both changes. Smallindex also uses a 15-bit hash
  instead of 16 bits for inputs above 2,048 bytes. This saves another
  64 KiB per such worker. Both use the same 20 Ki-token queue.
* [Alternating](layout/alternating.patch) uses the smaller index only
  on odd-numbered lanes, counting from zero. The reference and the
  persistent driver both set workspace bit 4 from lane parity. The
  low four bits still control buffer reuse. Hash collisions can change
  match choices, so comparisons of PNG bytes hold the hash policy
  and the number of stripes fixed.

The patches adapt the pinned [Rattle](LICENSE.rattle) and
[BSD-licensed planner](cost/LICENSE.zstd) sources in a temporary
directory. The negative test weakens the fused cost bound to allow
a slice one word too short for length 255. Rattle must reject it.
The tests exercise scalar tails, wide plans, long matches, short
output retries and persistent index selection.

Build the usual serial controls, `--handoff`, `--cost quads` and
`--suffix guards` first. The counters require Linux perf and support
for the requested user-space events on the host.

```sh
for variant in shared fused smallindex alternating stable; do
    python3 bench/stripes/build.py --layout "$variant"
done
python3 bench/stripes/build.py --layout packed --check-proof
python3 bench/stripes/test_layout.py
python3 bench/stripes/test_index.py
for mode in layout index alternating; do
    for id in a b c; do
        taskset -c 0-15 python3 bench/stripes/measure_team.py "--$mode" \
            --photos /path/to/kodak --rounds 16 --output ".work/$mode-$id.csv"
    done
done
taskset -c 0-15 python3 bench/stripes/workspace_study.py --layout --timed \
    --photos /path/to/kodak --extra /path/to/medium \
    --unseen /path/to/reserved-jpegs --rounds 6 > .work/layout-transitions.csv
taskset -c 0-15 python3 bench/stripes/index_study.py --photos /path/to/kodak \
    --extra /path/to/medium --unseen /path/to/reserved-jpegs > .work/layout-all-sizes.csv
taskset -c 0-15 python3 bench/stripes/cost_study.py --layout \
    --photos /path/to/kodak --rounds 12 > .work/layout-hw.csv
taskset -c 0-15 python3 bench/stripes/cost_study.py --layout --cache \
    --photos /path/to/kodak --rounds 12 > .work/layout-cache.csv
```

## One prefix per stripe

[Stable](stable.rt) samples one byte every 64 bytes after the first
filter tag. It excludes the 4 KiB history. Each absolute signed
residual contributes at most 16. A mean below 5 selects a five-byte
prefix. Otherwise a mean below 8 with fewer than 1/16 zero samples
selects four bytes. The remaining stripes use three bytes.

The [planner change](layout/stable.patch) avoids relinking when both
prefixes are identical and the secondary table is disabled. Each
worker keeps its previous 15- or 16-bit hash width. Rattle checks
the prefix range and arithmetic. The proof suite also rejects a
six-byte result from the new selector. Compression ratio, peak
memory and concurrency remain empirical. See the [results](../results/stable.md).

Start from the same handoff prerequisites and input directories as
the layout study. These AVX-512 builds consume writable pixels. The
three fixed builds are controls for checking the complete stripe
IDATs. The `--unseen` directory is the earlier wallpaper set, now
included in tuning. The timing report uses a 12× threshold for this
study and retains 10× for the earlier studies.

```sh
for variant in alternating fixed3 fixed4 fixed5; do
    python3 bench/stripes/build.py --layout "$variant"
done
python3 bench/stripes/build.py --layout stable --check-proof
python3 bench/stripes/test_stable.py
for id in a b c d; do
    taskset -c 0-15 python3 bench/stripes/measure_team.py --tuning \
        --photos /path/to/kodak --rounds 12 --output ".work/stable-$id.csv"
done
taskset -c 0-15 python3 bench/stripes/index_study.py --tuning \
    --photos /path/to/kodak --extra /path/to/medium \
    --unseen /path/to/reserved-jpegs > .work/stable-sizes.csv
python3 bench/stripes/stable_study.py --photos /path/to/kodak \
    --extra /path/to/medium --unseen /path/to/reserved-jpegs > .work/stable-keys.csv
taskset -c 0-15 python3 bench/stripes/cost_study.py --tuning \
    --photos /path/to/kodak --rounds 8 > .work/stable-hw.csv
taskset -c 0-15 python3 bench/stripes/cost_study.py --tuning --cache \
    --photos /path/to/kodak --rounds 8 > .work/stable-cache.csv
```

## Validating planned matches

The [match probe study](../results/probes.md) holds the Stable
prefix, worker count and stripe boundaries fixed. It varies how
DEFLATE checks a proposed match against the input before emitting
a token.

* [Early](layout/early.patch) permits the fast loop in the first
  32 KiB. It stops when a distance exceeds the available prefix and
  returns control to the ordinary loop.
* [Word](layout/word.patch) builds on Early and checks the first
  eight bytes with a word comparison in the fast loop.
* [Narrow](layout/narrow.patch) starts from Stable and checks eight
  bytes in both loops. It retains the original 32 KiB start condition.

Long matches still require validation through their entire proposed
length. The AnTT changes apply prefix equality from the eight-byte
comparison. The Narrow negative test weakens the remaining input
bound to seven bytes and expects the proof to fail.

Use the same prerequisites as the Stable study. The ranked timing
run uses diagnostic mode 11 in a separate process. Linux thread IDs
do not identify stripe order. The report sorts scheduled CPU times
within each call and keeps the measured elapsed times in stripe order.

```sh
python3 bench/stripes/build.py --layout stable
python3 bench/stripes/build.py --probe early
python3 bench/stripes/build.py --probe word
python3 bench/stripes/build.py --probe narrow --check-proof
python3 bench/stripes/test_rank.py
python3 bench/stripes/test_probes.py
taskset -c 0-15 python3 bench/stripes/rank_study.py --photos /path/to/kodak \
    --rounds 16 > .work/probes-rank.csv
for id in a b c d; do
    taskset -c 0-15 python3 bench/stripes/measure_team.py --probes --rounds 12 \
        --photos /path/to/kodak --output ".work/probes-$id.csv"
done
taskset -c 0-15 python3 bench/stripes/measure_team.py --probes --rounds 48 \
    --seed 8195 --photos /path/to/kodak --output .work/probes-confirm.csv
# Separate follow-up after the builds, proof checks and tests finish.
for seed in 8196 8197 8198; do
    taskset -c 0-15 python3 bench/stripes/measure_team.py --probes --rounds 24 \
        --seed "$seed" --photos /path/to/kodak --output ".work/probes-after-$seed.csv"
done
taskset -c 0-15 python3 bench/stripes/rank_study.py --photos /path/to/kodak \
    --rounds 16 > .work/probes-rank-after.csv
taskset -c 0-15 python3 bench/stripes/rank_study.py --narrow --photos /path/to/kodak \
    --rounds 16 > .work/probes-rank-narrow.csv
taskset -c 0-15 python3 bench/stripes/index_study.py --probes \
    --photos /path/to/kodak --extra /path/to/medium \
    --unseen /path/to/reserved-jpegs > .work/probes-sizes.csv
taskset -c 0-15 python3 bench/stripes/cost_study.py --probes --rounds 8 \
    --photos /path/to/kodak > .work/probes-hw.csv
```

## Shifting the first two stripe boundaries

The [shift experiment](../results/shift.md) starts from Narrow. Its
[driver patch](lanes/shift.patch) reuses the existing vertical
difference sampler. Within each original stripe the driver samples
a byte every 511 bytes and compares it with the byte one row below.
An absolute difference greater than one counts as active. It tests
the next two stripes only if less than one sixth of the first stripe
is active. Both neighbors must have active fractions of at least
one sixth and less than two fifths.

An eligible first stripe takes up to 8, 12 or 16 rows. The second
cut advances by half the actual shift, rounded down. Only the first
worker gets extra input space. The second worker slides data into
the space left by the rows it gave away. On every frame the caller
starts with the same nominal partition. It restores the PNG predictor
row and DEFLATE dictionary before dispatch.

The transfer is limited to a quarter of the nominal height and must
leave room for the 4 KiB overlap and its preceding row. It is disabled
with fewer than three stripes or without enough history. Rattle checks
the returned shift against the margin. The negative build increases
the shift by one. Serial stripe comparison, independent pixel decoding
and repeated frame transitions test the complete protocol.

Use the same prerequisites and JPEG directories as the match probe
study. From the repository root in Bash, run

```sh
python3 bench/stripes/build.py --probe narrow
python3 bench/stripes/build.py --shift --check-proof
python3 bench/stripes/test_shift.py
inputs=(--photos /path/to/kodak --extra /path/to/medium --unseen /path/to/reserved-jpegs)
for n in 1 2 3; do
    taskset -c 0-15 python3 bench/stripes/index_study.py --shifts "${inputs[@]}" > ".work/shift-sizes$n.csv"
done
python3 bench/stripes/shift_study.py "${inputs[@]}" > .work/shift-repeated.csv
for seed in 8200 8201 8202 8203 8204 8205 8206 8207 8208 8209; do
    taskset -c 0-15 python3 bench/stripes/measure_team.py --shifts --rounds 24 \
        --seed "$seed" --photos /path/to/kodak --output ".work/shift-$seed.csv"
done
taskset -c 0-15 python3 bench/stripes/rank_study.py --narrow \
    --photos /path/to/kodak > .work/shift-rank-narrow.csv
for n in 8 12 16; do
    taskset -c 0-15 python3 bench/stripes/rank_study.py --shift "$n" \
        --photos /path/to/kodak > ".work/shift-rank-$n.csv"
done
```

## Worker wakeup and CPU placement

The [scheduling study](../results/dispatch.md) holds the Shift 8
PNG bytes fixed. It varies either the release of waiting workers or
their CPU assignments. Both modes check output identity against the
same eight-worker control, including the warmup frame.

* `--dispatch` builds a [grouped start barrier](lanes/dispatch.patch).
  The caller finishes routing before entering each group in order.
  A worker locks its alternating result slot before joining its group.
  The caller can collect results only after joining all groups. For
  one worker the group list is empty. The hundreds digit selects the
  maximum group count, so 402 requests four groups with Shift 8 and
  412 adds timing details. Rattle checks the participant formula and
  bounds. The negative build omits the caller. These checks leave
  progress and the ordering between threads to runtime tests.
* `--pools` runs the original Shift executable for every parallel
  entry. On the Ryzen AI Max+ 395 used here, CPUs 0–15 are distinct
  physical cores in two L3 domains of eight cores. Verify the layout
  with `lscpu -e=CPU,CORE,CACHE`. Rotate the caller and the other
  seven Linux tasks across eight pairs of CPUs, merging adjacent
  pairs for the four- and eight-core sets. Each mask is applied
  once at the first frame gate and checked by reading it back.
  The shared control inherits all sixteen CPUs.
* `--waits` reads the second field of each thread's Linux
  `schedstat` alongside scheduled CPU time. Each observation stores
  the largest per-thread increase between frame gates. This includes
  time spent runnable while preempted. Sleeping on a barrier is
  excluded. The gate snapshots also cover some protocol overhead
  outside the encoder clock. Zero can indicate unavailable accounting.

Use the same inputs and serial controls as the Shift experiment above.

```sh
python3 bench/stripes/build.py --shift
python3 bench/stripes/build.py --dispatch --check-proof
python3 bench/stripes/test_dispatch.py
inputs=(--photos /path/to/kodak --extra /path/to/medium --unseen /path/to/reserved-jpegs)
for study in dispatch pools; do
    taskset -c 0-15 python3 bench/stripes/index_study.py "--$study" "${inputs[@]}" > ".work/$study-sizes.csv"
    python3 bench/stripes/index_study.py "--$study" --report ".work/$study-sizes.csv"
    seeds=(8213 8214)
    if [[ $study == pools ]]; then seeds=(8224 8225 8226 8227 8228 8229); fi
    for seed in "${seeds[@]}"; do
        taskset -c 0-15 python3 bench/stripes/measure_team.py "--$study" --waits --rounds 24 \
            --seed "$seed" --photos /path/to/kodak --output ".work/$study-$seed.csv"
    done
    python3 bench/stripes/team_report.py .work/"$study"-82*.csv
    python3 bench/stripes/cost_study.py "--$study" --windows .work/"$study"-82*.csv
done
```

## Trying a shorter DEFLATE match

The [shortening experiment](../results/shortening.md) varies which
candidates the wide planner prices at ordinary positions. Every build
uses the Shift 8 cuts. The original planner tries a literal, the full
match and a match one byte shorter. Special covering steps and the
scalar planner retain their existing behavior.

* [Whole](layout/whole.patch) omits the shorter candidate. That removes
  a suffix lookup, a price adjustment and the 256-word adjustment table.
* [Whole4](layout/whole4.patch) additionally checks four cover bits at
  once. If any is set, the loop processes the rightmost position on its
  own before attempting another group. Whole and Whole4 must agree
  byte for byte.
* [Smooth](layout/smooth.patch) reuses the existing prefix sample.
  Starting after the first filter tag, it samples every 64th filtered
  byte of the stripe, excluding history. Interpret the bytes as signed,
  take absolute values and cap each at 16. If the mean is strictly
  below four, use Whole for ordinary wide positions. Other stripes
  retain both match lengths. Smooth keeps space for both paths.
  Rattle checks that a simplified stripe belongs to the five-byte
  prefix class. The negative test raises the threshold from four to
  six. The check does not prove a file size or latency bound.

Use the same fixed Paeth level 6 controls and CPU layout as the
[placement study](#worker-wakeup-and-cpu-placement). The latency
and memory runs assign two tasks per four cores to every parallel
driver. The separate Linux perf runs inherit CPUs 0–15 for all tasks.
The label `stripes-pool4` identifies the Shift 8 control in both CSV
formats. Hardware counters include startup and I/O and use landscape
images only.

```sh
python3 bench/stripes/build.py --shift
python3 bench/stripes/build.py --shortening whole
python3 bench/stripes/build.py --shortening whole4
python3 bench/stripes/build.py --shortening smooth --check-proof
python3 bench/stripes/test_shortening.py
inputs=(--photos /path/to/kodak --extra /path/to/medium --unseen /path/to/reserved-jpegs)
taskset -c 0-15 python3 bench/stripes/index_study.py --shortening "${inputs[@]}" > .work/shortening-sizes.csv
taskset -c 0-15 python3 bench/stripes/shortening_study.py "${inputs[@]}" > .work/shortening-choices.csv
taskset -c 0-15 python3 bench/stripes/cost_study.py --shortening --rounds 8 \
    --photos /path/to/kodak > .work/shortening-hw.csv
for seed in 8234 8235 8236 8237; do
    taskset -c 0-15 python3 bench/stripes/measure_team.py --shortening --waits --rounds 24 \
        --seed "$seed" --photos /path/to/kodak --output ".work/shortening-$seed.csv"
done
python3 bench/stripes/team_report.py .work/shortening-823[4-7].csv
python3 bench/stripes/cost_study.py --shortening --windows .work/shortening-823[4-7].csv
python3 bench/stripes/shortening_study.py --report .work/shortening-choices.csv \
    --timings .work/shortening-823[4-7].csv
```

## Keeping the shorter candidate on selected stripes

The [size recovery experiment](../results/recovery.md) keeps Shift 8
row cuts and the two-workers-per-four-cores placement above. Shift4
applies the grouped cover test alone. This must preserve the Shift 8
bitstream. Whole4 gives the speed comparison when every ordinary wide
step discards the shorter match.

[Rebate](layout/rebate.patch) uses the same signed and capped sample
as Smooth. Only stripes with mean below 3.5 and fewer than half zero
samples use the full-match shortcut. They also subtract 64 units of
1/256 bit from the estimated distance price shared by both planners.
This only influences which tokens the planner selects. The estimator
keeps the same DEFLATE symbols and extra bits. Other stripes use Shift4.

The decision check encodes [Quarter](layout/quarter.patch) separately
with both changes always on. For each stripe, W requires a complete
Quarter IDAT and S requires a Shift 8 IDAT. The offline
`undiscounted` control assembles the same choices with Whole4 in
place of Quarter. Rust png decodes this control and every tested
encoder output. The study also reverses the pixels within each row
while preserving their channel order.

Rattle checks that the shortcut implies a five-byte prefix class.
The negative test raises the residual threshold from 3.5 to 5.5.
Neither compression ratio nor latency is a theorem.

Use the same serial controls and image directories as above.

```sh
python3 bench/stripes/build.py --shift
for variant in whole4 shift4 quarter; do
    python3 bench/stripes/build.py --shortening "$variant"
done
python3 bench/stripes/build.py --shortening rebate --check-proof
python3 bench/stripes/test_recovery.py
inputs=(--photos /path/to/kodak --extra /path/to/medium --unseen /path/to/reserved-jpegs)
taskset -c 0-15 python3 bench/stripes/index_study.py --recovery "${inputs[@]}" > .work/recovery-sizes.csv
taskset -c 0-15 python3 bench/stripes/shortening_study.py --recovery "${inputs[@]}" > .work/recovery-choices.csv
taskset -c 0-15 python3 bench/stripes/cost_study.py --recovery --rounds 8 \
    --photos /path/to/kodak > .work/recovery-hw.csv
for seed in 8240 8241 8242 8243 8246 8247 8248 8249; do
    taskset -c 0-15 python3 bench/stripes/measure_team.py --recovery --waits --rounds 24 \
        --seed "$seed" --photos /path/to/kodak --output ".work/recovery-$seed.csv"
done
```

## Taking a literal before the ordinary token step

The [emission experiment](../results/emission.md) uses the Shift 8
plan, row cuts and CPU placement from the size recovery experiment.
The plan encodes a length in the low nine bits of each step. The
existing `Blocks.literal_if` stores one literal at the next free token
slot. A flag of one counts it and advances the cursor. A flag of zero
leaves the cursor and histogram unchanged so the next write can
overwrite that slot.

* [Lead Fast](cost/lead-fast.patch) reads the adjacent plan word in
  `hurry` before deciding whether to take a literal. If the length is
  one, it consumes that byte and selects the adjacent word. Otherwise
  it keeps the original step. The existing match checks still apply.
  Either a doubtful step or a reservation with less than two bytes
  left returns control to `follow`.
* [Lead Tail](cost/lead-tail.patch) conditionally takes a literal
  when the length is below three in `follow`. The ordinary step
  then uses the updated input position. This loop also handles
  entire parts where `hurry` is disabled.
* Lead Both applies the two patches together. Each iteration
  reserves room for up to two tokens. The separate tokens preserve
  block boundaries and symbol counts.

The Rattle negative tests weaken each two-byte guard to one byte.
The contracts check safe access and DEFLATE correctness. Tests
separately require byte equality to Shift 8. The mixed input study
checks sizes and digests across all drivers and repeated frames.
The related-image check compares the actual encoded buffers in
each four-frame sequence and validates them against archived
[Shift 8 digests](../results/recovery-choices.csv.gz) and decoded pixels.

Use the serial controls from the earlier studies. The separate perf run
inherits CPUs 0–15. The latency and mixed input runs assign two workers
to each four-core set.

```sh
python3 bench/stripes/build.py --shift
python3 bench/stripes/build.py --emission lead-fast
python3 bench/stripes/build.py --emission lead-tail
python3 bench/stripes/build.py --emission lead-both --check-proof
python3 bench/stripes/test_emission.py
inputs=(--photos /path/to/kodak --extra /path/to/medium --unseen /path/to/reserved-jpegs)
taskset -c 0-15 python3 bench/stripes/shortening_study.py --emission "${inputs[@]}"
taskset -c 0-15 python3 bench/stripes/index_study.py --emission "${inputs[@]}" > .work/emission-sizes.csv
for seed in 8250 8251 8252 8253; do
    taskset -c 0-15 python3 bench/stripes/measure_team.py --emission --waits --rounds 24 \
        --seed "$seed" --photos /path/to/kodak --output ".work/emission-$seed.csv"
done
taskset -c 0-15 python3 bench/stripes/cost_study.py --emission --rounds 8 \
    --photos /path/to/kodak > .work/emission-hw.csv
```

## Pairing reverse planning and token emission

The [combined study](../results/combined.md) crosses three reverse
planners with the ordinary token loop and Lead Fast. Every build
keeps Shift 8 row cuts, level 6 parameters and the same CPU masks.

| Reverse planner | Ordinary emission | Lead Fast |
|---|---|---|
| Shift 8 | `pool4` | `lead-fast` |
| Shift4 | `shift4` | `lead-shift4` |
| Min4 | `min4` | `lead-min4` |

[Shift4](layout/whole4.patch) checks the four cover flags together
and keeps the shorter match candidate. A cover can rewrite earlier
positions, so the group falls back to the ordered single-step path
if any flag is set. [Min4](layout/min4.patch) also checks the four
ordinary length fields together. If every length is below four,
shortening cannot produce a legal three-byte match. In this case
the loop compares only the full candidate and the literal. Otherwise
all four steps retain both lengths. The last positions of a part
still use the ordinary single-step comparison.

The Rattle contract on `minimum` states that a true result implies
each low byte is at most three. Its AnTT proof uses the fact that
taking the low byte commutes with bitwise OR, and that OR cannot
decrease either unsigned operand. A negative test changes the
threshold from four to five. This checks the predicate used by
the fast path. PNG identity is checked independently by the harness.

With the serial controls and image directories from the preceding
studies, run

```sh
python3 bench/stripes/build.py --shift
python3 bench/stripes/build.py --emission lead-fast
python3 bench/stripes/build.py --shortening shift4
python3 bench/stripes/build.py --combined lead-shift4
python3 bench/stripes/build.py --combined min4
python3 bench/stripes/build.py --combined lead-min4 --check-proof
python3 bench/stripes/test_combined.py
inputs=(--photos /path/to/kodak --extra /path/to/medium --unseen /path/to/reserved-jpegs)
taskset -c 0-15 python3 bench/stripes/shortening_study.py --combined "${inputs[@]}"
taskset -c 0-15 python3 bench/stripes/index_study.py --combined "${inputs[@]}" > .work/combined-sizes.csv
taskset -c 0-15 python3 bench/stripes/branch_study.py --photos /path/to/kodak > .work/combined-profile.csv
for seed in 8260 8261 8262 8263; do
    taskset -c 0-15 python3 bench/stripes/measure_team.py --combined --waits --rounds 16 \
        --seed "$seed" --photos /path/to/kodak --output ".work/combined-$seed.csv"
done
taskset -c 0-15 python3 bench/stripes/cost_study.py --combined --rounds 12 \
    --photos /path/to/kodak > .work/combined-hw.csv
```

A sweep rotates eight executables through all eight positions
in both directions. The paired report compares each parallel build
to Shift 8. It also compares the two emission loops within each
planner and the planner changes with the same emission loop.

## Carrying the suffix price

The reverse planner walks from right to left. At each position it
writes the smaller of two unsigned 64-bit words. The high half holds
the price and the low half records the token. Comparing both halves
preserves the original tie break. Only the price contributes to the
literal candidate one position earlier.

Lead Fast clears the low half of the winner before the next addition.
The following experiments keep Lead Fast and the original cover checks
and change how this price reaches the next step.

* [SplitMin](layout/splitmin.patch) computes a second minimum using
  only the high halves. The incoming price has zero low bits, so
  clearing the literal tag before adding cannot change the high half,
  even if the addition wraps.
* [SplitCmp](layout/splitcmp.patch) uses the same packed comparison
  for the write and for selecting between the two masked prices.
* [Carry32](layout/carry32.patch) passes an unshifted price in a
  64-bit register. After a covering match it also reloads the price
  in this form. The next step shifts it back before adding the literal.
  Rattle proves that the separate minimum of the two prices equals
  the packed winner divided by 2³². The negative test shifts the
  match by 33 bits instead of 32.

The proof concerns the local Carry32 result. The following tests check
the entire PNG against Lead Fast, including after long matches and
when reusing workers. Use the serial controls and directories from
the preceding study.

```sh
python3 bench/stripes/build.py --emission lead-fast
python3 bench/stripes/build.py --carry splitmin
python3 bench/stripes/build.py --carry splitcmp
python3 bench/stripes/build.py --carry carry32 --check-proof
python3 bench/stripes/test_carry.py
inputs=(--photos /path/to/kodak --extra /path/to/medium --unseen /path/to/reserved-jpegs)
taskset -c 0-15 python3 bench/stripes/shortening_study.py --carry "${inputs[@]}"
taskset -c 0-15 python3 bench/stripes/index_study.py --carry "${inputs[@]}" > .work/carry-sizes.csv
taskset -c 0-15 python3 bench/stripes/branch_study.py --carry --photos /path/to/kodak > .work/carry-profile.csv
for seed in 8270 8271 8272 8273; do
    taskset -c 0-15 python3 bench/stripes/measure_team.py --carry --waits --rounds 24 \
        --seed "$seed" --photos /path/to/kodak --output ".work/carry-$seed.csv"
done
taskset -c 0-15 python3 bench/stripes/cost_study.py --carry --rounds 8 \
    --photos /path/to/kodak > .work/carry-hw.csv
```

A complete rotation puts each of the six executables in every
position in both directions over 12 rounds. Each paired comparison
uses the parallel Lead Fast control in the same rotation. The
[results](../results/carry.md) include the commands for reading
the archived timings, hardware counters and cycle samples.

## Deferring the next token check

In Lead Fast, `hurry` reads a plan word, conditionally emits a
leading literal, then checks the selected word. Lengths zero and
two fall back to `follow`. For an ordinary step the fast path loads
the successor and tests its length before committing the current
token. This last test can send a valid current step to `follow`
because a later one needs attention.

* [Late](cost/late.patch) leaves the successor test to the next
  iteration. It keeps the early load, the selected length check and
  the check that the input actually contains the requested match.
  A word with length zero or two cannot pass the leading literal
  test, so the cursor stays at the fallback position.
* [Late Limit](cost/late-limit.patch) also computes the last reserved
  position once. The loop runs while the cursor is strictly below
  that position. Saturating subtraction covers an empty reservation.
* [Late Early](cost/late-early.patch) also uses Late, with the original
  reservation test. It lets mixed parts enter the fast path before
  a full 32 KiB of history is available. The match distance must
  fit in the available prefix before the encoder reads a match.
  Otherwise `follow` handles that position.
* Late Both applies the loop limit and short history changes together.

The AnTT invariant now relates the preloaded word to the plan entry
at the current cursor. Length validity is established after the
optional leading literal. A proof mutation reuses the old index for
the successor, which is still in bounds but can select a stale word.
Late Limit and Late Early also test removing their respective room
and distance checks.

With the serial controls and image directories from the preceding
studies, run

```sh
python3 bench/stripes/build.py --emission lead-fast
python3 bench/stripes/build.py --tokens late
python3 bench/stripes/build.py --tokens late-limit --check-proof
python3 bench/stripes/build.py --tokens late-early --check-proof
python3 bench/stripes/build.py --tokens late-both
python3 bench/stripes/test_tokens.py
inputs=(--photos /path/to/kodak --extra /path/to/medium --unseen /path/to/reserved-jpegs)
taskset -c 0-15 python3 bench/stripes/shortening_study.py --tokens "${inputs[@]}"
taskset -c 0-15 python3 bench/stripes/index_study.py --tokens "${inputs[@]}" > .work/tokens-sizes.csv
taskset -c 0-15 python3 bench/stripes/branch_study.py --tokens --photos /path/to/kodak > .work/tokens-profile.csv
for seed in 8280 8281 8282 8283 8290 8291; do
    taskset -c 0-15 python3 bench/stripes/measure_team.py --tokens --waits --rounds 28 \
        --seed "$seed" --photos /path/to/kodak --output ".work/tokens-$seed.csv"
done
taskset -c 0-15 python3 bench/stripes/cost_study.py --tokens --rounds 10 \
    --photos /path/to/kodak > .work/tokens-hw.csv
```

The [paired report](../results/tokens.md) compares every variant
to Lead Fast within the same rotation. It also uses Late as a
second control to isolate the loop limit and short history changes.
Each of the seven executables runs in all seven positions in both
directions over 14 rounds. The last two comparisons measure how
each change performs when the other one is already present.

## Grouping token writes and symbol counts

Late Both can emit a leading literal and then handle a second
literal or a match. The new builds keep the two-token reservation,
the short-history distance check and the original token format.
All four defer the first store until the ordinary step is confirmed.
If validation fails, `follow` resumes at the original cursor.

| Build | Change from the previous stage |
|---|---|
| [Delay](cost/delay.patch) | Keep both original emission methods and defer the first call. |
| [Group](cost/group.patch) | Write the optional literal, emit the ordinary token, then count the leading literal. |
| [Group Cache](cost/groupcache.patch) | Reuse the index in both push helpers instead of rereading the count after each store. This also affects their other callers. |
| [Single Write](cost/singlewrite.patch) | Starting from Group, use one count update for both token stores and calculate the symbol and distance increment together. |

In Single Write, let `pos` be the old token count and `more` the
leading literal flag. The first store writes a candidate literal to
`pos`. The ordinary token goes at `pos + more`, overwriting the
candidate when `more` is zero. The new count is `pos + 1 + more`.
Both stores remain within the reservation. The histogram uses
separate wrapping additions so that two occurrences of the same
literal count twice.

The Rattle contract for `put_group` specifies both stores. The AnTT
proof composes the optional literal and ordinary token to establish
the represented input span and remaining room. The `tally` contract
checks the symbol and distance increment for a literal or match.
Negative tests force a gap in the queue, select a match symbol for
a literal and omit the distance at the shortest legal match length.
Whole PNG comparisons check the effects of histogram updates on
subsequent planning and block selection.

With the serial controls and image directories used above, run

```sh
python3 bench/stripes/build.py --emission lead-fast
python3 bench/stripes/build.py --tokens late-both
for mode in delay group groupcache; do
    python3 bench/stripes/build.py --writes "$mode"
done
python3 bench/stripes/build.py --writes singlewrite --check-proof
python3 bench/stripes/test_writes.py
inputs=(--photos /path/to/kodak --extra /path/to/medium --unseen /path/to/reserved-jpegs)
taskset -c 0-15 python3 bench/stripes/shortening_study.py --writes "${inputs[@]}"
taskset -c 0-15 python3 bench/stripes/index_study.py --writes "${inputs[@]}" > .work/writes-sizes.csv
taskset -c 0-15 python3 bench/stripes/branch_study.py --writes --photos /path/to/kodak > .work/writes-profile.csv
for seed in 8300 8301 8302 8303 8310 8311; do
    taskset -c 0-15 python3 bench/stripes/measure_team.py --writes --waits --rounds 32 \
        --seed "$seed" --photos /path/to/kodak --output ".work/writes-$seed.csv"
done
taskset -c 0-15 python3 bench/stripes/cost_study.py --writes --rounds 12 \
    --photos /path/to/kodak > .work/writes-hw.csv
taskset -c 0-15 python3 bench/stripes/cost_study.py --writes --memory-ops --rounds 12 \
    --photos /path/to/kodak > .work/writes-ops.csv
```

The last command requires the Zen 5 `ls_dispatch` events shown by
`perf list`. These count operations dispatched to the load/store
unit. They do not measure bytes transferred to DRAM. See the
[results](../results/writes.md) for the paired comparisons and a
replay using only archived data.

## Long-match flags and backward updates

The wide planner records a flag for every potential match of at
least eight bytes. The next pass scans these flags backwards.
Both changes below start from Single Write and keep the scan
order, match search and stripe boundaries fixed.

* [Flags 16](layout/flags16.patch) extracts 16 high bits at a time
  and stores two little-endian bytes. The contract checks the bit
  position and available space after seven bytes of padding.
* [Reach 4](layout/reach4.patch) always updates the first four
  positions. If a match reaches back fewer than four bytes, the
  index for each of the other twelve lanes is below 16. These
  indices select zero masks, so the old code rewrote unchanged
  words. The new branch skips those three vectors together.

The combined build checks both contracts. The negative tests
shift the bitmap by a byte and skip the first active lane at
distance four. Use the serial controls and image sets above.

```sh
python3 bench/stripes/build.py --writes singlewrite
for mode in flags16 reach4; do
    python3 bench/stripes/build.py --reach "$mode"
done
python3 bench/stripes/build.py --reach flags16-reach4 --check-proof
python3 bench/stripes/test_reach.py
inputs=(--photos /path/to/kodak --extra /path/to/medium --unseen /path/to/reserved-jpegs)
taskset -c 0-15 python3 bench/stripes/shortening_study.py --reach "${inputs[@]}"
taskset -c 0-15 python3 bench/stripes/index_study.py --reach "${inputs[@]}" > .work/reach-sizes.csv
taskset -c 5 python3 bench/stripes/reach_study.py > .work/reach-runs.csv
taskset -c 0-15 python3 bench/stripes/branch_study.py --reach --photos /path/to/kodak > .work/reach-profile.csv
for seed in 8320 8321 8322 8323 8330 8331; do
    taskset -c 0-15 python3 bench/stripes/measure_team.py --reach --waits --rounds 24 \
        --seed "$seed" --photos /path/to/kodak --output ".work/reach-$seed.csv"
done
taskset -c 0-15 python3 bench/stripes/cost_study.py --reach --rounds 8 \
    --photos /path/to/kodak > .work/reach-hw.csv
taskset -c 0-15 python3 bench/stripes/cost_study.py --reach --memory-ops --rounds 8 \
    --photos /path/to/kodak > .work/reach-ops.csv
```

The single-worker study generates RGB rows with controlled runs
of repeated Paeth residuals. It verifies identical PNG bytes and
decodes each reference before collecting counters. The photo
study rotates all six builds forward and backward in 12 rounds.
Use complete rotations when comparing mean, CPU and P95 times.

## Reverse planning without cover checks on ordinary parts

Single Write settles a 4,096-byte part backwards, checking the high
bit of each step. A marked step covers a range of positions. All
other steps compare a match, its shorter alternative and a literal.

* [Roll 8](layout/roll8.patch) keeps the per-position checks and
  unrolls eight positions at a time. If a marker appears, the
  cursor moves past only the steps already settled.
* [Plain 4](layout/plain4.patch) starts each part with a fresh flag.
  When `lengthen` emits a cover marker, the flag switches off for
  the rest of the part. Marked parts use Single Write's original
  loop. Ordinary parts settle four steps without checking markers.
* [Plain 8](layout/plain8.patch) widens the ordinary loop to eight.
  The fallback still handles four positions at a time.

Both ordinary loops process the last group down to position zero.
The split for this group starts one word before the first step.
The fused table leaves two words between prices and steps. Rattle
checks the split, reads and writes, and the loop measure. The
`ordinary` contract checks both length limits. Its two negative
tests admit a backward reach of 16 or a forward length of 240.
The tests compare the actual output and exercise transitions
between ordinary and marked parts.

With the serial controls and image sets used above, run

```sh
python3 bench/stripes/build.py --writes singlewrite
for mode in roll8 plain4; do
    python3 bench/stripes/build.py --settle "$mode"
done
python3 bench/stripes/build.py --settle plain8 --check-proof
python3 bench/stripes/test_settle.py
inputs=(--photos /path/to/kodak --extra /path/to/medium --unseen /path/to/reserved-jpegs)
taskset -c 0-15 python3 bench/stripes/shortening_study.py --settle "${inputs[@]}"
taskset -c 0-15 python3 bench/stripes/index_study.py --settle "${inputs[@]}" > .work/settle-sizes.csv
taskset -c 5 python3 bench/stripes/reach_study.py --settle > .work/settle-runs.csv
taskset -c 0-15 python3 bench/stripes/branch_study.py --settle --photos /path/to/kodak > .work/settle-profile.csv
for seed in 8340 8341 8342 8343 8350 8351 8360 8361 8362 8363; do
    taskset -c 0-15 python3 bench/stripes/measure_team.py --settle --waits --rounds 24 \
        --seed "$seed" --photos /path/to/kodak --output ".work/settle-$seed.csv"
done
taskset -c 0-15 python3 bench/stripes/cost_study.py --settle --rounds 8 \
    --photos /path/to/kodak > .work/settle-hw.csv
taskset -c 0-15 python3 bench/stripes/cost_study.py --settle --memory-ops --rounds 8 \
    --photos /path/to/kodak > .work/settle-ops.csv
```

## Adjacent suffixes in the fused table

These two builds modify the ordinary loop of Plain 8. Both keep
the original four-step fallback for parts with cover markers.
Each iteration processes four adjacent pairs from right to left.
The previous [paired suffix experiment](../results/suffix.md)
used separate arrays for prices and steps. Here each 64-bit word
holds a price above a token tag.

* [Staged](layout/staged.patch) computes both match candidates
  before committing either winner. The left literal still depends
  on the winning word to its right.
* [Expanded](layout/expanded.patch) compares the left match with
  a literal followed by the right match, then with two literals
  followed by the incoming suffix. Both winners now use the
  incoming price directly.

For a pair starting at `j`, the left match reads `j + len` and
`j + len - 1`. The only lengths that could observe a change at
`j + 1` are 1 and 2. A missing match has a zero low byte and
ordinary matches have length at least 3. Rattle checks the
candidate and pair accesses and proves that prepending retains
the first token's tag. Negative checks weaken the pair bound and
leave the next tag in the sum.

The [Z3 model](suffix/adjacent.py) compares complete packed words.
It includes signed shortening adjustments, wrapping addition, the
alias cases and bounds for ordinary and missing matches. Five
counterexamples exercise illegal lengths, missing headroom and
two tag mistakes. This model uses the price layout and input
bounds described in the study. It runs independently of Rattle.

With the same serial controls and image sets as above, run

```sh
uv run bench/stripes/suffix/adjacent.py
python3 bench/stripes/build.py --writes singlewrite
python3 bench/stripes/build.py --settle plain8
python3 bench/stripes/build.py --adjacent staged
python3 bench/stripes/build.py --adjacent expanded --check-proof
python3 bench/stripes/test_adjacent.py
inputs=(--photos /path/to/kodak --extra /path/to/medium --unseen /path/to/reserved-jpegs)
taskset -c 0-15 python3 bench/stripes/shortening_study.py --adjacent "${inputs[@]}"
taskset -c 0-15 python3 bench/stripes/index_study.py --adjacent "${inputs[@]}" > .work/adjacent-sizes.csv
taskset -c 5 python3 bench/stripes/reach_study.py --adjacent > .work/adjacent-runs.csv
taskset -c 0-15 python3 bench/stripes/branch_study.py --adjacent --photos /path/to/kodak > .work/adjacent-profile.csv
for seed in 8370 8371 8372 8373 8380 8381 8390 8391 8392 8393; do
    taskset -c 0-15 python3 bench/stripes/measure_team.py --adjacent --waits --rounds 24 \
        --seed "$seed" --photos /path/to/kodak --output ".work/adjacent-$seed.csv"
done
taskset -c 0-15 python3 bench/stripes/cost_study.py --adjacent --rounds 8 \
    --photos /path/to/kodak > .work/adjacent-hw.csv
taskset -c 0-15 python3 bench/stripes/cost_study.py --adjacent --memory-ops --rounds 8 \
    --photos /path/to/kodak > .work/adjacent-ops.csv
```

## Caching adjacent suffix prices

[Ring 256](layout/ring256.patch) stores two 32-bit suffix prices
per slot. [Ring 8](layout/ring8.patch) reduces the array to 64
bytes and recovers both prices from the original table for longer
matches. Both retain Plain 8's cover handling, original full token
words and descending evaluation order.

The [Z3 checks](suffix/ring.py) cover the last writer, zero padding,
price lanes and missing matches under the same bounds as the
[adjacent model](suffix/adjacent.py). Rattle checks the array bounds
and the two prices returned by `packed`. The new negative checks
change the bit shift and weaken the minimum group start.

The optional [entry trace](suffix/lengths.py) needs GDB with Python
support. It checks the executable digest before reading register
arguments and layout offsets. For another build, inspect
`deflate::wide_plan::add_up` and confirm the ABI and table layout
before adapting the probe. The archived x86-64 build takes the
table pointer in RDX, the plain flag in R8B and starts the steps
at word 1319. Keep this untimed pass separate from the benchmarks.

Use the same serial controls and image sets as above.

```sh
uv run bench/stripes/suffix/ring.py
python3 bench/stripes/build.py --writes singlewrite
python3 bench/stripes/build.py --settle plain8
python3 bench/stripes/build.py --reuse ring256
python3 bench/stripes/build.py --reuse ring8 --check-proof
python3 bench/stripes/test_reuse.py
python3 bench/stripes/suffix/lengths.py --photos /path/to/kodak > .work/reuse-lengths.csv
inputs=(--photos /path/to/kodak --extra /path/to/medium --unseen /path/to/reserved-jpegs)
taskset -c 0-15 python3 bench/stripes/shortening_study.py --reuse "${inputs[@]}"
taskset -c 0-15 python3 bench/stripes/index_study.py --reuse "${inputs[@]}" > .work/reuse-sizes.csv
taskset -c 5 python3 bench/stripes/reach_study.py --reuse > .work/reuse-runs.csv
taskset -c 0-15 python3 bench/stripes/branch_study.py --reuse --photos /path/to/kodak > .work/reuse-profile.csv
for seed in 8400 8401 8402 8403 8410 8411; do
    taskset -c 0-15 python3 bench/stripes/measure_team.py --reuse --waits --rounds 24 \
        --seed "$seed" --photos /path/to/kodak --output ".work/reuse-$seed.csv"
done
taskset -c 0-15 python3 bench/stripes/cost_study.py --reuse --rounds 8 \
    --photos /path/to/kodak > .work/reuse-hw.csv
taskset -c 0-15 python3 bench/stripes/cost_study.py --reuse --memory-ops --rounds 8 \
    --photos /path/to/kodak > .work/reuse-ops.csv
```

## Plain 8 on physical core pairs and SMT siblings

The [sibling study](../results/siblings.md) runs the same Plain 8
executable in four placements. The Linux harness sets the child
tasks' affinity once at the first frame gate, before warmup.
It checks each task's mask after applying it. Nothing changes
the encoder's eight workers, row cuts or memory allocation.

The study assumes the Ryzen AI Max+ 395 numbering used here.
The harness checks the allowed CPUs, all 32 thread sibling lists
and the two L3 groups in sysfs. The two serial controls keep
CPUs 0–15. For every parallel placement, a worker receives a
contiguous set of either two or four physical cores, plus the
corresponding CPUs 16–31 when SMT siblings are eligible. The
four-core sets each have two workers. The two-core sets have
one each. The Linux scheduler selects the actual CPU in the set.

Use the same serial controls and Kodak images as above. The
confirmation sweeps change the starting CPU pair independently
of the order in which the builds run.

```sh
python3 bench/stripes/build.py --settle plain8
python3 bench/stripes/test_siblings.py
for seed in 8420 8421 8422 8430 8431 8432 8440 8441 8442 8443; do
    offset=0
    if (( seed >= 8440 )); then
        offset=$(( 2 * (seed - 8440) + 1 ))
    fi
    taskset -c 0-31 python3 bench/stripes/measure_team.py --siblings --waits \
        --sibling-offset "$offset" --seed "$seed" --rounds 24 \
        --photos /path/to/kodak --output ".work/siblings-$seed.csv"
done
python3 bench/stripes/team_report.py .work/siblings-84*.csv
python3 bench/stripes/cost_study.py --siblings --windows .work/siblings-84*.csv
```

## Taking over unstarted stripes

The [takeover experiment](../results/steal.md) keeps the eight
Plain 8 stripe boundaries, workspaces and history choices tied to
the image. Its [driver patch](lanes/steal.patch) changes who may
run an unstarted stripe. The caller gathers results in image order.

The last two digits of the mode select the original shift and
optional trace. Mode 2 collects in order, 102 allows a caller scan
and 202 lets all workers scan. Mode 302 makes the caller do all
work for differential tests. Adding 10 enables a separate trace
with the logical worker ID after each stripe's duration and lag.
Timing sweeps use the uninstrumented modes.

Use the same inputs and serial controls as above. The optional
`--check-proof` build flag runs the target mutation and inherited
negative checks. The standalone model checks the mutex protocol
under the assumptions described in the report.

```sh
python3 bench/stripes/build.py --settle plain8
python3 bench/stripes/build.py --steal
uv run bench/stripes/lanes/steal.py
python3 bench/stripes/test_steal.py
inputs=(--photos /path/to/kodak --extra /path/to/medium --unseen /path/to/reserved-jpegs)
taskset -c 0-15 python3 bench/stripes/index_study.py --steal "${inputs[@]}" > .work/steal-sizes.csv
taskset -c 0-15 python3 bench/stripes/shortening_study.py --steal "${inputs[@]}"
for seed in 8450 8460 8461 8451 8452 8462 8463 8453 8454 8464; do
    if (( seed < 8460 )); then
        cpus=0-15
        mode=--steal
    else
        cpus=0-31
        mode=--steal-smt
    fi
    taskset -c "$cpus" python3 bench/stripes/measure_team.py "$mode" --waits \
        --rounds 24 --seed "$seed" --photos /path/to/kodak --output ".work/steal-$seed.csv"
done
taskset -c 0-31 python3 bench/stripes/steal_study.py --photos /path/to/kodak > .work/steal-owners.csv
taskset -c 0-1 python3 bench/stripes/steal_study.py --limited --photos /path/to/kodak > .work/steal-limited.csv
```

## Splitting eight workers across sixteen stripes

The [stripe count study](../results/grain.md) compares Plain 8 and
Assist with two schedules from [one driver](lanes/grain.patch).
Mode 2 assigns fixed pairs. Mode 102 lets a worker take more than
one compatible job in the second half. Adding 10 records owners.
Mode 212 forces all second jobs onto workers 0 and 1 for tests.

Use the serial controls and CPU topology from the takeover experiment.
The size check covers all three corpora. The replay uses a fresh
16-stripe Plain 8 encode for each input. The owner trace runs separately
from the six timing sweeps.

```sh
python3 bench/stripes/build.py --settle plain8
python3 bench/stripes/build.py --steal
python3 bench/stripes/build.py --grain --check-target
uv run bench/stripes/lanes/grain.py
python3 bench/stripes/test_grain.py
inputs=(--photos /path/to/kodak --extra /path/to/medium --unseen /path/to/reserved-jpegs)
taskset -c 0-15 python3 bench/stripes/index_study.py --grain "${inputs[@]}" > .work/grain-sizes.csv
taskset -c 0-15 python3 bench/stripes/shortening_study.py --grain "${inputs[@]}"
for seed in 8470 8480 8481 8471 8472 8482; do
    if (( seed < 8480 )); then
        cpus=0-15
        mode=--grain
    else
        cpus=0-31
        mode=--grain-smt
    fi
    taskset -c "$cpus" python3 bench/stripes/measure_team.py "$mode" --waits \
        --rounds 24 --seed "$seed" --photos /path/to/kodak --output ".work/grain-$seed.csv"
done
taskset -c 0-31 python3 bench/stripes/grain_study.py --photos /path/to/kodak > .work/grain-owners.csv
```

## Batching zero runs in DEFLATE

The [zero-run study](../results/blank.md) keeps the eight-stripe
Assist schedule in mode 102. Blank tests for a run of 64 zero
words. Look samples a future word before retrying a failed probe.
Both builds use the same [SIMD update](layout/blank.patch).
Pass `--check-proof` to the build to include the negative probe
bound check and inherited mutations. The independent model checks
the guard and the predecessor indices, including wraparound.

The timing script generates eight RGBA frames and loads 24 Kodak
photos. It requires the Plain 8 reference, Rust png and the CPU
0–15 layout used in the takeover study. Run from the repository
root with Bash.

```sh
python3 bench/stripes/build.py --settle plain8
python3 bench/stripes/build.py --steal
python3 bench/stripes/build.py --blank
python3 bench/stripes/build.py --look
uv run bench/stripes/layout/blank.py
python3 bench/stripes/test_blank.py
inputs=(--photos /path/to/kodak --extra /path/to/medium --unseen /path/to/reserved-jpegs)
for mode in blank look; do
    taskset -c 0-15 python3 bench/stripes/index_study.py "--$mode" "${inputs[@]}" > ".work/$mode-sizes.csv"
    taskset -c 0-15 python3 bench/stripes/shortening_study.py "--$mode" "${inputs[@]}"
done
for seed in 8490 8491 8492 8493 8500 8501 8502 8503; do
    flags=()
    if (( seed >= 8500 )); then flags=(--look); fi
    taskset -c 0-15 python3 bench/stripes/blank_study.py "${flags[@]}" \
        --photos /path/to/kodak --rounds 24 --seed "$seed" > ".work/links-$seed.csv"
done
```
