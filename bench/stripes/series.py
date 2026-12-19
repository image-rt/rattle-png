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


def invoke(driver, dims, arg, source, count, *extra, recycle=False, inplace=False):
    """Return each PNG, its latency and the process RSS before and through that call."""
    w, h, c = dims
    size = w * h * c
    if count < 1 or source.stat().st_size != count * size:
        raise ValueError("expected complete frames of one shape")
    if recycle and inplace:
        raise ValueError("choose one buffer policy")
    op = "inplace" if inplace else "recycle" if recycle else "team"
    traced = driver == "stripes-lanes" and extra and extra[0] >= 10
    cmd = [run.BUILD / driver, op, *map(str, dims), str(arg), str(size), source, *map(str, extra), str(count)]
    results = []
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, bufsize=0 if traced else -1) as proc:
        try:
            for _ in range(count):
                ready = run.marker(proc)
                if ready != b"ready\n":
                    raise RuntimeError((cmd, ready))
                base = run.rss(proc.pid, "VmRSS")
                proc.stdin.write(b"1")
                proc.stdin.flush()
                ns, length = map(int, run.marker(proc).split())
                # Keep diagnostic timing separate from the regular protocol.
                # Unbuffered lines avoid hiding markers from select().
                detail = tuple(int(run.marker(proc)) for _ in range(1 + min(arg, h))) if traced else ()
                peak = run.rss(proc.pid, "VmHWM")
                if ns <= 0 or length <= 0:
                    raise ValueError((cmd, ns, length))
                proc.stdin.write(b"2")
                proc.stdin.flush()
                results.append((read_image(proc, length), ns, base, peak, *detail))
            extra, err = proc.communicate(timeout=60)
            if proc.returncode or extra or err:
                raise RuntimeError((cmd, len(extra), err))
        finally:
            if proc.poll() is None:
                proc.kill()
    return results
