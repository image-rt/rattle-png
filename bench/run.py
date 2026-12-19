"""Interleaved, one-shot, in-memory PNG benchmarks on Linux."""
import argparse
import csv
import hashlib
import os
from pathlib import Path
import random
import select
import struct
import subprocess
import sys
import tempfile
import zlib

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / ".work/bench"
sys.path.insert(0, str(ROOT / "tests"))
from test_png import SIG, chunk, header

CODECS = ("rattle-png", "image-png", "libpng", "libspng")
FIELDS = ("group", "image", "width", "height", "channels", "level", "round",
          "operation", "codec", "ns", "base_kib", "peak_kib", "raw_bytes",
          "png_bytes", "input_sha256")


def rss(pid, field):
    for line in Path(f"/proc/{pid}/status").read_text().splitlines():
        if line.startswith(field + ":"):
            return int(line.split()[1])
    raise RuntimeError(f"missing {field}")


def marker(proc):
    if not select.select([proc.stderr], [], [], 60)[0]:
        raise TimeoutError(proc.args)
    line = proc.stderr.readline()
    if not line:
        raise RuntimeError(f"driver exited early {proc.args}")
    return line


def invoke(codec, op, dims, level, source, *extra):
    cmd = [BUILD / codec, op, *map(str, dims), str(level), str(source.stat().st_size), source, *map(str, extra)]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE) as proc:
        try:
            ready = marker(proc)
            if ready != b"ready\n":
                raise RuntimeError((codec, ready))
            base = rss(proc.pid, "VmRSS")
            proc.stdin.write(b"1")
            proc.stdin.flush()
            timing = marker(proc)
            peak = rss(proc.pid, "VmHWM")
            data, err = proc.communicate(b"2", timeout=60)
            if proc.returncode or err:
                raise RuntimeError((cmd, timing, err))
            ns, length = map(int, timing.split())
            if ns <= 0 or length != len(data):
                raise ValueError((cmd, timing, len(data)))
            return data, ns, base, peak
        finally:
            if proc.poll() is None:
                proc.kill()


def png_header(dims):
    w, h, c = dims
    return SIG + chunk(b"IHDR", header(w, h, 2 if c == 3 else 6))


def residuals(data, dims):
    """Check exact framing, all CRCs and actual row filters before timing."""
    start = png_header(dims)
    if not data.startswith(start):
        raise ValueError("wrong header")
    pos = len(start)
    compressed = bytearray()
    while data[pos + 4:pos + 8] == b"IDAT":
        size = struct.unpack_from(">I", data, pos)[0]
        payload = data[pos + 8:pos + 8 + size]
        if data[pos:pos + 12 + size] != chunk(b"IDAT", payload):
            raise ValueError("bad IDAT")
        compressed.extend(payload)
        pos += size + 12
    if data[pos:] != chunk(b"IEND"):
        raise ValueError("unexpected chunks or trailing bytes")
    stream = zlib.decompressobj()
    rows = stream.decompress(compressed)
    w, h, c = dims
    stride = w * c + 1
    if not stream.eof or stream.unused_data or len(rows) != h * stride:
        raise ValueError("bad stream")
    if rows[::stride] != b"\x04" * h:
        raise ValueError("expected fixed Paeth")
    return rows


def digest(data):
    return hashlib.sha256(data).hexdigest()


def preflight(dims, level, raw, png):
    expected = {}
    common = None
    for codec in CODECS:
        data, *_ = invoke(codec, "encode", dims, level, raw)
        rows = residuals(data, dims)
        if common is not None and common != rows:
            raise ValueError(f"{codec} Paeth residual mismatch")
        common = rows
        expected[codec] = digest(data)
    # Recompress once, so no decoder gets a private stream or chunk layout.
    png.write_bytes(png_header(dims) + chunk(b"IDAT", zlib.compress(common, level)) + chunk(b"IEND"))
    pixels = raw.read_bytes()
    for codec in CODECS:
        data, *_ = invoke(codec, "decode", dims, level, png)
        if data != pixels:
            raise ValueError(f"{codec} pixel mismatch")
    return expected, digest(pixels), digest(png.read_bytes())


