"""Independent scanline arithmetic and chunk framing, using Python zlib."""
import random
import struct
import unittest
import zlib

from test_cli import run

SIG = b"\x89PNG\r\n\x1a\n"


def chunk(tag, data=b""):
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))


def header(w, h, color, depth=8, compression=0, filtering=0, interlace=0):
    return struct.pack(">IIBBBBB", w, h, depth, color, compression, filtering, interlace)


def scanlines(raw, w, h, c, filters):
    """Compute PNG residuals using signed distances to the original Paeth estimate."""
    result = bytearray()
    stride = w * c
    for y in range(h):
        mode = filters[y % len(filters)]
        result.append(mode)
        for x in range(stride):
            i = y * stride + x
            a = raw[i - c] if x >= c else 0
            b = raw[i - stride] if y else 0
            d = raw[i - stride - c] if y and x >= c else 0
            p = a + b - d
            paeth = min((a, b, d), key=lambda v: abs(v - p))
            result.append((raw[i] - (0, a, b, (a + b) // 2, paeth)[mode]) % 256)
    return bytes(result)


class Interop(unittest.TestCase):
    def check_encoded(self, image, ihdr, expected):
        start = SIG + chunk(b"IHDR", ihdr)
        self.assertTrue(image.startswith(start))
        n, tag = struct.unpack_from(">I4s", image, len(start))
        self.assertEqual(tag, b"IDAT")
        z = image[len(start) + 8:len(start) + 8 + n]
        self.assertEqual(image, start + chunk(b"IDAT", z) + chunk(b"IEND"))
        reader = zlib.decompressobj()
        self.assertEqual(reader.decompress(z), expected)
        self.assertTrue(reader.eof)
        self.assertFalse(reader.unused_data)

    def test_encoder_matrix(self):
        rng = random.Random(2718)
        for c in (3, 4):
            for mode in range(5):
                for level in range(11):
                    with self.subTest(channels=c, mode=mode, level=level):
                        w, h = level + 1, 7
                        raw = rng.randbytes(w * h * c)
                        image = run("encode", w, h, c, mode, level, data=raw)
                        self.check_encoded(image, header(w, h, 2 if c == 3 else 6),
                                           scanlines(raw, w, h, c, [mode]))
                        self.assertEqual(run("decode", data=image), raw)

    def test_vector_head_body_and_tail(self):
        rng = random.Random(591)
        for c in (3, 4):
            for w in range(1, 36):
                with self.subTest(channels=c, width=w):
                    # RGB visits every tail modulo 16. Include first-row zeroes,
                    # equal neighbors, repeated rows and independent random bytes.
                    line = rng.randbytes(w * c)
                    pixels = bytes(w * c) + line * 2 + rng.randbytes(w * c) + bytes([255]) * w * c
                    encoded = run("encode", w, 5, c, 4, 6, data=pixels)
                    self.check_encoded(encoded, header(w, 5, 2 if c == 3 else 6),
                                       scanlines(pixels, w, 5, c, [4]))
                    self.assertEqual(run("decode", data=encoded), pixels)

    def test_multiple_deflate_blocks(self):
        # Cross a 65,535-byte stored block boundary and the 32 KiB history window.
        raw = random.Random(109).randbytes(256 * 128 * 4)
        for level in (0, 6):
            image = run("encode", 256, 128, 4, 4, level, data=raw)
            self.check_encoded(image, header(256, 128, 6), scanlines(raw, 256, 128, 4, [4]))
            self.assertEqual(run("decode", data=image), raw)

    def test_crc_dispatch_and_all_slicing_tails(self):
        w, h, c = 64, 40, 3
        raw = random.Random(872).randbytes(w * h * c)
        compressed = zlib.compress(scanlines(raw, w, h, c, [4]), 0)
        start = SIG + chunk(b"IHDR", header(w, h, 2))
        for n in (511, 512, 513, 4095, *range(4096, 4104)):
            with self.subTest(idat_length=n):
                first = chunk(b"IDAT", compressed[:n])
                end = chunk(b"IDAT", compressed[n:]) + chunk(b"IEND")
                self.assertEqual(run("decode", data=start + first + end), raw)
                bad = first[:-1] + bytes([first[-1] ^ 1])
                run("decode", data=start + bad + end, status=2)

    def test_mixed_filters_and_split_idat(self):
        for c in (3, 4):
            w, h = 13, 10
            raw = random.Random(98).randbytes(w * h * c)
            rows = scanlines(raw, w, h, c, [4, 2, 3, 0, 1])
            start = SIG + chunk(b"IHDR", header(w, h, 2 if c == 3 else 6))
            for level in (0, 1, 9):
                z = zlib.compress(rows, level)
                # Include empty chunks and split both the header and checksum.
                body = chunk(b"IDAT") + b"".join(chunk(b"IDAT", z[i:i+1]) for i in range(len(z)))
                self.assertEqual(run("decode", data=start + body + chunk(b"IEND")), raw)


class Rejection(unittest.TestCase):
    hdr = chunk(b"IHDR", header(1, 1, 2))
    z = zlib.compress(b"\x00abc")
    body = chunk(b"IDAT", z)
    end = chunk(b"IEND")
    valid = SIG + hdr + body + end

    def test_every_truncation_and_byte_position(self):
        self.assertEqual(run("decode", data=self.valid), b"abc")
        for i in range(len(self.valid)):
            with self.subTest(offset=i):
                run("decode", data=self.valid[:i], status=2)
                changed = bytearray(self.valid)
                changed[i] ^= 1
                run("decode", data=changed, status=2)

    def test_chunk_policy(self):
        for data in [
            self.body + self.end, self.hdr + self.end, self.hdr + self.hdr + self.body + self.end,
            self.hdr + self.body + chunk(b"IEND", b"more"), self.hdr + self.body + self.end * 2,
            self.hdr + chunk(b"IDAT") + self.end, self.hdr + self.body + self.end + b"x",
            self.hdr + chunk(b"tRNS", bytes(6)) + self.body + self.end,
            self.hdr + chunk(b"ABCD") + self.body + self.end,
            self.hdr + chunk(b"IDAT", self.z[:3]) + chunk(b"tEXt", b"a\0b")
            + chunk(b"IDAT", self.z[3:]) + self.end,
        ]:
            run("decode", data=SIG + data, status=2)

    def test_header_policy(self):
        for payload in [
            b"", header(0, 1, 2), header(1, 0, 2), header(1, 1, 3), header(1, 1, 0),
            header(1, 1, 4), header(1, 1, 2, depth=16), header(1, 1, 2, interlace=1),
            header(1, 1, 2, compression=1), header(1, 1, 2, filtering=1),
            header(0xffffffff, 0xffffffff, 6), header(1 << 24, 8, 6),
        ]:
            run("decode", data=SIG + chunk(b"IHDR", payload) + self.body + self.end, status=2)

    def test_inner_stream_with_correct_outer_crc(self):
        for z in [
            self.z[:-1], self.z + b"x", self.z[:-1] + bytes([self.z[-1] ^ 1]),
            zlib.compress(b"\x05abc"), zlib.compress(b"\x00ab"), zlib.compress(b"\x00abcd"),
        ]:
            run("decode", data=SIG + self.hdr + chunk(b"IDAT", z) + self.end, status=2)
