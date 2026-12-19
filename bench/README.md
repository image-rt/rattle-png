# PNG codec benchmarks

Compare a single in-memory encode or decode in rattle-png, Rust
[image-png](https://github.com/image-rs/image-png) (crate `png`),
libpng and libspng. The benchmark lives outside the library build.
[Original v0.1.0 results and raw samples](results/README.md) cover two compression
levels and four workloads.
[Runtime experiments](results/runtime.md) compare the original and
optimized Rattle builds and include the parallel throughput measurements.
The [single-image experiment](stripes/README.md) measures SIMD Paeth and
parallel DEFLATE with [latency, peak RSS and size results](results/stripes.md).

The [DEFLATE experiments](photo/README.md) compare ten single-threaded
search policies with four existing compression levels. The [results](results/deflate.md)
include full PNG timings and stress tests for missed matches.

[Adaptive encoding](photo/ADAPTIVE.md) combines match search with automatic
worker selection. [Results and raw samples](results/adaptive.md) compare the
original codec, current levels 1 and 6, and parallel encoders at equal
worker counts.

The [worker reuse experiment](stripes/README.md#reusing-workers) measures
level 6 with AVX-512 and [reports fresh and warm calls](results/team.md)
against matching serial controls. The [memory study](results/memory.md)
compares smaller DEFLATE tables and input reuse, including the maximum
observed process peak across each sweep.

## Run from the repository root

Follow the [Rattle build instructions](../README.md#build-and-test) first.
The benchmark also uses stable Rust and Cargo, a C11 compiler, pkg-config,
libpng and zlib development files, curl, tar and GNU coreutils. The build
checks the SHA-256 of the libspng 0.7.4 source archive and uses the committed
Cargo lockfile. Binaries and dependencies stay under `.work/bench` and the
usual compiler caches.

```sh
./bench/build.sh
python3 bench/test_bench.py -v
python3 bench/run.py --output .work/level6.csv
python3 bench/report.py .work/level6.csv
```

The default run uses eight rounds at level 6 on the first permitted logical
CPU. Choose a new output filename for each run. Use `--smoke --rounds 1`
for a quick RGB and RGBA check. The full synthetic corpus includes
1024×1024 RGB noise and two RGBA ramps at 1920×1080 and 3840×2160.

To add trusted RGB8 photographs, install ImageMagick 7 and pass a directory
of `.png` files. The runner extracts packed RGB using ImageMagick before
benchmarking. Original files and metadata stay outside the timed operations.
The suite works independently of any host application.

```sh
for level in 1 6; do
    python3 bench/run.py --photos /path/to/photos --cpu 12 --rounds 8 \
        --level "$level" --output ".work/photos-$level.csv"
    python3 bench/report.py ".work/photos-$level.csv"
done
```

Choose a CPU allowed on your machine. Use a multiple of eight rounds to
balance driver position and reverse the order in the second half.

## What the numbers mean

1. Each encoder receives identical pixels, fixed Paeth and the same numeric
   compression level. These levels select different algorithms and search
   budgets across libraries. Other strategy settings stay at library defaults.
   The comparison excludes adaptive filters, host conversion and metadata.
2. Before measurement, Python checks IHDR, chunk boundaries, CRCs, IEND,
   the zlib stream, row lengths and the filter byte on every row. All four
   encoders must produce identical decompressed residuals. Python recompresses
   those rows with zlib at the chosen level into a single IDAT. Every decoder
   must recover the original pixels from that same PNG. The independent
   small-image test also checks residuals against a signed Paeth calculation.
3. Each sample starts a fresh process and preloads the file. A monotonic clock
   surrounds one complete codec call including setup, allocation, filtering,
   compression or inflation, checksums and finalization. Input loading, process
   startup and output transfer are excluded. First-use costs inside the call
   remain. Every timed output is checked by SHA-256 against the validated
   reference after the timer stops.
4. The parent reads Linux `VmRSS` after input loading and `VmHWM` before
   the driver writes its result. Peak RSS includes resident code, libraries,
   input, output, allocator overhead and scratch space. Driver runtimes differ,
   especially on small images. The CSV includes both readings in KiB.
   Neither reading measures heap allocations in isolation.
5. The report takes the median time and peak RSS across rounds for each
   image, then the arithmetic mean across images. Throughput divides total
   raw MiB by summed median seconds. PNG/raw divides total encoded bytes
   including framing by total raw bytes. The CSV records encoded output size
   on encode rows and shared input size on decode rows.
