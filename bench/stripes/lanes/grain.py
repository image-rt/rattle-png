# /// script
# dependencies = ["z3-solver==5.5.0.0"]
# ///
"""Check coverage and one publication per second-wave stripe under a barrier."""
from z3 import And, Bool, If, Int, Or, Solver, sat, unsat


def verify(name, domain, failure, expected=unsat):
    solver = Solver()
    solver.add(*domain)
    if solver.check() != sat:
        raise RuntimeError(("empty domain", name))
    solver.add(failure)
    result = solver.check()
    if result != expected:
        raise RuntimeError((name, result))
    print(name, result)


def walk(n, stride=2):
    lane, job = Int("lane"), Int("job")
    # The formula used by the driver subtracts n at most once.
    targets = []
    for step in range(n//2):
        at = lane + stride*step
        targets.append(If(at < n, n+at, at))
    compatible = [0 <= lane, lane < n, n <= job, job < 2*n, job % 2 == lane % 2]
    missing = And(*(target != job for target in targets))
    verify(f"{n} workers, stride {stride}", compatible, missing, unsat if stride == 2 else sat)


def publication(n, early=False):
    # Analyze one second job. The lock's first successful claimant
    # owns the empty slot until publication. Other probes either find
    # the lock busy or observe the occupied slot. A locked job counts
    # as claimed at acquisition. Probes for other jobs need no ordering.
    domain = []
    publish = 0
    occupied = False
    take = Int("take")
    for i in range(n//2):
        # Removing a result before the barrier admits a later claimant.
        occupied = If(take == i, False, occupied)
        busy = Bool(f"busy{i}")
        # A failed compare-exchange requires some other holder. During
        # this wave only probes of this same job can hold its mutex.
        domain.append(Or(~busy, occupied))
        claim = And(~busy, ~occupied)
        publish = publish + If(claim, 1, 0)
        occupied = Or(occupied, claim)
    domain.append(And(1 <= take, take < n//2) if early else take == n//2)
    verify(f"{n} workers, early collection {early}", domain,
           Or(publish != 1, ~occupied), sat if early else unsat)


if __name__ == "__main__":
    for workers in (2, 4, 6, 8):
        walk(workers)
        publication(workers)
    walk(8, stride=1)
    publication(8, early=True)
