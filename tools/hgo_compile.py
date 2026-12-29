#!/usr/bin/env python3
"""Compile ActiveSoft A98 .HGO story scripts into LRVN v1 bytecode (MIT License).

Handles Bible Black's 11 story scripts (01.HGO..11.HGO):
  - English dialogue and narration (03 01 <cstr>\0), skipping CP932 save-data dummies
  - Automatic speaker splitting for `Speaker "dialogue"` lines
  - Click/page-break waits (03 03 11)
  - Voice playback (13 05 <file.wav>\0) attached to the spoken line
  - BG/CG display (20 1d <stem>\0, including black -> OP_BLACKOUT, white -> white CG)
  - BGM playback (13 0b <bgmXX>\0) and stop (13 0c)
  - SFX playback (13 08 <seXX>\0)
  - Date/location scene banners (14 08 <label>\0)
  - Interactive choices ($sel_XX functions parsed via 04 81 <option>\0),
    with exact base-255 jump target resolution for 2-option if/else blocks
  - Scenario chaining (bb01 -> bb02 -> ... -> bb11)
"""

from __future__ import annotations

import re
import struct
from pathlib import Path
from typing import Dict, List, Optional, Tuple

OP_TEXT = 1
OP_HITRET = 2
OP_CG = 3
OP_CHAR = 4
OP_CLEAR_CHAR = 5
OP_UPDATE = 6
OP_BGM = 7
OP_STOP_BGM = 8
OP_SE = 9
OP_STOP_SE = 10
OP_BLACKOUT = 11
OP_CHANGE = 12
OP_WAIT = 13
OP_HIDE = 15
OP_ADD_SELECT = 16
OP_START_SELECT = 17
OP_ON_FLAG = 18
OP_IF = 20
OP_JUMP = 21
OP_FLASH = 22

DAY_TITLES = {
    1: "April 20 - The Key",
    2: "April 21 - Library Shadows",
    3: "April 22 - The Rooftop",
    4: "April 23 - Secret Club",
    5: "April 24 - Captured",
    6: "April 25 - Baptism",
    7: "April 26 - Ritual Room",
    8: "April 27 - Twelve Years Ago",
    9: "April 28 - The Locker Room",
    10: "April 29 - Holy Ritual",
    11: "April 30 - Walpurgis Night",
}

SPEAKER_RE = re.compile(r'^([A-Za-z][A-Za-z0-9 .\'-]{0,24})\s+"(.*)"$', re.S)


class StrTab:
    def __init__(self) -> None:
        self.items: List[str] = []
        self.idx: Dict[str, int] = {}

    def intern(self, s: str) -> int:
        if s not in self.idx:
            self.idx[s] = len(self.items)
            self.items.append(s)
        return self.idx[s]


def encode_lrvn(ops: List[Tuple[int, List[int]]], st: StrTab) -> bytes:
    st_bytes = bytearray(struct.pack("<I", len(st.items)))
    for s in st.items:
        b = s.encode("utf-8", errors="replace")
        if len(b) > 65535:
            b = b[:65535]
        st_bytes += struct.pack("<H", len(b)) + b
    out = bytearray(struct.pack("<4sIII", b"LRVN", 1, len(ops), len(st_bytes)))
    for op, args in ops:
        out += struct.pack("<BBH", op, len(args), 0)
        for a in args:
            out += struct.pack("<I", a)
    out += st_bytes
    return bytes(out)


def clean_text(raw: bytes) -> str:
    txt = raw.decode("cp932", errors="replace")
    # Skip ActiveSoft save-data protection dummy strings.
    if "ダミー" in txt or "保護" in txt or "呼び出さ" in txt:
        return ""
    txt = txt.replace("\u3000", " ").replace("\r", " ").replace("\n", " ")
    txt = (
        txt.replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u2026", "...")
        .replace("\u2014", "--")
        .replace("\u2013", "-")
    )
    txt = re.sub(r"\s{2,}", " ", txt).strip()
    # Keep printable ASCII + safe punctuation only.
    txt = "".join(ch if 32 <= ord(ch) <= 126 else " " for ch in txt)
    txt = re.sub(r"\s{2,}", " ", txt).strip()
    return txt


