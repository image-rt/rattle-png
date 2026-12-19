# Single-threaded DEFLATE experiments

[Measurements and raw samples](../results/deflate.md) compare four existing
Rattle levels and ten experimental search policies. These experiments keep
the input pixels and Paeth bytes fixed. They use the same Huffman writer,
zlib checksums and PNG framing as the normal library. There is no worker
pool and no change to the public compression levels.

The [adaptive follow-up](ADAPTIVE.md) adds an eleventh policy. It combines
sparse probing and long-match recovery in one pass. Its benchmarks cover
both serial and parallel encoding.

## How search works

The [Rattle implementation](src/lib.rt) uses a 16,384-entry table holding
a fingerprint combined with the last input position. Subtraction gives a
candidate distance. Collisions and wrapped positions are fine because
the encoder checks that the candidate is inside the 32 KiB window and
compares the actual input bytes before issuing any copy. A copy can cover
at most 258 bytes.

| Policy | Search on misses | Block boundaries |
|---|---|---|
| `literals` | No matches | Adaptive |
| `plain` | No matches | Capacity |
| `sampled` | Five-byte key every two bytes | Adaptive |
| `dense` | Same as sampled | Capacity |
| `sparse` | Six-byte key every eight bytes | Adaptive |
| `quick` | Same as sparse | Capacity |
| `stride` | Same as quick, also indexes the last matched byte | Capacity |
| `phased` | Two adjacent six-byte keys every eight bytes, every two bytes for 12 misses after a hit | Capacity |
| `seeded` | Same as phased with 40 misses and indexing of the last matched byte | Capacity |
| `carry` | Same as seeded, retry the last distance once after a 258-byte match unless the table suggests distance 1 | Capacity |

Adaptive policies allow intermediate cuts about every 1,024 tokens. Capacity
policies wait until the next reservation cannot fit or the input ends.
Both use a 32,768-token buffer. All policies can fall back to stored blocks.
The two literal controls show the cost of omitting match search. They can
produce very large files on smooth images.

After copying a long run of zeroes, the table may point to the beginning
of the previous copy. Indexing its last byte gives the next match a chance
to use distance 1. DEFLATE can represent that distance without extra bits.
Compare `quick` with `stride` to isolate this change. The comparison of
`phased` and `seeded` also changes the search duration.

## Verification

AnTT checks the same upstream `Deflated` contract for every policy.
Given the required output space, inflation yields the original bytes,
preserves any suffix and the result fits the stored-block bound. The
[loop invariants](proofs/Invariants.antt) connect input position, pending
tokens and available space. The build checks the existing zlib wrapper
proof against each replacement. No upstream checkout is changed.

[Proof regressions](check_proofs.py) deliberately compare a candidate to
itself in each search loop and separately replace the stored-block limit
with the caller's buffer length. The good build must succeed first and
each mutation must be rejected at the affected function. Size savings,
speed, and the complete PNG round trip remain empirical.

## Reproduce

Use the [benchmark prerequisites](../README.md). The build extracts the
zlib wrapper and codec adapter from the pinned Rattle checkout at
`3237c1496bb7566637d2bacf51c67d8c984d4e56` into a temporary directory.
Each custom driver replaces the search regardless of the level argument.
The harness uses 6 to select the zlib header for all custom drivers.
The four controls pass their respective level to the normal codec.

```sh
./bench/build.sh
python3 bench/photo/build.py
python3 bench/photo/check_proofs.py
python3 bench/photo/test_photo.py -v
python3 bench/photo/test_report.py -v
python3 bench/photo/measure.py --smoke --rounds 2 --output .work/photo-smoke.csv
python3 bench/photo/report.py .work/photo-smoke.csv
```

For the full comparison, choose an allowed CPU and a fresh output filename.
Omit `--photos` for the generated inputs only.

```sh
TMPDIR=/dev/shm python3 bench/photo/measure.py --cpu 12 \
    --photos /path/to/kodak --output .work/deflate.csv
python3 bench/photo/report.py .work/deflate.csv
```

Use `--stress` in place of `--photos /path/to/kodak` for generated bands,
tiles and repeated rows. Add `--carry` to either command to repeat with
levels 1 and 6, stride, seeded and carry. Use a unique output path for
each run. The original sweep uses 13 rounds and the follow-up uses 10.
