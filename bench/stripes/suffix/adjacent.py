# /// script
# dependencies = ["z3-solver==5.5.0.0"]
# ///
"""Model two adjacent fused-table updates with 64-bit Rattle arithmetic."""
from z3 import BitVecs, If, LShR, Or, SolverFor, ULE, ULT, sat, unsat

HIGH = 0xffff_ffff_0000_0000
LOW = 0xffff_ffff


def least(a, b):
    return If(ULT(a, b), a, b)


def candidate(step, adjustment, shorter, full):
    # Only this comparison is signed. The shortening delta can be negative.
    less = adjustment + (shorter & HIGH)
    all_cost = full & HIGH
    return step + If(less < all_cost, less, all_cost)


def check():
    step, delta, prev, full, stale = BitVecs("step delta prev full stale", 64)
    right, first, last, rest = BitVecs("right first last rest", 64)
    length = step & 255
    high = least(right, rest + last)

    # The write at j+1 can change the read at j+len or j+len-1.
    # Read the same other words in the two executions.
    def match_at_left(neighbor):
        return candidate(step, delta, If(length == 2, neighbor, prev),
                         If(length == 1, neighbor, full))

    early = match_at_left(stale)
    late = match_at_left(high)
    serial = least(late, (high & HIGH) + first)
    staged = least(early, (high & HIGH) + first)
    local = least(early, (right & HIGH) + first)
    both = (last & HIGH) + first
    expanded = least(local, rest + both)

    # The right winner is identical by construction. Check the entire
    # left winner, including the low tag at equal price.
    solver = SolverFor("QF_BV")
    solver.add(first & LOW == 1, last & LOW == 1, rest & LOW == 0)
    solver.add(ULE(LShR(first, 32), 3328), ULE(LShR(last, 32), 3328))
    valid = Or(length == 0, ULE(3, length))
    # Sufficient headroom for either prefixed candidate. Staging
    # itself needs no price bound.
    space = (ULT(right, 1 << 63), ULT(rest, 1 << 63))

    def compare(name, result, expected, *conditions):
        solver.push()
        solver.add(serial != result, *conditions)
        verdict = solver.check()
        if verdict != expected:
            raise RuntimeError((name, verdict, solver.model() if verdict == sat else None))
        print(name, verdict)
        solver.pop()

    compare("staged", staged, unsat, valid)
    compare("expanded", expanded, unsat, valid, *space)
    compare("full alias", staged, sat, length == 1)
    compare("shortened alias", staged, sat, length == 2)
    compare("unbounded expansion", expanded, sat, valid)
    compare("retained literal tag", least(local, rest + last + first), sat, valid, *space)
    compare("retained match tag", least(early, least(right + first, rest + both)), sat, valid, *space)


if __name__ == "__main__":
    check()
