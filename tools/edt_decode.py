#!/usr/bin/env python3
"""Pure-Python decoder for ActiveSoft .EDT (24-bit) and .ED8/.SAL (8-bit) images (MIT License).

Implements the documented ActiveSoft .TRUE / .8Bit decompression format
(per morkt/GARbro ArcFormats/ActiveSoft/ImageEDT.cs, MIT License).
"""

from __future__ import annotations

import argparse
import struct
from pathlib import Path
from typing import Tuple

from PIL import Image

EDT_SIG = b".TRUE\x8d\x5d\x8c\xcb\x00"
ED8_SIG = b".8Bit\x8d\x5d\x8c\xcb\x00"

# ED8 shift table (signed nibbles: dx = s >> 4, dy = s & 0xf)
_ED8_SHIFT_TABLE = (
    -0x10,  0x01, -0x20, -0x0F,  0x11,  0x02, -0x1F,  0x21,
    -0x1E, -0x0E,  0x12,  0x22,  0x03, -0x0D,
)

# Signed byte helper for C# sbyte semantics on nibble shifts
_ED8_DX_DY = tuple((((s >> 4) & 0xF) - (16 if ((s >> 4) & 0x8) else 0), s & 0xF) for s in _ED8_SHIFT_TABLE)


class _BitReader:
    __slots__ = ("buf", "pos", "end", "bits")

    def __init__(self, buf: bytes, start: int = 0, end: int | None = None) -> None:
        self.buf = buf
        self.pos = start
        self.end = len(buf) if end is None else end
        self.bits = 1

    def next_bit(self) -> int:
        bits = self.bits
        if bits == 1:
            if self.pos >= self.end:
                raise ValueError("Unexpected EOF in ActiveSoft bitstream")
            bits = self.buf[self.pos] | 0x100
            self.pos += 1
        bit = bits & 1
        self.bits = bits >> 1
        return bit

    def read_bits(self, data: int, count: int) -> int:
        buf = self.buf
        pos = self.pos
        end = self.end
        bits = self.bits
        while count > 0:
            if bits == 1:
                if pos >= end:
                    raise ValueError("Unexpected EOF in ActiveSoft bitstream")
                bits = buf[pos] | 0x100
                pos += 1
            data = (data << 1) | (bits & 1)
            bits >>= 1
            count -= 1
        self.pos = pos
        self.bits = bits
        return data

    def count_bits(self) -> int:
        bit = 1
        count = 0
        buf = self.buf
        pos = self.pos
        end = self.end
        bits = self.bits
        while count < 0x20 and bit == 1:
            count += 1
            if bits == 1:
                if pos >= end:
                    raise ValueError("Unexpected EOF in ActiveSoft bitstream")
                bits = buf[pos] | 0x100
                pos += 1
            bit = bits & 1
            bits >>= 1
        self.pos = pos
        self.bits = bits
        count -= 1
        if count != 0:
            return self.read_bits(1, count)
        return 1


def _copy_overlapped(out: bytearray, src: int, dst: int, count: int) -> None:
    if src + count <= dst or src >= dst + count:
        out[dst : dst + count] = out[src : src + count]
    else:
        for i in range(count):
            out[dst + i] = out[src + i]


def decode_edt(data: bytes) -> Image.Image:
    """Decode a .TRUE (.EDT) 24-bit BGR image to a PIL RGB Image."""
    if len(data) < 0x22 or data[:10] != EDT_SIG:
        raise ValueError("Not a valid ActiveSoft .EDT (.TRUE) image")
    width, height = struct.unpack_from("<HH", data, 0x0E)
    comp_size, extra_size = struct.unpack_from("<II", data, 0x1A)
    if width == 0 or height == 0:
        raise ValueError(f"Invalid EDT dimensions: {width}x{height}")
    if extra_size == 0 or extra_size % 3 != 0:
        raise ValueError(f"Invalid EDT extra_size: {extra_size}")
    packed_start = 0x22
    extra_start = packed_start + comp_size
    if extra_start + extra_size > len(data):
        raise ValueError("EDT stream exceeds file size")

    br = _BitReader(data, packed_start, extra_start)
    extra_pos = extra_start
    extra_end = extra_start + extra_size

    out_len = width * height * 3
    out = bytearray(out_len)
    stride = width * 3

    shift_table = [0] * 32
    off = stride * -4
    idx = 0
    while off != 0:
        sh = off - 9
        for _ in range(7):
            shift_table[idx] = sh
            idx += 1
            sh += 3
        off += stride
    off = -12
    while off != 0:
        shift_table[idx] = off
        idx += 1
        off += 3

    # First pixel from extra stream
    if extra_pos + 3 > extra_end:
        raise ValueError("Unexpected EOF in EDT extra stream")
    out[0:3] = data[extra_pos : extra_pos + 3]
    extra_pos += 3
    dst = 3

    next_bit = br.next_bit
    read_bits = br.read_bits
    count_bits = br.count_bits

    delta_lut = (0x18, 0x17, 0x19, 0x11)

    while dst < out_len:
        if next_bit() == 1:
            if next_bit() == 0:
                offset = shift_table[read_bits(0, 5)]
                if dst < -offset:
                    break
                count = count_bits() * 3
                if dst + count > out_len:
                    count = out_len - dst
                _copy_overlapped(out, dst + offset, dst, count)
                dst += count
            else:
                offset = -3
                if next_bit() == 1:
                    offset = shift_table[delta_lut[read_bits(0, 2)]]
                    if dst < -offset:
                        break
                for _ in range(3):
                    b = out[dst + offset]
                    if b < 2:
                        b = 2
                    elif b > 0xFD:
                        b = 0xFD
                    if next_bit() == 1:
                        b2 = 1 + next_bit()
                        if next_bit() == 0:
                            b -= b2
                        else:
                            b += b2
                    out[dst] = b & 0xFF
                    dst += 1
        else:
            if extra_pos + 3 > extra_end:
                raise ValueError("Unexpected EOF in EDT extra stream")
            out[dst : dst + 3] = data[extra_pos : extra_pos + 3]
            extra_pos += 3
            dst += 3

    return Image.frombytes("RGB", (width, height), bytes(out), "raw", "BGR")


