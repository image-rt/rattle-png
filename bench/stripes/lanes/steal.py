# /// script
# dependencies = ["z3-solver==5.5.0.0"]
# ///
"""Model one stripe mutex and the order of probe and collection calls."""
from z3 import And, If, Ints, Or, Solver, sat, unsat


def check(label, bounds, bad, expected=unsat):
    solver = Solver()
    solver.add(*bounds)
    if solver.check() != sat:
        raise RuntimeError(("empty domain", label))
    solver.add(bad)
    status = solver.check()
    if status != expected:
        raise RuntimeError((label, status))
    print(label, status)


def walk():
    # Rattle checks the target expression and index bound. Check that
    # two different probe distances cannot target the same job.
    lane, a, b = Ints("lane a b")
    for n in range(2, 17):
        check(f"{n} workers", [0 <= lane, lane < n, 0 <= a, a < b, b < n],
              (lane+a) % n == (lane+b) % n)


def stripe(clear=False, stale=False):
    # The frame mutex serializes successful probes. Failed try_lock
    # calls do nothing. Each worker can visit this job at most once.
    # Insert one blocking collection anywhere in that order. The caller
    # can also have made an earlier probe, so allow up to 17 lock entries.
    n, probes, collect, turn = Ints("n probes collect turn")
    bounds = [1 <= n, n <= 16, 0 <= probes, probes <= n,
              0 <= collect, collect <= probes, turn >= (1 if stale else 0)]
    # -1 stands for None. The first turn starts at zero.
    finished, result, executions = turn-1, -1, 0
    bad = []
    for i in range(17):
        active = i <= probes
        take = i == collect
        # Without the next dispatch barrier an old worker might enter
        # after collection and run the previous turn on the new pixels.
        generation = If(And(stale, i > collect), turn-1, turn)
        run = And(active, finished != generation)
        bad.append(And(run, result != -1))
        result = If(run, generation, result)
        executions = executions + If(run, 1, 0)
        bad.append(And(take, result != turn))
        finished = If(And(clear, take), -1, If(run, generation, finished))
        result = If(take, -1, result)
    bad.extend([executions != 1, result != -1])
    if clear or stale:
        bounds.extend([n >= 2, probes < n, collect < probes])
    else:
        bad.append(finished != turn)
    label = "clear on take" if clear else "stale generation" if stale else "single publication"
    check(label, bounds, Or(*bad), sat if clear or stale else unsat)


if __name__ == "__main__":
    walk()
    stripe()
    stripe(clear=True)
    stripe(stale=True)
