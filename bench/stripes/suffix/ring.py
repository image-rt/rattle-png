# /// script
# dependencies = ["z3-solver==5.5.0.0"]
# ///
"""Check the two suffix lanes, last writer and length-zero sentinel."""
from z3 import BitVecs, If, Ints, LShR, Or, Solver, ULE, ULT, sat, unsat

from adjacent import HIGH, candidate, check_bounds, least


def verify(name, assumptions, bad, expected=unsat):
    solver = Solver()
    solver.add(*assumptions)
    if solver.check() != sat:
        raise RuntimeError(("empty domain", name))
    solver.add(bad)
    result = solver.check()
    if result != expected:
        raise RuntimeError((name, result, solver.model() if result == sat else None))
    print(name, result)


def last_writer(width):
    # Processing descends from PART-1 to j. Writer k publishes the pair
    # (price[k], price[k+1]) at k+1. If the intended writer is beyond
    # the part, neither lane may have changed since zero initialization.
    j, length, k = Ints("j length k")
    target = j + length
    writer = target - 1
    valid = [0 <= j, j < 4096, 3 <= length, length <= min(width, 255)]
    done = [j < k, k < 4096]
    same = (k+1) % width == target % width
    verify(f"ring{width} writer", valid, Or(writer <= j, (writer+1) % width != target % width))
    verify(f"ring{width} overwritten", [*valid, *done, k < writer], same)
    verify(f"ring{width} stale padding", [*valid, *done, writer >= 4096], same)
    verify(f"ring{width} shifted write", [*valid, *done, k == writer], k % width != target % width, sat)
    if width == 8:
        verify("ring8 overlong lookup", [0 <= j, *done, length == 10, k < writer], same, sat)


def lanes():
    a, b, step, delta = BitVecs("a b step delta", 64)
    pair = LShR(a, 32) + (LShR(b, 32) << 32)
    shorter = delta + (pair << 32)
    full = pair & HIGH
    value = step + If(shorter < full, shorter, full)
    verify("packed candidate", [], value != candidate(step, delta, a, b))
    verify("swapped prices", [], value != candidate(step, delta, b, a), sat)


def miss():
    # A missing step reads an unrelated slot. Bound its two lanes by
    # the literal-only path. Allow the reference to read raw words.
    step, literal, a, b, pair = BitVecs("step literal a b pair", 64)
    never = 1 << 60
    bound = (4096 * 3328) << 32
    domain = [ULE(never, step), ULT(step, 1 << 61), step & 255 == 0,
              ULE(literal, bound+1), ULT(a, 1 << 61), ULT(b, 1 << 61),
              ULE(pair << 32, bound), ULE(pair & HIGH, bound)]
    original = candidate(step, never, a, b)
    cached = candidate(step, never, pair << 32, pair)
    verify("miss takes literal", domain,
           Or(least(original, literal) != literal, least(cached, literal) != literal))


if __name__ == "__main__":
    check_bounds()
    for size in (8, 256):
        last_writer(size)
    lanes()
    miss()
