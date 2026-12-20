# /// script
# dependencies = ["z3-solver==5.5.0.0"]
# ///
"""Check the zero-run guard and the two vectors against sequential link updates."""
from z3 import And, BitVec, Extract, Or, Solver, sat, unsat


def verify(name, domain, mismatch, expected=unsat):
    check = Solver()
    check.add(domain)
    if check.check() != sat:
        raise RuntimeError("empty domain")
    check.add(mismatch)
    result = check.check()
    if result != expected:
        raise RuntimeError((name, result))
    print(name, result)


def guard(last=63):
    # Overlapping little-endian loads, including every possible trailing byte.
    data = BitVec("bytes", 71*8)

    def word(i):
        return Extract(i*8+63, i*8, data)

    probes = [*range(0, 64, 8), last]
    verify(f"last probe at {last}", And(*(word(i) == 0 for i in probes)),
           Or(*(word(i) != 0 for i in range(64))), unsat if last == 63 else sat)


def links(second=31, restore=True):
    # All 64 words hash to zero for every prefix length and table size.
    at, old = BitVec("at", 16), BitVec("old", 16)
    head = old
    scalar = []
    for i in range(64):
        scalar.append(head)
        head = at + i
    batch = [at + base + i for base in (-1, second) for i in range(32)]
    if restore:
        batch[0] = old
    mismatch = [x != y for x, y in zip(batch, scalar, strict=True)]
    verify(f"second offset {second}, restore {restore}", True, Or(head != at+63, *mismatch),
           unsat if second == 31 and restore else sat)


if __name__ == "__main__":
    guard()
    links()
    guard(last=62)
    links(second=32)
    links(restore=False)
