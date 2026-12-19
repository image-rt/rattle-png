# Parallel encoding of one PNG

This experiment splits **one image** into horizontal stripes. Each call
starts and joins its own Rattle threads. The normal library and CLI use the
verified 16-lane Paeth encoder on one thread. The separate driver here is
for trusted RGB8 and RGBA8 fixtures, fixed Paeth, compression level 6 and
1–16 requested threads. It caps the thread count at the number of rows.
Passing 0 enables automatic worker selection. The [adaptive study](../photo/ADAPTIVE.md)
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