def order(index):
    shift = index % len(CODECS)
    codecs = CODECS[shift:] + CODECS[:shift]
    return codecs[::-1] if (index // len(CODECS)) % 2 else codecs


def measure(group, name, dims, pixels, level, rounds, directory):
    w, h, c = dims
    if len(pixels) != w * h * c:
        raise ValueError(f"wrong pixel count for {name}")
    raw, png = directory / "pixels", directory / "shared.png"
    raw.write_bytes(pixels)
    expected, raw_hash, png_hash = preflight(dims, level, raw, png)
    for i in range(rounds):
        ops = ("encode", "decode") if i % 2 == 0 else ("decode", "encode")
        for op in ops:
            encode = op == "encode"
            for codec in order(i):
                data, ns, base, peak = invoke(codec, op, dims, level, raw if encode else png)
                if digest(data) != (expected[codec] if encode else raw_hash):
                    raise ValueError(f"output changed for {codec} {op} {name}")
                yield (group, name, w, h, c, level, i + 1, op, codec, ns, base, peak,
                       len(pixels), len(data) if encode else png.stat().st_size,
                       raw_hash if encode else png_hash)


def gradient(w, h):
    # Tiled color ramps with a changing alpha channel.
    row = bytes(i // 16 for i in range(w))
    alpha = bytes(i % 256 for i in range(w))
    pixels = bytearray(w * h * 4)
    pixels[0::4] = row * h
    pixels[1::4] = b"".join(bytes([y // 12]) * w for y in range(h))
    pixels[2::4] = alpha * h
    pixels[3::4] = b"".join(bytes([y % 256]) * w for y in range(h))
    return pixels


def cases(smoke, photos):
    rng = random.Random(2718)
    if smoke:
        for c in (3, 4):
            yield "small", f"random-{c}", (89, 53, c), rng.randbytes(89 * 53 * c)
        return
    yield "noise", "noise", (1024, 1024, 3), rng.randbytes(1024 * 1024 * 3)
    for w, h in ((1920, 1080), (3840, 2160)):
        yield f"{h}p", "gradient", (w, h, 4), gradient(w, h)
    if photos:
        paths = sorted(photos.resolve().glob("*.png"))
        if not paths:
            raise ValueError(f"no PNG files in {photos}")
        for path in paths:
            with path.open("rb") as f:
                hdr = f.read(29)
            if hdr[:8] != SIG or hdr[12:16] != b"IHDR" or hdr[24:26] != b"\x08\x02":
                raise ValueError(f"expected RGB8 PNG {path}")
            w, h = struct.unpack_from(">II", hdr, 16)
            pixels = subprocess.check_output(["magick", path, "-depth", "8", "rgb:-"])
            yield "photos", path.stem, (w, h, 3), pixels


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=8)
    parser.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    parser.add_argument("--level", type=int, choices=range(1, 10), default=6)
    parser.add_argument("--output", type=Path, required=True)
    corpus = parser.add_mutually_exclusive_group()
    corpus.add_argument("--smoke", action="store_true")
    corpus.add_argument("--photos", type=Path)
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("expected positive rounds")
    os.sched_setaffinity(0, {args.cpu})
    print(f"CPU {args.cpu}, level {args.level}, {args.rounds} rounds", flush=True)
    if args.output.exists():
        parser.error(f"output already exists {args.output}")
    # Publish only a complete run. A truncated corpus can look like a valid smaller one.
    with tempfile.TemporaryDirectory() as tmp, tempfile.NamedTemporaryFile(
        "w", dir=args.output.parent, newline=""
    ) as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(FIELDS)
        for group, name, dims, pixels in cases(args.smoke, args.photos):
            print(group, name, dims, flush=True)
            writer.writerows(measure(group, name, dims, pixels, args.level, args.rounds, Path(tmp)))
        f.flush()
        os.link(f.name, args.output)


if __name__ == "__main__":
    main()
