"""Measure a sequence of in-memory calls to one Linux driver process."""
import os
from pathlib import Path
import select
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run


def read_image(proc, size):
    deadline = time.monotonic() + 60
    data = bytearray()
    while len(data) < size:
        wait = deadline - time.monotonic()
        if wait <= 0 or not select.select([proc.stdout], [], [], wait)[0]:
            raise TimeoutError(proc.args)
        part = os.read(proc.stdout.fileno(), size - len(data))
        if not part:
            raise RuntimeError(("truncated PNG", proc.args))
        data.extend(part)
    return bytes(data)


def cpu_snapshot(pid):
    """Read scheduled runtime and run queue delay in ns in a single read per task."""
    root = Path(f"/proc/{pid}/task")
    runtime, delay = {}, {}
    for task in root.iterdir():
        fields = (task / "schedstat").read_text().split()
        runtime[task.name], delay[task.name] = map(int, fields[:2])
    return runtime, delay


def max_wait(before, after):
    if before.keys() != after.keys() or not before or any(after[t] < v for t, v in before.items()):
        raise ValueError("worker set or wait counters changed unexpectedly")
    return max(after[t] - v for t, v in before.items())


def cpu_delta(before, after):
    if before.keys() != after.keys() or any(after[t] < value for t, value in before.items()):
        raise ValueError("worker set or CPU counters changed unexpectedly")
    elapsed = sum(after.values()) - sum(before.values())
    if elapsed <= 0:
        raise ValueError("missing CPU accounting")
    return elapsed


def pin_workers(pid, cores, workers):
    """Bind this child only, once all tasks have reached the first frame gate."""
    tids = sorted(int(t.name) for t in Path(f"/proc/{pid}/task").iterdir())
    if len(tids) != workers or pid not in tids or len(cores) != workers:
        raise ValueError("expected one assignment per worker")
    if all(isinstance(c, frozenset) for c in cores):
        masks = cores
    else:
        if len(set(cores)) != workers:
            raise ValueError("expected one distinct core per worker")
        masks = [{c} for c in cores]
    inherited = os.sched_getaffinity(pid)
    if any(not mask or not mask <= inherited for mask in masks):
        raise ValueError("CPU assignment exceeds inherited affinity")
    # Place the caller first even if Linux has recycled a lower thread ID.
    tids.remove(pid)
    for tid, mask in zip([pid, *tids], masks, strict=True):
        os.sched_setaffinity(tid, mask)
        if os.sched_getaffinity(tid) != mask:
            raise ValueError("could not bind worker")


def invoke(driver, dims, arg, source, count, *extra, recycle=False, inplace=False,
           cpu=False, cores=None, ranked=False, waits=False):
    """Return PNG, latency and process RSS. CPU runs append an unscored trailer frame.

    The caller appends a copy of the priming image. Workers can exit as
    soon as they finish the last frame, losing their /proc counters.
    """
    w, h, c = dims
    size = w * h * c
    if count < 1 or source.stat().st_size != count * size:
        raise ValueError("expected complete frames of one shape")
    if recycle and inplace:
        raise ValueError("choose one buffer policy")
    if waits and not cpu:
        raise ValueError("wait timing needs CPU measurements")
    if ranked and not cpu:
        raise ValueError("ranked timing needs CPU measurements")
    if cpu and count < 2:
        raise ValueError("CPU measurements need a trailing frame")
    op = "inplace" if inplace else "recycle" if recycle else "team"
    workers = min(arg, h) if driver.startswith("stripes-") else 1
    diagnostics = {"stripes-lanes": 1 + workers, "stripes-handoff": 2 + 2 * workers}
    if driver in ("stripes-stable", "stripes-narrow", "stripes-shift",
                  "stripes-whole", "stripes-whole4", "stripes-smooth", "stripes-shift4", "stripes-rebate",
                  "stripes-lead-fast", "stripes-lead-tail", "stripes-lead-both",
                  "stripes-ring256", "stripes-ring8",
                  "stripes-staged", "stripes-expanded",
                  "stripes-roll8", "stripes-plain4", "stripes-plain8",
                  "stripes-flags16", "stripes-reach4", "stripes-flags16-reach4",
                  "stripes-delay", "stripes-group", "stripes-groupcache", "stripes-singlewrite",
                  "stripes-late", "stripes-late-limit", "stripes-late-early", "stripes-late-both",
                  "stripes-splitmin", "stripes-splitcmp", "stripes-carry32",
                  "stripes-lead-shift4", "stripes-min4", "stripes-lead-min4"):
        diagnostics[driver] = 2 + 2 * workers
    mode = extra[0] if extra else 0
    if driver == "stripes-grain":
        mode %= 100
        doubled = workers <= 8 and workers % 2 == 0 and h >= 2*workers
        diagnostics[driver] = 2 + (6 if doubled else 3) * workers
    if driver in ("stripes-steal", "stripes-blank", "stripes-look"):
        mode %= 100
        diagnostics[driver] = 2 + 3 * workers
    if driver == "stripes-dispatch":
        mode %= 100
        diagnostics[driver] = 2 + 2 * workers
    fields = diagnostics.get(driver, 0) if mode >= 10 else 0
    cmd = [run.BUILD / driver, op, *map(str, dims), str(arg), str(size), source, *map(str, extra), str(count)]
    results = []
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, bufsize=0 if fields else -1) as proc:
        try:
            for i in range(count):
                sample = cpu and i < count - 1
                ready = run.marker(proc)
                if ready != b"ready\n":
                    raise RuntimeError((cmd, ready))
                if i == 0 and cores is not None:
                    pin_workers(proc.pid, cores, workers)
                base = run.rss(proc.pid, "VmRSS")
                if sample:
                    before, queued = cpu_snapshot(proc.pid)
                    if len(before) != workers:
                        raise ValueError("expected all workers at dispatch")
                proc.stdin.write(b"1")
                proc.stdin.flush()
                ns, length = map(int, run.marker(proc).split())
                # Keep diagnostic timing separate from the regular protocol.
                # Unbuffered lines avoid hiding markers from select().
                detail = tuple(int(run.marker(proc)) for _ in range(fields))
                if sample:
                    after, finished = cpu_snapshot(proc.pid)
                    detail += (cpu_delta(before, after),)
                    if waits:
                        detail += (max_wait(queued, finished),)
                    if ranked:
                        # Thread creation order does not identify stripe order.
                        detail += tuple(sorted(after[t] - before[t] for t in before))
                peak = run.rss(proc.pid, "VmHWM")
                if ns <= 0 or length <= 0:
                    raise ValueError((cmd, ns, length))
                proc.stdin.write(b"2")
                proc.stdin.flush()
                results.append((read_image(proc, length), ns, base, peak, *detail))
            if cpu and results.pop()[0] != results[0][0]:
                raise ValueError("trailing frame changed output")
            extra, err = proc.communicate(timeout=60)
            if proc.returncode or extra or err:
                raise RuntimeError((cmd, len(extra), err))
        finally:
            if proc.poll() is None:
                proc.kill()
    return results
