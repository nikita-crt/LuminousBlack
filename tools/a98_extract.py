#!/usr/bin/env python3
"""Pure-Python reader for ActiveSoft A98SYS engine .PAK archives (MIT License).

Supports:
  - Standard A98 .PAK archives (A98FAST.PAK, A98SYS.PAK, STREAM.PAK):
      [u16 count] + count * (8-byte stem + 4-byte ext + u32 offset)
      The last entry is normally the sentinel '..END' giving the archive end.
  - Voice .PAK archives (VOICE.PAK, VOICE2.PAK) where u16[0] == 0x4000:
      [u16 0x4000][u16 count] + count * (u32 meta + u32 offset)
      + entry_count * (8-byte stem + 4-byte ext + u32 size)
"""

from __future__ import annotations

import argparse
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List


@dataclass(frozen=True)
class PakEntry:
    name: str
    offset: int
    size: int


def _read_name(buf: bytes, pos: int) -> str:
    stem = buf[pos : pos + 8].split(b"\x00", 1)[0].rstrip(b" ").decode("ascii", errors="replace")
    ext = buf[pos + 8 : pos + 12].split(b"\x00", 1)[0].rstrip(b" ").decode("ascii", errors="replace")
    if not stem:
        return ""
    return f"{stem}.{ext}" if ext else stem


def list_entries(pak_path: Path) -> List[PakEntry]:
    """Read entry table from either standard A98 .PAK or A98 voice .PAK."""
    file_size = pak_path.stat().st_size
    with pak_path.open("rb") as fp:
        hdr = fp.read(4)
        if len(hdr) < 4:
            raise ValueError(f"Truncated PAK header: {pak_path}")
        first = struct.unpack_from("<H", hdr, 0)[0]
        if first == 0x4000:
            count = struct.unpack_from("<H", hdr, 2)[0]
            tbl_bytes = fp.read(count * 8)
            offsets: List[int] = []
            for i in range(count):
                off = struct.unpack_from("<I", tbl_bytes, i * 8 + 4)[0]
                if off == file_size and i + 1 == count:
                    break
                if off > file_size:
                    raise ValueError(f"Voice PAK offset out of bounds: {off} > {file_size}")
                offsets.append(off)
            meta_bytes = fp.read(len(offsets) * 16)
            entries: List[PakEntry] = []
            for i, off in enumerate(offsets):
                base = i * 16
                name = _read_name(meta_bytes, base)
                size = struct.unpack_from("<I", meta_bytes, base + 12)[0]
                if not name or off + size > file_size:
                    raise ValueError(f"Invalid voice PAK entry #{i}: name={name!r} off={off} size={size}")
                entries.append(PakEntry(name=name, offset=off, size=size))
            return entries

        count = first
        if count <= 1:
            raise ValueError(f"Invalid A98 PAK entry count: {count}")
        idx_bytes = hdr[2:] + fp.read(count * 16 - 2)
        if len(idx_bytes) < count * 16:
            raise ValueError(f"Truncated A98 PAK index: {pak_path}")
        entries = []
        for i in range(count - 1):
            base = i * 16
            name = _read_name(idx_bytes, base)
            off = struct.unpack_from("<I", idx_bytes, base + 12)[0]
            nxt = struct.unpack_from("<I", idx_bytes, base + 16 + 12)[0]
            if not name or nxt < off or nxt > file_size:
                raise ValueError(f"Invalid A98 PAK entry #{i}: name={name!r} off={off} nxt={nxt}")
            entries.append(PakEntry(name=name, offset=off, size=nxt - off))
        return entries


def read_all(pak_path: Path, ext_filter: tuple[str, ...] | None = None) -> Dict[str, bytes]:
    """Load entries from a PAK archive into memory keyed by UPPERCASE filename."""
    wanted = {e.lower() for e in ext_filter} if ext_filter else None
    out: Dict[str, bytes] = {}
    with pak_path.open("rb") as fp:
        for ent in list_entries(pak_path):
            if wanted is not None and Path(ent.name).suffix.lower() not in wanted:
                continue
            fp.seek(ent.offset)
            out[ent.name.upper()] = fp.read(ent.size)
    return out


def extract_to_dir(pak_path: Path, out_dir: Path, ext_filter: tuple[str, ...] | None = None) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    wanted = {e.lower() for e in ext_filter} if ext_filter else None
    count = 0
    with pak_path.open("rb") as fp:
        for ent in list_entries(pak_path):
            if wanted is not None and Path(ent.name).suffix.lower() not in wanted:
                continue
            fp.seek(ent.offset)
            (out_dir / ent.name.upper()).write_bytes(fp.read(ent.size))
            count += 1
    return count


def main() -> int:
    ap = argparse.ArgumentParser(description="List or extract ActiveSoft A98SYS .PAK archives.")
    ap.add_argument("pak", type=Path, help="Input .PAK file")
    ap.add_argument("--list", action="store_true", help="List entries instead of extracting")
    ap.add_argument("--out", type=Path, help="Output directory")
    ap.add_argument("--ext", action="append", help="Filter by extension (e.g. .edt, .hgo)")
    args = ap.parse_args()

    exts = tuple(e if e.startswith(".") else f".{e}" for e in args.ext) if args.ext else None
    if args.list or args.out is None:
        ents = list_entries(args.pak)
        for e in ents:
            if exts is None or Path(e.name).suffix.lower() in {x.lower() for x in exts}:
                print(f"{e.name:<16s} offset={e.offset:10d} size={e.size:10d}")
        print(f"Total entries: {len(ents)}")
        return 0

    n = extract_to_dir(args.pak, args.out, exts)
    print(f"Extracted {n} files -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