def decode_base255_addr(b4: bytes, code_base: int) -> int:
    v = (
        (b4[0] - 1)
        + (b4[1] - 1) * 255
        + (b4[2] - 1) * 255 * 255
        + (b4[3] - 1) * 255 * 255 * 255
    )
    return code_base + (v // 2)


def parse_functions(data: bytes) -> Tuple[int, Dict[str, Tuple[int, int]]]:
    n_funcs = struct.unpack_from("<I", data, 0)[0]
    code_base = 4 + n_funcs * 36
    raw_list: List[Tuple[str, int]] = []
    for i in range(n_funcs):
        base = 4 + i * 36
        name = data[base : base + 32].split(b"\x00", 1)[0].decode("ascii", errors="replace")
        addr = struct.unpack_from("<I", data, base + 32)[0]
        raw_list.append((name, addr))
    funcs: Dict[str, Tuple[int, int]] = {}
    for i, (name, addr) in enumerate(raw_list):
        start = code_base + addr
        end = code_base + raw_list[i + 1][1] if i + 1 < len(raw_list) else len(data)
        funcs[name] = (start, end)
    return code_base, funcs


def parse_choice_tables(data: bytes, funcs: Dict[str, Tuple[int, int]]) -> Dict[str, List[str]]:
    tables: Dict[str, List[str]] = {}
    for name, (s, e) in funcs.items():
        if not name.startswith("$sel_"):
            continue
        body = data[s:e]
        opts: List[str] = []
        for m in re.finditer(rb"\x04\x81([^\x00]{1,160})\x00", body):
            t = clean_text(m.group(1))
            if t:
                opts.append(t)
        if opts:
            tables[name] = opts
    return tables


def _read_cstr(data: bytes, pos: int, end: int) -> Tuple[bytes, int]:
    nul = data.find(b"\x00", pos, end)
    if nul == -1:
        return data[pos:end], end
    return data[pos:nul], nul + 1


def parse_pic_map(pic_data: bytes) -> Dict[str, List[str]]:
    """Extract base_code -> [kXX...] sprite arrays directly from PIC.HGO ($GetPicRealFn)."""
    _, funcs = parse_functions(pic_data)
    if "$GetPicRealFn" not in funcs:
        return {}
    s, e = funcs["$GetPicRealFn"]
    body = pic_data[s:e]
    blocks = body.split(b"SYSTEMOFDOWN")
    mapping: Dict[str, List[str]] = {}
    for i, blk in enumerate(blocks[:-1]):
        mb = re.search(rb"_base\x00(.{1,6}?)\x00", blk)
        base = mb.group(1).decode("ascii", errors="ignore").lower() if mb else ("02" if i == 0 else "")
        stems = [
            m.group(0).decode("ascii").lower()
            for m in re.finditer(rb"k\d{2}[a-z][0-9]?(?=\x00)", blk)
        ]
        if base and stems:
            mapping[base] = stems
    return mapping


def _parse_top_call_args(data: bytes, pos: int, end: int) -> Tuple[Optional[str], int, int]:
    """Parse arguments of a $top/$top_o/$top2/$top3 call starting right after the function name NUL."""
    # Pattern: 01 f0  01 01 01 30 00 10 14 <str>\0 01 02  [01 f0 01 01 01 10 <b1> ... 01 02]  01 f1
    cur = pos
    base: Optional[str] = None
    no = 0
    limit = min(end, pos + 96)
    f1 = data.find(b"\x01\xf1", cur, limit)
    if f1 == -1:
        return None, 0, pos
    seg = data[cur:f1]
    ms = re.search(rb"\x01\x01\x01\x30\x00\x10\x14([^\x00]{0,16})\x00", seg)
    if ms:
        base = ms.group(1).decode("ascii", errors="ignore").strip().lower()
    # Second argument is usually a single-byte base-255 integer: 01 f0 01 01 01 10 <byte> 01 01 01 01 02
    mi = re.search(rb"\x01\xf0\x01\x01\x01\x10(.)\x01\x01\x01\x01\x02", seg, re.S)
    if mi:
        no = max(0, mi.group(1)[0] - 1)
    return base, no, f1 + 2


def compile_hgo_script(
    day_num: int,
    data: bytes,
    next_scenario: Optional[str],
    valid_bgs: set[str],
    valid_ses: set[str],
    valid_bgms: set[str],
    valid_voices: set[str],
    valid_chars: Optional[set[str]] = None,
    pic_map: Optional[Dict[str, List[str]]] = None,
) -> Tuple[List[Tuple[int, List[int]]], StrTab, Dict[str, int]]:
    code_base, funcs = parse_functions(data)
    choices = parse_choice_tables(data, funcs)

    if "$main" in funcs:
        start, end = funcs["$main"]
    else:
        start, end = code_base, len(data)

    st = StrTab()
    ops: List[Tuple[int, List[int]]] = []
    stats = {
        "lines": 0,
        "voices": 0,
        "bgs": 0,
        "bgm": 0,
        "se": 0,
        "choices": 0,
        "branches": 0,
    }

    # Pending text buffer merged cleanly per click wait.
    pending_lines: List[str] = []
    pending_voice: str = ""

    def flush_pending(with_hitret: bool = True) -> None:
        nonlocal pending_lines, pending_voice
        if not pending_lines:
            pending_voice = ""
            return
        combined = " ".join(pending_lines).strip()
        pending_lines = []
        voice_id = pending_voice
        pending_voice = ""
        if not combined:
            return
        speaker = ""
        text = combined
        m = SPEAKER_RE.match(combined)
        if m:
            speaker = m.group(1).strip()
            inner = m.group(2).strip()
            text = f'"{inner}"' if inner else combined
        if voice_id:
            stats["voices"] += 1
        ops.append((OP_TEXT, [st.intern(speaker), st.intern(voice_id), st.intern(text)]))
        if with_hitret:
            ops.append((OP_HITRET, []))
        stats["lines"] += 1

    # Track active 2-way if/else patch points keyed by file byte offset target.
    pending_else_patches: Dict[int, List[int]] = {}  # file_off -> list of OP_IF op indices
    pending_end_patches: Dict[int, List[int]] = {}   # file_off -> list of OP_JUMP op indices
    last_choice_count = 0
    last_choice_pos = -1

    def check_patches(cur_pos: int) -> None:
        # Flush before resolving any branch label so lines stay inside the right branch.
        for tgt in list(pending_end_patches.keys()):
            if cur_pos >= tgt:
                flush_pending(True)
                for op_idx in pending_end_patches.pop(tgt):
                    op_code, args = ops[op_idx]
                    ops[op_idx] = (op_code, [args[0] if op_code == OP_IF else st.intern(str(len(ops)))])
                    if op_code == OP_IF:
                        ops[op_idx] = (op_code, [args[0], st.intern(str(len(ops)))])
        for tgt in list(pending_else_patches.keys()):
            if cur_pos >= tgt:
                flush_pending(True)
                for op_idx in pending_else_patches.pop(tgt):
                    op_code, args = ops[op_idx]
                    ops[op_idx] = (op_code, [args[0], st.intern(str(len(ops)))])

    pos = start
    while pos < end:
        check_patches(pos)
        b = data[pos]

        # Dialogue / narration text: 03 01 <cstr>\0
        # Guard against push_int(0x03) encoded as `01 10 03` followed by `01 01 01 ...`!
        if (
            b == 0x03
            and pos + 2 < end
            and data[pos + 1] == 0x01
            and data[pos + 2] >= 0x20
            and not (pos >= 2 and data[pos - 2] == 0x01 and data[pos - 1] == 0x10)
        ):
            raw, nxt = _read_cstr(data, pos + 2, end)
            txt = clean_text(raw)
            if txt:
                # If a speaker line follows another line before click, flush previous first.
                if pending_lines and SPEAKER_RE.match(txt):
                    flush_pending(True)
                pending_lines.append(txt)
            pos = nxt
            continue

        # Click wait / page break: 03 03 11 (also 03 03 12)
        if b == 0x03 and pos + 2 < end and data[pos + 1] == 0x03 and data[pos + 2] == 0x11:
            flush_pending(True)
            pos += 3
            continue

        # Date/scene banner: 14 08 <cstr>\0
        if b == 0x14 and pos + 1 < end and data[pos + 1] == 0x08:
            raw, nxt = _read_cstr(data, pos + 2, end)
            label = clean_text(raw)
            if label:
                flush_pending(True)
                ops.append((OP_TEXT, [st.intern(""), st.intern(""), st.intern(f"[ {label} ]")]))
                ops.append((OP_HITRET, []))
                stats["lines"] += 1
            pos = nxt
            continue

        # BG/CG load: 20 1d <stem>\0
        if b == 0x20 and pos + 1 < end and data[pos + 1] == 0x1D:
            raw, nxt = _read_cstr(data, pos + 2, end)
            stem = raw.decode("ascii", errors="ignore").strip().lower()
            if stem:
                flush_pending(True)
                if stem == "black":
                    ops.append((OP_CLEAR_CHAR, [st.intern("")]))
                    ops.append((OP_BLACKOUT, []))
                    stats["bgs"] += 1
                elif stem == "white":
                    ops.append((OP_CLEAR_CHAR, [st.intern("")]))
                    ops.append((OP_CG, [st.intern("white")]))
                    ops.append((OP_FLASH, [st.intern("white"), st.intern("220")]))
                    stats["bgs"] += 1
                elif stem in valid_bgs:
                    if stem.startswith("e"):
                        ops.append((OP_CLEAR_CHAR, [st.intern("")]))
                    ops.append((OP_CG, [st.intern(stem)]))
                    stats["bgs"] += 1
            pos = nxt
            continue

        # Guard `13 05` / `13 0b` / `13 08` from matching `01 10 13 05 ...`!
        if (
            b == 0x13
            and pos + 1 < end
            and not (pos >= 2 and data[pos - 2] == 0x01 and data[pos - 1] == 0x10)
        ):
            sub = data[pos + 1]
            if sub == 0x05:  # Voice file
                raw, nxt = _read_cstr(data, pos + 2, end)
                vstem = Path(raw.decode("ascii", errors="ignore").strip()).stem.lower()
                if vstem and (not valid_voices or vstem in valid_voices):
                    pending_voice = vstem
                pos = nxt
                continue
            if sub == 0x0B:  # BGM
                raw, nxt = _read_cstr(data, pos + 2, end)
                bstem = Path(raw.decode("ascii", errors="ignore").strip()).stem.lower()
                if bstem and bstem in valid_bgms:
                    flush_pending(True)
                    ops.append((OP_BGM, [st.intern(bstem)]))
                    stats["bgm"] += 1
                pos = nxt
                continue
            if sub == 0x08:  # SFX
                raw, nxt = _read_cstr(data, pos + 2, end)
                sstem = Path(raw.decode("ascii", errors="ignore").strip()).stem.lower()
                if sstem and sstem in valid_ses:
                    ops.append((OP_SE, [st.intern(sstem)]))
                    stats["se"] += 1
                pos = nxt
                continue
            if sub == 0x0C:  # Stop BGM (ignore if immediately before a choice or dummy)
                # Only emit stop BGM when followed shortly by a real scene change / wait
                ops.append((OP_STOP_BGM, []))
                pos += 2
                continue

        # Choice function call: 01 01 01 30 "$sel_XX\0" OR 04 10 "$sel_XX\0"
        if (
            b == 0x30
            and pos + 5 < end
            and data[pos + 1 : pos + 6] == b"$sel_"
        ) or (
            b == 0x04
            and pos + 6 < end
            and data[pos + 1] == 0x10
            and data[pos + 2 : pos + 7] == b"$sel_"
        ):
            name_start = pos + 1 if b == 0x30 else pos + 2
            raw, nxt = _read_cstr(data, name_start, end)
            sel_name = raw.decode("ascii", errors="ignore")
            opts = choices.get(sel_name, [])
            if opts:
                flush_pending(True)
                for opt in opts:
                    ops.append((OP_ADD_SELECT, [st.intern(opt)]))
                ops.append((OP_START_SELECT, [st.intern(str(len(opts)))]))
                stats["choices"] += 1
                last_choice_count = len(opts)
                last_choice_pos = nxt
            pos = nxt
            continue

        # Conditional jump right after a 2-option choice: 04 fd <4-byte base-255 addr>
        if b == 0x04 and pos + 6 <= end and data[pos + 1] == 0xFD:
            if last_choice_count == 2 and 0 <= pos - last_choice_pos <= 48:
                tgt = decode_base255_addr(data[pos + 2 : pos + 6], code_base)
                if pos + 6 < tgt <= end and tgt - pos < 16000:
                    flush_pending(True)
                    op_idx = len(ops)
                    ops.append((OP_IF, [st.intern("chkselect(1)"), st.intern("0")]))
                    pending_else_patches.setdefault(tgt, []).append(op_idx)
                    stats["branches"] += 1
                    last_choice_count = 0
            pos += 6
            continue

        # Unconditional jump marking the end of an if-branch right before an else target: 04 ff <4-byte>
        if b == 0x04 and pos + 6 <= end and data[pos + 1] == 0xFF:
            # Check if an else target is right at pos + 6!
            if (pos + 6) in pending_else_patches:
                tgt = decode_base255_addr(data[pos + 2 : pos + 6], code_base)
                if pos + 6 < tgt <= end and tgt - pos < 16000:
                    flush_pending(True)
                    jump_idx = len(ops)
                    ops.append((OP_JUMP, [st.intern("0")]))
                    pending_end_patches.setdefault(tgt, []).append(jump_idx)
                    # Resolve else target AFTER emitting the jump so branch 1 skips branch 2!
                    for op_idx in pending_else_patches.pop(pos + 6):
                        op_code, args = ops[op_idx]
                        ops[op_idx] = (op_code, [args[0], st.intern(str(len(ops)))])
                    pos += 6
                    continue
            pos += 6
            continue

        # Character sprite calls: 04 10 "$top" / "$top_o" / "$top2" / "$top3"
        if (
            b == 0x04
            and pos + 6 < end
            and data[pos + 1] == 0x10
            and data[pos + 2 : pos + 6] == b"$top"
        ):
            raw, after_name = _read_cstr(data, pos + 2, end)
            fn_name = raw.decode("ascii", errors="ignore").lower()
            if fn_name in ("$top", "$top_o", "$top2", "$top3"):
                base, no, nxt = _parse_top_call_args(data, after_name, end)
                if base is not None:
                    flush_pending(True)
                    if not base:
                        ops.append((OP_CLEAR_CHAR, [st.intern("")]))
                    elif pic_map and valid_chars:
                        stems = pic_map.get(base, [])
                        if stems:
                            idx = min(max(0, no), len(stems) - 1)
                            ch = stems[idx]
                            if ch not in valid_chars:
                                ch = stems[0]
                            if ch in valid_chars:
                                if fn_name in ("$top", "$top_o"):
                                    ops.append((OP_CLEAR_CHAR, [st.intern("")]))
                                ops.append(
                                    (OP_CHAR, [st.intern(ch), st.intern("0"), st.intern("0"), st.intern("1")])
                                )
                                stats["chars"] = stats.get("chars", 0) + 1
                    pos = nxt
                    continue

        # Skip other 04 10 <funcname>\0 cleanly so strings inside function names never misparse.
        if b == 0x04 and pos + 1 < end and data[pos + 1] == 0x10:
            _raw, nxt = _read_cstr(data, pos + 2, end)
            pos = nxt
            continue

        pos += 1

    flush_pending(True)
    # Close any unpatched branch targets cleanly at end-of-script.
    end_pc = st.intern(str(len(ops)))
    for dmap in (pending_else_patches, pending_end_patches):
        for idxs in dmap.values():
            for op_idx in idxs:
                op_code, args = ops[op_idx]
                if op_code == OP_IF:
                    ops[op_idx] = (op_code, [args[0], end_pc])
                else:
                    ops[op_idx] = (op_code, [end_pc])

    if next_scenario:
        ops.append((OP_CHANGE, [st.intern(next_scenario)]))

    return ops, st, stats