def decode_ed8(data: bytes) -> Image.Image:
    """Decode a .8Bit (.ED8 / .SAL) 8-bit indexed image to a PIL RGB/RGBA Image."""
    if len(data) < 0x1A or data[:10] != ED8_SIG:
        raise ValueError("Not a valid ActiveSoft .ED8 (.8Bit) image")
    width, height = struct.unpack_from("<HH", data, 0x0E)
    palette_size = struct.unpack_from("<i", data, 0x12)[0]
    if width == 0 or height == 0 or palette_size <= 0 or palette_size > 256:
        raise ValueError(f"Invalid ED8 header: {width}x{height} pal={palette_size}")

    pos = 0x1A
    # GARbro PaletteFormat.Bgr = 32-bit BGRx (4 bytes per color) in WPF? Verify by size!
    # Wait: compute expected BGR3 vs BGR4 cleanly using comp_size!
    comp_size = struct.unpack_from("<I", data, 0x16)[0]
    rem = len(data) - pos - comp_size
    if rem == palette_size * 4:
        pal_step = 4
    elif rem == palette_size * 3:
        pal_step = 3
    else:
        # Fallback: standard GARbro PaletteFormat.Bgr is 3 bytes (RGB/BGR) or 4 bytes.
        pal_step = 3 if pos + palette_size * 3 + comp_size <= len(data) else 4

    pal_rgb = bytearray(256 * 3)
    for i in range(palette_size):
        b = data[pos + i * pal_step]
        g = data[pos + i * pal_step + 1]
        r = data[pos + i * pal_step + 2]
        pal_rgb[i * 3] = r
        pal_rgb[i * 3 + 1] = g
        pal_rgb[i * 3 + 2] = b
    pos += palette_size * pal_step

    out_len = width * height
    out = bytearray(out_len)
    br = _BitReader(data, pos, len(data))
    next_bit = br.next_bit
    read_bits = br.read_bits
    count_bits = br.count_bits

    # Exact shift offsets matching GARbro: (shift >> 4) - (shift & 0xf) * width
    # Wait: C# sbyte arithmetic shift right on negative values:
    # -0x10 >> 4 == -1, 0x01 >> 4 == 0, -0x20 >> 4 == -2, -0x0F >> 4 == -1, 0x11 >> 4 == 1
    # -0x1F >> 4 == -2, 0x21 >> 4 == 2, -0x1E >> 4 == -2, -0x0E >> 4 == -1, 0x12 >> 4 == 1, 0x22 >> 4 == 2, 0x03 >> 4 == 0, -0x0D >> 4 == -1
    offsets = []
    for s in _ED8_SHIFT_TABLE:
        dx = s >> 4  # Python >> on negative ints is arithmetic floor shift, same as C# sbyte!
        dy = s & 0xF
        offsets.append(dx - dy * width)

    data_pos = 0
    while data_pos < out_len:
        out[data_pos] = read_bits(0, 8)
        data_pos += 1
        if data_pos == out_len:
            break
        if next_bit() == 1:
            continue
        prev_code = -1
        while data_pos < out_len:
            code = 0
            if next_bit() == 1:
                if next_bit() == 1:
                    code = next_bit() + 1
                code = (code << 1) + next_bit() + 1
            code = (code << 1) + next_bit()
            if code == prev_code:
                break
            prev_code = code
            count = count_bits()
            if prev_code >= 2:
                count += 1
            if data_pos + count > out_len:
                count = out_len - data_pos
            off = offsets[prev_code]
            _copy_overlapped(out, data_pos + off, data_pos, count)
            data_pos += count

    img = Image.frombytes("P", (width, height), bytes(out))
    img.putpalette(bytes(pal_rgb))
    return img.convert("RGB")


def decode_any(data: bytes) -> Tuple[str, Image.Image]:
    if data[:10] == EDT_SIG:
        return "EDT", decode_edt(data)
    if data[:10] == ED8_SIG:
        return "ED8", decode_ed8(data)
    raise ValueError(f"Unknown ActiveSoft image signature: {data[:12]!r}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Decode ActiveSoft .EDT/.ED8/.SAL images to PNG.")
    ap.add_argument("input", type=Path, help="Input .EDT / .ED8 / .SAL file")
    ap.add_argument("output", type=Path, help="Output .PNG file")
    args = ap.parse_args()

    kind, img = decode_any(args.input.read_bytes())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    img.save(args.output)
    print(f"Decoded {kind} {img.size[0]}x{img.size[1]} -> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
