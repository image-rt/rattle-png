# /// script
# dependencies = ["z3-solver==5.5.0.0"]
# ///
"""Check the packed two-position recurrence independently of the Rattle build."""
from z3 import If, Ints, SolverFor, sat, unsat

WORD = 1 << 64
TAG = 1 << 32


def price(word):
    return word - word % TAG


def add(a, b):
    return (a + b) % WORD


def least(a, b):
    return If(a < b, a, b)


def check():
    # Match costs already include their suffixes. Both are independent
    # of the two positions being solved. The high word is the price and
    # the low word is the first token's tag, also used to break ties.
    ma, mb, first, last, rest = Ints("ma mb first last rest")
    solver = SolverFor("QF_LIA")
    # Leave room for the sum of up to three words. Permit arbitrary match
    # tags, including ties. Literal prices carry the tag 1.
    for word in (ma, mb, first, last, rest):
        solver.add(word >= 0, word < 1 << 62)
    solver.add(price(rest) == rest, first % TAG == 1, last % TAG == 1)

    # The later position is identical in both algorithms. Compare the
    # entire earlier word, including the choice of token.
    high = least(mb, add(rest, last))
    ordered = least(ma, add(price(high), first))
    local = least(ma, add(price(mb), first))
    literals = add(rest, add(price(last), first))
    expanded = least(local, literals)

    for name, candidate, expected in (
        ("expanded minimum", expanded, unsat),
        ("mutation retaining the second literal tag", least(local, add(rest, add(last, first))), sat),
        ("mutation retaining the second match tag", least(least(ma, add(mb, first)), literals), sat),
    ):
        solver.push()
        solver.add(ordered != candidate)
        result = solver.check()
        if result != expected:
            raise RuntimeError((name, result, solver.model() if result == sat else None))
        print(name, result)
        solver.pop()


if __name__ == "__main__":
    check()
