# Adaptive PNG encoding experiment

The [measurements](../results/adaptive.md) cover one in-memory RGB8 or
RGBA8 encode at a time. This is a benchmark for trusted inputs, using
fixed Paeth and the ordinary AVX2 build. The public library and CLI keep
their existing compression levels and single-threaded interface.

## Match search

The [adaptive search](src/lib.rt) makes its decisions while producing
DEFLATE tokens. There is no preliminary compression pass.

- On literal-heavy input, probe one six-byte key and step by eight bytes
  on a miss. At the start of a new search range (up to 1,024 input
  positions), spend four steps probing adjacent keys if sparse mode was
  active. Four consecutive two-byte misses sample every byte alignment.
- After copying at least 16 bytes, probe adjacent keys until 40 misses
  have been consumed. Another long copy resets that budget. Short matches
  still produce tokens but cannot keep the search dense indefinitely.
- Seed the table with the last matched byte. After a full 258-byte copy,
  retry its distance once unless the table suggests distance one. Always
  compare bytes and check the window before emitting a copy.

The table, token buffer and hash functions are shared with the
[fixed policies](README.md). The comparison with `stride` and `carry`
measures the net cost and benefit of switching density.

## Parallelism

The [stripe driver](../stripes/src/main.rt) accepts an explicit count
of 1–16 or **0 for automatic selection**. The following experimental
thresholds use packed pixel bytes, before adding row filter bytes.

| Pixel bytes | Requested workers |
|---|---:|
| Below 512 KiB | 1 |
| 512 KiB to below 1 MiB | 2 |
| 1 MiB to below 2 MiB | 3 |
| 2 MiB to below 16 MiB | 4 |
| 16 MiB and above | 8 |

Before splitting, the automatic path tests periods of 1–32 rows that
fit the 32 KiB DEFLATE window including filter bytes. It compares a
row-sized slice near the beginning, middle and end with another slice
at the same separation. A common match selects one worker to preserve
the dictionary. Counts are always capped at image height.

These are heuristics. Matching samples can miss differences elsewhere.
The driver does not measure current CPU pressure or cap the count at the
number of available cores. Explicit counts bypass the heuristic. Multiple
workers have independent match histories, read the preceding raw row for
Paeth and write [one zlib stream](../stripes/README.md).

## What is verified

The [loop proofs](proofs/Invariants.antt) track token capacity, progress
through the original input and the output buffer while the search adapts.
The final stream satisfies Rattle's ordinary DEFLATE and zlib contracts.
In the isolated stripe build the same token generator feeds a
[non-final fragment](../stripes/fragment.rt). Its proof covers continuation
of decoding when the bytes fit. The worker selector returns a count in
1–8. Compression quality and the best worker count have no formal guarantee.

Composition across threads, Adler-32 combination, PNG framing and the full
round trip are tested. The prototype still asserts that non-final fragments
fit their buffers. Resource exhaustion may abort it.

## Reproduce

Use the [benchmark prerequisites](../README.md) and full Git history.
Build the original codec, single-threaded policies and stripe controls.
The last two commands build in temporary packages. The Rattle checkout
stays unchanged.

```sh
./check.sh
./bench/build.sh
python3 bench/build_compare.py
python3 bench/photo/build.py
python3 bench/stripes/build.py --adaptive --check-proof
python3 bench/photo/check_proofs.py
python3 bench/photo/test_photo.py -v
python3 bench/stripes/test_adaptive.py -v
python3 bench/photo/test_adaptive_report.py -v
```

For a benchmark-only build, `bench/photo/build.py --adaptive` builds
the three search policies used here and the ordinary driver. The full
photo tests above need all policies.

Choose an allowed CPU set, adequate temporary storage and fresh output
paths. Each experiment checks the filtered rows, zlib and PNG integrity,
then compares decoded pixels using Rust png. For automatic mode it counts
IDATs and requires a forced run with that worker count to produce identical
bytes. Timed encodes must match the validated output hashes.

```sh
export TMPDIR=/dev/shm
photos=/path/to/kodak
for group in fixed auto; do
    opts=()
    if [ "$group" = auto ]; then opts+=(--auto); fi
    taskset -c 0-15 python3 bench/photo/adaptive.py "${opts[@]}" \
        --photos "$photos" --output ".work/$group-photos.csv"
    taskset -c 0-15 python3 bench/photo/adaptive.py "${opts[@]}" \
        --grid "$photos" --output ".work/$group-grid.csv"
    taskset -c 0-15 python3 bench/photo/adaptive.py "${opts[@]}" \
        --stress --output ".work/$group-stress.csv"
done
taskset -c 0-15 python3 bench/photo/adaptive.py --auto --rounds 16 \
    --photos "$photos" --output .work/repeat.csv
python3 bench/photo/adaptive_report.py .work/repeat.csv
```

Use Bash for the loop. For tiny generated inputs use `--smoke --rounds 2`
in place of the image source. The report also accepts the published gzip
archives directly. In automatic sweeps `threads` is the request (0 selects
the heuristic) and `workers` records the observed count.
