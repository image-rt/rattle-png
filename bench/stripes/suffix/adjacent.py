# /// script
# dependencies = ["z3-solver==5.5.0.0"]
# ///
"""Model two adjacent fused-table updates with 64-bit Rattle arithmetic."""
from z3 import BitVecVal, BitVecs, If, LShR, Or, SolverFor, ULE, ULT, sat, unsat

HIGH = 0xffff_ffff_0000_0000
LOW = 0xffff_ffff


def least(a, b):
    return If(ULT(a, b), a, b)


def candidate(step, adjustment, shorter, full):
    # Only this comparison is signed. The shortening delta can be negative.
    less = adjustment + (shorter & HIGH)
    all_cost = full & HIGH
    return step + If(less < all_cost, less, all_cost)


def check_bounds():
    # Upper bounds in units of 1/256 bit. Even the distance class with
    # 13 extra bits is at most 3328 + 13*256. Invalid lengths use NEVER.
    tag_unit = 1 << 32
    never = 1 << 60
    price_limit = 3328 + 13*256
    distance, price, shorter, full = BitVecs("distance price shorter full", 64)
    length, back, previous = BitVecs("length back previous", 64)
    solver = SolverFor("QF_BV")
    solver.add(ULE(distance, price_limit), ULE(price, price_limit))
    # Allow the high LONG bit in the low word, and an arbitrary
    # distance in its upper 16 bits.
    solver.add(ULE(back, 65535), ULE(length, 255))
    # A relaxed bound for a settled suffix, padding, or a raw step.
    solver.add(ULT(shorter, 1 << 61), ULT(full, 1 << 61))
    solver.add(Or(ULE(previous, price_limit), previous == never // tag_unit))
    # At length 3 the previous length entry is NEVER with tag zero.
    solver.add((length == 3) == (previous == never // tag_unit))
    length_word = price * tag_unit + length
    old_word = previous * tag_unit + If(previous == never // tag_unit, BitVecVal(0, 64), length-1)
    match = (distance * tag_unit + (back << 16)) + length_word
    normal = candidate(match, old_word - length_word, shorter, full)
    # Indices 0, 1, 2 use the same unpriced length with a zero
    # low byte. SHORTER[0] remains at its initial NEVER value.
    missing = distance * tag_unit + (back << 16) + never
    invalid = candidate(missing, never, shorter, full)

    for name, raw, word, constraint in (
        ("ordinary candidate bound", match, normal, ULE(3, length)),
        ("missing candidate bound", missing, invalid, ULE(length, 2)),
    ):
        solver.push()
        solver.add(constraint)
        if solver.check() != sat:
            raise RuntimeError(("empty candidate domain", name))
        solver.add(Or(ULE(1 << 61, raw), ULE(1 << 63, word),
                      raw & 255 == 1, raw & 255 == 2))
        result = solver.check()
        if result != unsat:
            raise RuntimeError((name, result, solver.model() if result == sat else None))
        print(name, result)
        solver.pop()

    # Inductive price bound for the running suffix. There are at most
    # 4096 ordinary positions and a literal is always an alternative.
    used, cost, literal, alternative = BitVecs("used cost literal alternative", 64)
    solver = SolverFor("QF_BV")
    solver.add(ULT(used, 4096), ULE(cost, used * 3328), ULE(literal, 3328))
    winner = least(alternative, (cost + literal) * tag_unit + 1)
    solver.add(Or(ULT((used+1)*3328, LShR(winner, 32)), ULE(1 << 61, winner)))
    result = solver.check()
    if result != unsat:
        raise RuntimeError(("suffix bound", result))
    print("suffix bound", result)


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
    # itself needs no bound on the right match or incoming price.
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
    check_bounds()
    check()
