"""Unit tests for the ActiveSoft HGO -> LRVN compiler."""

from __future__ import annotations

import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import hgo_compile


class TestHgoCompile(unittest.TestCase):
    def test_clean_text_normalizes_and_strips_dummy(self) -> None:
        self.assertEqual(hgo_compile.clean_text("ダミー".encode("cp932")), "")
        self.assertEqual(
            hgo_compile.clean_text("Hello\u2026\u3000\u201cworld\u201d\u2019s ok".encode("cp932")),
            'Hello... "world"\'s ok',
        )

    def test_decode_base255_addr(self) -> None:
        self.assertEqual(hgo_compile.decode_base255_addr(bytes([1, 1, 1, 1]), 100), 100)
        self.assertEqual(hgo_compile.decode_base255_addr(bytes([11, 1, 1, 1]), 100), 105)

    def test_parse_functions_table(self) -> None:
        entry1 = b"main".ljust(32, b"\x00") + struct.pack("<I", 0)
        entry2 = b"scene1".ljust(32, b"\x00") + struct.pack("<I", 12)
        data = struct.pack("<I", 2) + entry1 + entry2 + b"\x00" * 32
        code_base, funcs = hgo_compile.parse_functions(data)
        self.assertEqual(code_base, 4 + 2 * 36)
        self.assertEqual(funcs["main"], (code_base, code_base + 12))
        self.assertEqual(funcs["scene1"], (code_base + 12, len(data)))

    def test_encode_lrvn_roundtrip(self) -> None:
        st = hgo_compile.StrTab()
        ops = [
            (hgo_compile.OP_TEXT, [st.intern("Speaker"), st.intern("vo_001"), st.intern("Test line.")]),
            (hgo_compile.OP_CG, [st.intern("bg01")]),
        ]
        blob = hgo_compile.encode_lrvn(ops, st)
        magic, ver, op_count, _ = struct.unpack_from("<4sIII", blob, 0)
        self.assertEqual(magic, b"LRVN")
        self.assertEqual(ver, 1)
        self.assertEqual(op_count, 2)


if __name__ == "__main__":
    unittest.main()
