"""Compare Rattle builds, with optional AVX-512 and batch experiments."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import os
from pathlib import Path
import subprocess
import tempfile
import time
import zlib

import run


def order(items, i):
    at = i % len(items)
    rotated = items[at:] + items[:at]
    return rotated[::-1] if (i // len(items)) % 2 else rotated


def prepare(folder, group, name, dims, pixels):
    raw = folder / f"{group}-{name}.raw"
    png = raw.with_suffix(".png")
    raw.write_bytes(pixels)
    reference, *_ = run.invoke("original", "encode", dims, 6, raw)
    rows = run.residuals(reference, dims)
    png.write_bytes(run.png_header(dims) + run.chunk(b"IDAT", zlib.compress(rows, 6))
                    + run.chunk(b"IEND"))
    return raw, png, rows, reference


def singles(writer, args, folder, jobs):
    variants = ["original", "sliced", "paeth"]
    if args.avx512:
        variants.append("avx512")
    for group, name, dims, pixels in run.cases(args.smoke, args.photos):
        print(group, name, flush=True)
        raw, png, rows, reference = prepare(folder, group, name, dims, pixels)
        for op, path in [("encode", raw), ("decode", png), ("crc32", raw)]:
            if op == "crc32" and group not in ("noise", "small"):
                continue
            drivers = variants
            if op == "crc32":
                drivers = ["original", *args.intermediate, "sliced"]
                expected = zlib.crc32(pixels).to_bytes(4, "big")
            else:
                expected = reference if op == "encode" else pixels
            for driver in drivers:
                data, *_ = run.invoke(driver, op, dims, 6, path)
                if driver == "avx512" and op == "encode":
                    if run.residuals(data, dims) != rows:
                        raise ValueError("different Paeth residuals")
                elif data != expected:
                    raise ValueError((driver, name, op))
                jobs[driver, op, path] = (dims, run.digest(data))
            for i in range(args.rounds):
                for driver in order(drivers, i):
                    data, ns, base, peak = run.invoke(driver, op, dims, 6, path)
                    if run.digest(data) != jobs[driver, op, path][1]:
                        raise ValueError((driver, name, op, i))
                    writer.writerow([group, name, op, driver, 1, i + 1, ns, base, peak, len(data)])


def timed_batch(pool, items):
    def call(job):
        cmd, destination, _ = job
        with destination.open("wb") as output:
            subprocess.run(cmd, input=b"12", stdout=output, stderr=subprocess.PIPE,
                           timeout=60, check=True)

    start = time.monotonic_ns()
    list(pool.map(call, items))
    elapsed = time.monotonic_ns() - start
    for cmd, path, expected in items:
        if run.digest(path.read_bytes()) != expected:
            raise ValueError(cmd)
    return elapsed


def batches(writer, args, folder, jobs):
    # Measure the wall time of the same jobs, including process startup and file I/O.
    configs = [(driver, n) for driver in ("original", "paeth") for n in (1, args.workers)]
    for op in ("encode", "decode"):
        work = {}
        for driver in ("original", "paeth"):
            items = []
            for (v, task, src), (dims, digest) in jobs.items():
                if driver != v or task != op or not src.name.startswith("photos-"):
                    continue
                cmd = [run.BUILD / driver, op, *map(str, dims), "6", str(src.stat().st_size), src]
                for _ in range(args.copies):
                    items.append((cmd, folder / f"out-{len(items)}", digest))
            work[driver] = items
        total = len(work["original"])
        print(op, total, "batch jobs", flush=True)
        for i in range(args.rounds):
            for driver, count in order(configs, i):
                with ThreadPoolExecutor(max_workers=count) as pool:
                    ns = timed_batch(pool, work[driver])
                writer.writerow(["batch", len(work[driver]), op, driver, count, i + 1, ns, "", "", ""])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    parser.add_argument("--rounds", type=int, default=8)
    parser.add_argument("--avx512", action="store_true")
    parser.add_argument("--intermediate", nargs="*", choices=("byte", "four"), default=[])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--copies", type=int, default=4)
    corpus = parser.add_mutually_exclusive_group()
    corpus.add_argument("--smoke", action="store_true")
    corpus.add_argument("--photos", type=Path)
    args = parser.parse_args()
    allowed = os.sched_getaffinity(0)
    if args.output.exists():
        parser.error("use a new output file")
    if args.workers > 1 and not args.photos:
        parser.error("batch tests need --photos")
    if min(args.rounds, args.workers, args.copies) < 1 or args.cpu not in allowed:
        parser.error("use positive counts and an allowed CPU")
    jobs = {}
    with tempfile.TemporaryDirectory() as tmp, tempfile.NamedTemporaryFile(
        "w", dir=args.output.parent, newline=""
    ) as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["group", "image", "op", "driver", "workers", "round",
                         "ns", "base_kib", "peak_kib", "bytes"])
        os.sched_setaffinity(0, {args.cpu})
        singles(writer, args, Path(tmp), jobs)
        os.sched_setaffinity(0, allowed)
        if args.workers > 1:
            batches(writer, args, Path(tmp), jobs)
        f.flush()
        os.link(f.name, args.output)


if __name__ == "__main__":
    main()
