#!/usr/bin/env python3
"""Build a complete PSP/PC-ready data/ pack for Bible Black (ActiveSoft A98SYS) (MIT License).

100% pure Python + Pillow + ffmpeg + pack_pak.py (ZERO Mono, ZERO EXE/DLL inspection):
  1. A98SYS.PAK (01..11.HGO) -> scripts/bb01..bb11.lrvn + scripts/order.txt
  2. A98SYS.PAK (.EDT / .ED8) -> bg/*.png (480x272 cover-crop) + white.png + black.png
  3. STREAM.PAK (BGM*.WAV)    -> bgm/*.ogg (Ogg Vorbis)
  4. A98SYS.PAK (*.WAV)       -> se/*.ogg (Ogg Vorbis)
  5. VOICE.PAK + VOICE2.PAK   -> voice.pak (LRPK v1 mono 22050Hz Ogg Vorbis)

Usage:
    python3 tools/build_black_data.py \
        --game-dir "/mnt/BIG_GAMES/Bible-Black-The-Game_Win_EN-JA_ISO-Version/BBLACK" \
        --work "/mnt/BIG_GAMES/YosugaNoSoraPSP-work/bible_black"
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List, Set, Tuple

from PIL import Image

TOOLS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS_DIR))
import a98_extract
import edt_decode
import hgo_compile
import pack_pak

PSP_W, PSP_H = 480, 272


def resize_bg(img: Image.Image) -> Image.Image:
    rgb = img.convert("RGB")
    sw, sh = rgb.size
    if sh > sw * 1.1:
        # Tall scroll art like OP01.EDT (640x960): take centered 4:3/16:9 crop.
        scale = PSP_W / sw
        nw, nh = PSP_W, max(PSP_H, round(sh * scale))
        resized = rgb.resize((nw, nh), Image.Resampling.LANCZOS)
        top = max(0, (nh - PSP_H) // 2)
        return resized.crop((0, top, PSP_W, top + PSP_H))
    scale = max(PSP_W / sw, PSP_H / sh)
    nw, nh = max(PSP_W, round(sw * scale)), max(PSP_H, round(sh * scale))
    resized = rgb.resize((nw, nh), Image.Resampling.LANCZOS)
    left = (nw - PSP_W) // 2
    top = (nh - PSP_H) // 2
    return resized.crop((left, top, left + PSP_W, top + PSP_H))


def _decode_one_bg(args: Tuple[str, bytes, str]) -> str:
    stem, raw, dst_str = args
    dst = Path(dst_str)
    if dst.exists() and dst.stat().st_size > 0:
        return stem
    _kind, im = edt_decode.decode_any(raw)
    resize_bg(im).save(dst, optimize=False)
    return stem


def find_ffmpeg() -> str:
    """Locate ffmpeg on PATH, or fall back to bundled imageio-ffmpeg."""
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        cand = imageio_ffmpeg.get_ffmpeg_exe()
        if cand and Path(cand).is_file():
            return cand
    except Exception:
        pass
    raise FileNotFoundError(
        "ffmpeg not found. Install ffmpeg or pip install imageio-ffmpeg."
    )


def _ffmpeg_to_ogg(src: Path, dst: Path, args_extra: List[str], ffmpeg_exe: str = "ffmpeg") -> bool:
    if dst.exists() and dst.stat().st_size > 0:
        return True
    cmd = [ffmpeg_exe, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src)]
    cmd += args_extra + [str(dst)]
    res = subprocess.run(cmd, check=False)
    return res.returncode == 0 and dst.exists() and dst.stat().st_size > 0


def build_images(sys_pak: Dict[str, bytes], ref_bgs: Set[str], bg_dir: Path, workers: int) -> Tuple[int, Set[str]]:
    bg_dir.mkdir(parents=True, exist_ok=True)
    # Create clean solid white & black cards.
    Image.new("RGB", (PSP_W, PSP_H), (255, 255, 255)).save(bg_dir / "white.png")
    Image.new("RGB", (PSP_W, PSP_H), (0, 0, 0)).save(bg_dir / "black.png")

    jobs: List[Tuple[str, bytes, str]] = []
    valid: Set[str] = {"white", "black"}

    # Decode every referenced EDT + all B/E/F/A/OP EDTs + DAY20..30 ED8s.
    for key, raw in sorted(sys_pak.items()):
        p = Path(key)
        stem = p.stem.lower()
        ext = p.suffix.lower()
        want = False
        if ext == ".edt" and (stem in ref_bgs or stem.startswith(("b", "e", "f", "a", "op"))):
            want = True
        elif ext == ".ed8" and stem.startswith("day"):
            want = True
        if want:
            jobs.append((stem, raw, str(bg_dir / f"{stem}.png")))

    done = 0
    errors = 0
    pool_cls = ThreadPoolExecutor if getattr(sys, "frozen", False) else ProcessPoolExecutor
    with pool_cls(max_workers=workers) as ex:
        futs = [ex.submit(_decode_one_bg, j) for j in jobs]
        for fut in as_completed(futs):
            try:
                valid.add(fut.result())
                done += 1
            except Exception as exc:
                errors += 1
                print(f"  [warn] image decode failed: {exc}", flush=True)
    if errors:
        print(f"  [warn] {errors} image(s) failed to decode", flush=True)
    return done, valid


def build_bgm(stream_pak_path: Path, bgm_dir: Path, tmp_dir: Path, workers: int) -> Tuple[int, Set[str]]:
    bgm_dir.mkdir(parents=True, exist_ok=True)
    tmp_bgm = tmp_dir / "bgm_wav"
    tmp_bgm.mkdir(parents=True, exist_ok=True)
    wavs = a98_extract.read_all(stream_pak_path, (".wav",))
    jobs: List[Tuple[str, Path, Path]] = []
    for key, raw in sorted(wavs.items()):
        stem = Path(key).stem.lower()
        src = tmp_bgm / f"{stem}.wav"
        src.write_bytes(raw)
        jobs.append((stem, src, bgm_dir / f"{stem}.ogg"))

    ffmpeg_exe = find_ffmpeg()
    valid: Set[str] = set()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {
            ex.submit(_ffmpeg_to_ogg, s, d, ["-vn", "-c:a", "libvorbis", "-q:a", "3"], ffmpeg_exe): stem
            for stem, s, d in jobs
        }
        for f in as_completed(futs):
            if f.result():
                valid.add(futs[f])
    shutil.rmtree(tmp_bgm, ignore_errors=True)
    return len(valid), valid


def build_se(sys_pak: Dict[str, bytes], se_dir: Path, tmp_dir: Path, workers: int) -> Tuple[int, Set[str]]:
    se_dir.mkdir(parents=True, exist_ok=True)
    tmp_se = tmp_dir / "se_wav"
    tmp_se.mkdir(parents=True, exist_ok=True)
    jobs: List[Tuple[str, Path, Path]] = []
    for key, raw in sorted(sys_pak.items()):
        if not key.lower().endswith(".wav"):
            continue
        stem = Path(key).stem.lower()
        src = tmp_se / f"{stem}.wav"
        src.write_bytes(raw)
        jobs.append((stem, src, se_dir / f"{stem}.ogg"))

    ffmpeg_exe = find_ffmpeg()
    valid: Set[str] = set()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {
            ex.submit(_ffmpeg_to_ogg, s, d, ["-vn", "-c:a", "libvorbis", "-q:a", "2"], ffmpeg_exe): stem
            for stem, s, d in jobs
        }
        for f in as_completed(futs):
            if f.result():
                valid.add(futs[f])
    shutil.rmtree(tmp_se, ignore_errors=True)
    return len(valid), valid


def build_voices(game_dir: Path, out_pak: Path, tmp_dir: Path, ref_voices: Set[str], workers: int) -> Tuple[int, Set[str]]:
    tmp_wav = tmp_dir / "voice_wav"
    tmp_ogg = tmp_dir / "voice_ogg"
    shutil.rmtree(tmp_wav, ignore_errors=True)
    shutil.rmtree(tmp_ogg, ignore_errors=True)
    tmp_wav.mkdir(parents=True, exist_ok=True)
    tmp_ogg.mkdir(parents=True, exist_ok=True)

    jobs: List[Tuple[str, Path, Path]] = []
    seen: Set[str] = set()
    for pak_name in ("VOICE.PAK", "VOICE2.PAK"):
        pak_path = game_dir / pak_name
        if not pak_path.is_file():
            continue
        entries = a98_extract.list_entries(pak_path)
        with pak_path.open("rb", buffering=4 * 1024 * 1024) as fp:
            for ent in entries:
                if not ent.name.lower().endswith(".wav"):
                    continue
                stem = Path(ent.name).stem.lower()
                if stem in seen:
                    continue
                if ref_voices and stem not in ref_voices:
                    continue
                seen.add(stem)
                fp.seek(ent.offset)
                raw = fp.read(ent.size)
                src = tmp_wav / f"{stem}.wav"
                src.write_bytes(raw)
                jobs.append((stem, src, tmp_ogg / f"{stem}.ogg"))

    ffmpeg_exe = find_ffmpeg()
    valid: Set[str] = set()
    total = len(jobs)
    done = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {
            ex.submit(
                _ffmpeg_to_ogg,
                s,
                d,
                ["-vn", "-ar", "22050", "-ac", "1", "-c:a", "libvorbis", "-q:a", "1"],
                ffmpeg_exe,
            ): stem
            for stem, s, d in jobs
        }
        for f in as_completed(futs):
            if f.result():
                valid.add(futs[f])
            done += 1
            if done % 1000 == 0 or done == total:
                print(f"      voices transcoded: {done:,} / {total:,} ({len(valid):,} ok)", flush=True)

    shutil.rmtree(tmp_wav, ignore_errors=True)
    pack_pak.pack_dir_to_pak(tmp_ogg, out_pak)
    shutil.rmtree(tmp_ogg, ignore_errors=True)
    return len(valid), valid


def scan_refs(sys_pak: Dict[str, bytes]) -> Tuple[Set[str], Set[str]]:
    ref_bgs: Set[str] = set()
    ref_voices: Set[str] = set()
    for i in range(1, 12):
        raw = sys_pak.get(f"{i:02d}.HGO")
        if not raw:
            continue
        for m in re.finditer(rb"\x20\x1d([A-Za-z0-9_.\-]{2,20})\x00", raw):
            ref_bgs.add(m.group(1).decode("ascii", errors="ignore").lower())
        for m in re.finditer(rb"\x13\x05([A-Za-z0-9_.\-]{2,20})\x00", raw):
            ref_voices.add(Path(m.group(1).decode("ascii", errors="ignore")).stem.lower())
    return ref_bgs, ref_voices


def build_scripts(
    sys_pak: Dict[str, bytes],
    out_scripts: Path,
    valid_bgs: Set[str],
    valid_ses: Set[str],
    valid_bgms: Set[str],
    valid_voices: Set[str],
) -> Dict[str, int]:
    out_scripts.mkdir(parents=True, exist_ok=True)
    order: List[str] = []
    totals = {"scenarios": 0, "lines": 0, "voices": 0, "bgs": 0, "bgm": 0, "se": 0, "choices": 0, "branches": 0}
    for i in range(1, 12):
        raw = sys_pak.get(f"{i:02d}.HGO")
        if not raw:
            continue
        sid = f"bb{i:02d}"
        nxt = f"bb{i + 1:02d}" if i < 11 else None
        ops, st, stats = hgo_compile.compile_hgo_script(
            i, raw, nxt, valid_bgs, valid_ses, valid_bgms, valid_voices
        )
        (out_scripts / f"{sid}.lrvn").write_bytes(hgo_compile.encode_lrvn(ops, st))
        order.append(sid)
        totals["scenarios"] += 1
        for k in ("lines", "voices", "bgs", "bgm", "se", "choices", "branches"):
            totals[k] += stats[k]
    (out_scripts / "order.txt").write_text("\n".join(order) + "\n", encoding="utf-8")
    return totals


def main() -> int:
    ap = argparse.ArgumentParser(description="Build Bible Black PSP/PC data pack for Luminous Black.")
    ap.add_argument("--game-dir", type=Path, required=True)
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--skip-voices", action="store_true")
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()

    t0 = time.time()
    g = args.game_dir
    out = args.work / "psp_data"
    tmp = args.work / "_tmp_black"
    out.mkdir(parents=True, exist_ok=True)
    tmp.mkdir(parents=True, exist_ok=True)

    print("[1/5] Loading A98SYS.PAK...")
    sys_pak = a98_extract.read_all(g / "A98SYS.PAK")
    ref_bgs, ref_voices = scan_refs(sys_pak)
    print(f"      {len(sys_pak)} entries; {len(ref_bgs)} referenced BGs/CGs, {len(ref_voices)} referenced voices.")

    print("[2/5] Decoding .EDT/.ED8 images -> bg/ (480x272 PNG)...")
    n_bg, valid_bgs = build_images(sys_pak, ref_bgs, out / "bg", args.workers)
    print(f"      {n_bg} images decoded ({len(valid_bgs)} total incl. black/white).")

    print("[3/5] Converting STREAM.PAK BGM -> bgm/*.ogg...")
    n_bgm, valid_bgms = build_bgm(g / "STREAM.PAK", out / "bgm", tmp, args.workers)
    print(f"      {n_bgm} BGM tracks ready.")

    print("[4/5] Converting A98SYS.PAK SFX -> se/*.ogg...")
    n_se, valid_ses = build_se(sys_pak, out / "se", tmp, args.workers)
    print(f"      {n_se} SFX ready.")

    valid_voices: Set[str] = set()
    if not args.skip_voices:
        print("[5/5] Transcoding VOICE.PAK + VOICE2.PAK -> voice.pak (LRPK v1)...")
        n_v, valid_voices = build_voices(g, out / "voice.pak", tmp, ref_voices, args.workers)
        vp_mb = (out / "voice.pak").stat().st_size / 1048576
        print(f"      {n_v:,} voice lines packed -> voice.pak ({vp_mb:.1f} MB).")
    else:
        print("[5/5] Skipping voices.")

    print("[+] Compiling 01.HGO..11.HGO -> scripts/bb01..bb11.lrvn...")
    totals = build_scripts(sys_pak, out / "scripts", valid_bgs, valid_ses, valid_bgms, valid_voices)
    print(f"      {totals}")

    shutil.rmtree(tmp, ignore_errors=True)
    print(f"DONE in {time.time() - t0:.1f}s -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
