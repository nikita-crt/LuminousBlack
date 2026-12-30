#!/usr/bin/env python3
"""Luminous Black Setup — GUI & CLI converter for Bible Black (PSP, Linux & Windows).

Converts the user's own legally obtained PC copy of Bible Black (ActiveSoft A98SYS:
BBLACK/A98SYS.PAK, A98FAST.PAK, STREAM.PAK, optional VOICE.PAK & VOICE2.PAK) into a
compact ~174 MB PSP/PC-ready data/ folder running on the Luminous Black engine.
Bundled ffmpeg (imageio-ffmpeg) handles audio conversion — zero Mono required!
Zero copyrighted game assets are included, bundled, or uploaded.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing
import os
import shutil
import ssl
import string
import struct
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from setup_base import (
    detect_psp_roots as _core_detect_psp_roots,
    enable_windows_dpi_awareness as _core_enable_dpi,
    is_psp_root as _core_is_psp_root,
    launch_player_env as _core_player_env,
    load_launcher_config as _core_load_cfg,
    make_ssl_context as _core_make_ssl_context,
    parse_version as _core_parse_version,
    resolve_psp_game_dir as _core_resolve_psp_game_dir,
    save_launcher_config as _core_save_cfg,
    ui_fonts as _core_ui_fonts,
)
from typing import Callable, Optional
from urllib.request import Request, urlopen

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

APP_VERSION = "0.1.29"
GITHUB_REPO = "nikita-crt/LuminousBlack"
RELEASES_API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
RELEASES_PAGE_URL = f"https://github.com/{GITHUB_REPO}/releases"
GAME_FOLDER_NAME = "LuminousBlack"


def _make_ssl_context() -> ssl.SSLContext:
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def _parse_version(tag: str) -> tuple[int, ...]:
    nums = []
    for part in tag.lstrip("vV").split("."):
        try:
            nums.append(int(part))
        except ValueError:
            break
    return tuple(nums) or (0,)


def check_latest_release(timeout: float = 8.0) -> Optional[dict]:
    req = Request(RELEASES_API_URL, headers={"User-Agent": f"LuminousBlackSetup/{APP_VERSION}"})
    with urlopen(req, timeout=timeout, context=_make_ssl_context()) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _download_asset(url: str, dst: Path, user_agent: str, progress_cb: Optional[Callable[[float, str], None]] = None) -> None:
    req = Request(url, headers={"User-Agent": user_agent})
    tmp = dst.with_name(dst.name + ".new")
    try:
        with urlopen(req, timeout=60.0, context=_make_ssl_context()) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            with tmp.open("wb") as out:
                while True:
                    chunk = resp.read(256 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
                    done += len(chunk)
                    if progress_cb is not None and total > 0:
                        progress_cb(min(1.0, done / total), f"Downloading update ({done / 1048576:.1f} / {total / 1048576:.1f} MB)...")
        if os.name != "nt":
            os.chmod(tmp, 0o755)
        os.replace(tmp, dst)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except Exception:
            pass
        raise


def resource_dir() -> Path:
    if hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


def app_dir() -> Path:
    env_dir = os.environ.get("LUMINOUS_BLACK_APP_DIR")
    if env_dir:
        return Path(env_dir)
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def find_ffmpeg() -> Optional[str]:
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
    return None


def find_player_binary() -> Optional[Path]:
    exe = "LuminousBlack.exe" if os.name == "nt" else "LuminousBlack"
    for cand in (
        app_dir() / "pc_bin" / exe,
        app_dir() / exe,
        Path(__file__).resolve().parent.parent / "build" / exe,
    ):
        if cand.is_file():
            return cand
    return None


def _bblack_dir(game_dir: Path) -> Path:
    if (game_dir / "BBLACK").is_dir():
        return game_dir / "BBLACK"
    for name in ("bblack", "BBlack"):
        if (game_dir / name).is_dir():
            return game_dir / name
    return game_dir


def _find_case_insensitive(directory: Path, target_name: str) -> Optional[Path]:
    if not directory.is_dir():
        return None
    direct = directory / target_name
    if direct.is_file():
        return direct
    low = target_name.lower()
    for p in directory.iterdir():
        if p.is_file() and p.name.lower() == low:
            return p
    return None


def validate_game_dir(game_dir: Path) -> tuple[bool, list[str], dict[str, bool]]:
    base = _bblack_dir(game_dir)
    required = {
        "A98SYS.PAK": _find_case_insensitive(base, "A98SYS.PAK") is not None,
        "A98FAST.PAK": _find_case_insensitive(base, "A98FAST.PAK") is not None,
        "STREAM.PAK": _find_case_insensitive(base, "STREAM.PAK") is not None,
    }
    optional = {
        "VOICE.PAK": _find_case_insensitive(base, "VOICE.PAK") is not None,
        "VOICE2.PAK": _find_case_insensitive(base, "VOICE2.PAK") is not None,
    }
    missing = [k for k, ok in required.items() if not ok]
    return (len(missing) == 0), missing, {**required, **optional}


def _is_psp_root(path: Path) -> bool:
    return (path / "PSP").is_dir() and (
        (path / "PSP" / "GAME").is_dir()
        or (path / "MEMSTICK.IND").is_file()
        or (path / "MSTK_PRO.IND").is_file()
    )


def detect_psp_roots() -> list[Path]:
    return _core_detect_psp_roots()


def resolve_install_target(raw_path: Path) -> tuple[Path, bool]:
    # Never confuse a PSP drive whose label happens to be "PSP" with the inner PSP/ folder!
    if _is_psp_root(raw_path):
        return raw_path / "PSP" / "GAME" / GAME_FOLDER_NAME, True
    if raw_path.name.upper() == "GAME" and _is_psp_root(raw_path.parent):
        return raw_path.parent / "PSP" / "GAME" / GAME_FOLDER_NAME, True
    if raw_path.parent.name.upper() == "GAME" and _is_psp_root(raw_path.parent.parent):
        return raw_path.parent.parent / "PSP" / "GAME" / raw_path.name, True
    if raw_path.name.upper() == "PSP" and (raw_path / "GAME").is_dir():
        return raw_path / "GAME" / GAME_FOLDER_NAME, True
    if raw_path.name.upper() == "GAME" and raw_path.parent.name.upper() == "PSP":
        return raw_path / GAME_FOLDER_NAME, True
    is_psp = any(p.name.upper() == "PSP" for p in raw_path.parents)
    return raw_path, is_psp


def _count_files(directory: Path, exts: tuple[str, ...]) -> int:
    if not directory.is_dir():
        return 0
    return sum(1 for p in directory.iterdir() if p.is_file() and p.suffix.lower() in exts)


def _read_lrpk_count(pak_path: Path) -> Optional[int]:
    if not pak_path.is_file():
        return None
    try:
        with pak_path.open("rb") as f:
            hdr = f.read(24)
        if len(hdr) < 24 or hdr[:4] != b"LRPK":
            return None
        return struct.unpack_from("<I", hdr, 8)[0]
    except Exception:
        return None


def diagnose_install(target_dir: Path) -> list[tuple[str, str, str]]:
    data_dir = target_dir / "data"
    checks: list[tuple[str, str, str]] = []
    eboot = target_dir / "EBOOT.PBP"
    checks.append(("OK" if eboot.is_file() else "MISS", "EBOOT.PBP (PSP)",
                   f"Found ({eboot.stat().st_size / 1048576:.1f} MB)" if eboot.is_file() else "Not found (optional for PC play)"))
    sc_n = _count_files(data_dir / "scripts", (".lrvn",))
    checks.append(("OK" if sc_n >= 11 else "WARN", "Story scripts", f"{sc_n} / 11 compiled .lrvn scenes"))
    bg_n = _count_files(data_dir / "bg", (".png",))
    checks.append(("OK" if bg_n >= 600 else "WARN", "Backgrounds & CGs", f"{bg_n} images in data/bg/"))
    bgm_n = _count_files(data_dir / "bgm", (".ogg",))
    se_n = _count_files(data_dir / "se", (".ogg",))
    checks.append(("OK" if bgm_n >= 20 and se_n >= 20 else "WARN", "BGM & SFX audio", f"{bgm_n} music tracks · {se_n} SFX"))
    vc = _read_lrpk_count(data_dir / "voice.pak")
    checks.append(("OK" if (vc and vc >= 7000) else "WARN", "Voices (voice.pak)",
                   f"{vc:,} lines packed" if vc else "Not installed (optional)"))
    return checks


def run_conversion(
    game_dir: Path,
    out_dir: Path,
    include_voices: bool,
    log: Callable[[str], None],
    progress: Callable[[float, str], None],
) -> Path:
    ok, missing, info = validate_game_dir(game_dir)
    if not ok:
        raise FileNotFoundError("Missing required files: " + ", ".join(missing))
    if not find_ffmpeg():
        raise FileNotFoundError("ffmpeg not found (install ffmpeg or imageio-ffmpeg).")

    base = _bblack_dir(game_dir)
    target, is_psp = resolve_install_target(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    log(f"Target folder: {target} ({'PSP layout' if is_psp else 'PC layout'})")

    import a98_extract
    import build_black_data as bbd

    stage_root = Path(tempfile.mkdtemp(prefix="luminous_black_")) if is_psp else target
    try:
        data_out = stage_root / "data" if is_psp else target / "data"
        tmp = stage_root / "_tmp_black"
        data_out.mkdir(parents=True, exist_ok=True)
        tmp.mkdir(parents=True, exist_ok=True)
        workers = max(2, os.cpu_count() or 4)

        sys_path = _find_case_insensitive(base, "A98SYS.PAK")
        stream_path = _find_case_insensitive(base, "STREAM.PAK")
        assert sys_path and stream_path

        progress(0.06, "Loading A98SYS.PAK...")
        sys_pak = a98_extract.read_all(sys_path)
        ref_bgs, ref_voices = bbd.scan_refs(sys_pak)
        log(f"Loaded A98SYS.PAK ({len(sys_pak)} entries, {len(ref_bgs)} referenced BGs, {len(ref_voices)} voice cues).")

        progress(0.16, "Decoding .EDT/.ED8 images -> data/bg/ (480x272 PNG)...")
        n_bg, valid_bgs = bbd.build_images(sys_pak, ref_bgs, data_out / "bg", workers)
        log(f"Ready: {n_bg} decoded images ({len(valid_bgs)} incl. black/white).")

        progress(0.38, "Converting STREAM.PAK music -> data/bgm/*.ogg...")
        n_bgm, valid_bgms = bbd.build_bgm(stream_path, data_out / "bgm", tmp, workers)
        log(f"Ready: {n_bgm} BGM tracks.")

        progress(0.50, "Converting A98SYS.PAK SFX -> data/se/*.ogg...")
        n_se, valid_ses = bbd.build_se(sys_pak, data_out / "se", tmp, workers)
        log(f"Ready: {n_se} sound effects.")

        valid_voices: set[str] = set()
        has_voice_paks = info.get("VOICE.PAK") or info.get("VOICE2.PAK")
        if include_voices and has_voice_paks:
            existing_pak = target / "data" / "voice.pak"
            existing_cnt = _read_lrpk_count(existing_pak)
            if existing_cnt and existing_cnt >= 7000:
                log(f"Reusing existing voice.pak ({existing_cnt:,} voice lines) — skipping re-encode.")
                progress(0.82, f"Reusing existing voice.pak ({existing_cnt:,} lines)...")
                valid_voices = set(ref_voices)
            else:
                cpu_n = os.cpu_count() or 4
                v_workers = min(4, max(2, cpu_n - 1)) if os.name == "nt" else max(2, cpu_n)
                progress(0.60, "Transcoding VOICE.PAK + VOICE2.PAK -> voice.pak (~7,564 lines)...")
                n_v, valid_voices = bbd.build_voices(
                    base, data_out / "voice.pak", tmp, ref_voices, v_workers,
                    progress_cb=lambda d, t: progress(0.60 + 0.23 * (d / max(1, t)), f"Transcoding voices ({d:,} / {t:,})..."),
                )
                vp_mb = (data_out / "voice.pak").stat().st_size / 1048576
                log(f"Packed {n_v:,} voice lines into voice.pak ({vp_mb:.1f} MB).")
        elif include_voices:
            log("Note: VOICE.PAK / VOICE2.PAK not found — skipping voices.")

        progress(0.84, "Compiling 01.HGO..11.HGO scripts...")
        totals = bbd.build_scripts(sys_pak, data_out / "scripts", valid_bgs, valid_ses, valid_bgms, valid_voices)
        log(f"Compiled {totals['scenarios']} scenes ({totals['lines']:,} lines, {totals['voices']:,} voiced, {totals['choices']} choices).")

        shutil.rmtree(tmp, ignore_errors=True)

        if is_psp:
            progress(0.92, "Copying data/ to PSP (sequential)...")
            dest_data = target / "data"
            for item in sorted(data_out.rglob("*")):
                rel = item.relative_to(data_out)
                dst = dest_data / rel
                if item.is_dir():
                    dst.mkdir(parents=True, exist_ok=True)
                else:
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(item, dst)

        player = find_player_binary()
        if player and not is_psp:
            dst_player = target / player.name
            if dst_player.resolve() != player.resolve():
                shutil.copy2(player, dst_player)
                if os.name == "nt":
                    for dll in player.parent.glob("*.dll"):
                        shutil.copy2(dll, target / dll.name)
            log(f"Copied PC player: {dst_player.name}")

        eboot = app_dir() / "EBOOT.PBP"
        if is_psp and eboot.is_file():
            shutil.copy2(eboot, target / "EBOOT.PBP")
            log("Installed EBOOT.PBP")

        progress(1.0, "Done!")
        return target
    finally:
        if is_psp:
            shutil.rmtree(stage_root, ignore_errors=True)


def open_folder(path: Path) -> None:
    if os.name == "nt":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def launch_gui() -> int:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    # Obsidian Gold (Bible Black) palette
    BG = "#0E0B08"
    PANEL = "#1A1510"
    HEADER = "#3B2B14"
    HEADER_BTN = "#543D1C"
    TEXT = "#F6ECDC"
    MUTED = "#CBB896"
    MINT = "#8FD8A8"
    ACCENT = "#C8963A"

    _core_enable_dpi()
    UI_FONT, MONO_FONT = _core_ui_fonts()
    _cfg = _core_load_cfg(GAME_FOLDER_NAME)
    root = tk.Tk()
    root.title(f"Luminous Black Setup v{APP_VERSION} — Bible Black PSP & PC")
    root.geometry("690x560")
    root.minsize(640, 520)
    root.configure(bg=BG)

    header = tk.Frame(root, bg=HEADER, height=74)
    header.pack(fill="x")
    header.pack_propagate(False)

    logo_img = None
    logo_path = resource_dir() / "logo_120.png"
    if not logo_path.is_file():
        logo_path = resource_dir() / "assets" / "logo_120.png"
    if logo_path.is_file():
        try:
            from PIL import Image, ImageTk
            im = Image.open(logo_path).convert("RGBA").resize((56, 56), Image.Resampling.LANCZOS)
            logo_img = ImageTk.PhotoImage(im)
            root.iconphoto(True, logo_img)
            root._icon_ref = logo_img  # type: ignore[attr-defined]
            tk.Label(header, image=logo_img, bg=HEADER).pack(side="left", padx=(14, 10), pady=8)
        except Exception:
            pass

    title_box = tk.Frame(header, bg=HEADER)
    title_box.pack(side="left", fill="y", pady=12)
    tk.Label(title_box, text=f"Luminous Black Setup  v{APP_VERSION}",
             font=(UI_FONT, 16, "bold"), fg="#FFFFFF", bg=HEADER).pack(anchor="w")
    tk.Label(title_box, text="Bible Black (ActiveSoft A98SYS)  ·  PSP, PPSSPP, Linux & Windows",
             font=(UI_FONT, 9), fg="#F0DCAC", bg=HEADER).pack(anchor="w")

    upd_btn = tk.Button(header, text="Update Launcher", relief="flat", bg=HEADER_BTN, fg="#FFFFFF",
                        activebackground="#6B4F25", activeforeground="#FFFFFF", padx=12, pady=5)
    upd_btn.pack(side="right", padx=14)

    body = tk.Frame(root, bg=BG, padx=20, pady=14)
    body.pack(fill="both", expand=True)

    game_var = tk.StringVar(value=str(_cfg.get("game_dir") or ""))
    out_var = tk.StringVar(value=str(_cfg.get("out_dir") or ""))
    voices_var = tk.BooleanVar(value=True)
    ffmpeg_ok = find_ffmpeg() is not None
    status_var = tk.StringVar(
        value="Select your Bible Black PC folder (BBLACK/ with A98SYS.PAK, A98FAST.PAK, STREAM.PAK)."
        + ("" if ffmpeg_ok else "  [!] ffmpeg missing")
    )
    game_msg_var = tk.StringVar(value="")
    out_msg_var = tk.StringVar(value="")

    tk.Label(body, text="1. PC Game Folder (where BBLACK/*.PAK live)",
             font=(UI_FONT, 10, "bold"), fg=TEXT, bg=BG).pack(anchor="w")
    r1 = tk.Frame(body, bg=BG)
    r1.pack(fill="x", pady=(3, 1))
    tk.Entry(r1, textvariable=game_var, font=(UI_FONT, 10), bg=PANEL, fg=TEXT,
             insertbackground=TEXT, relief="solid", bd=1).pack(side="left", fill="x", expand=True, ipady=3)
    tk.Button(r1, text="Browse...", width=10, bg=PANEL, fg=TEXT, activebackground=HEADER, activeforeground=TEXT,
              command=lambda: _pick_game()).pack(side="left", padx=(8, 0))
    tk.Label(body, textvariable=game_msg_var, font=(UI_FONT, 9), fg=MINT, bg=BG).pack(anchor="w", pady=(0, 8))

    tk.Label(body, text="2. Output Folder (auto-routes PSP drives into PSP/GAME/LuminousBlack)",
             font=(UI_FONT, 10, "bold"), fg=TEXT, bg=BG).pack(anchor="w")
    r2 = tk.Frame(body, bg=BG)
    r2.pack(fill="x", pady=(3, 1))
    tk.Entry(r2, textvariable=out_var, font=(UI_FONT, 10), bg=PANEL, fg=TEXT,
             insertbackground=TEXT, relief="solid", bd=1).pack(side="left", fill="x", expand=True, ipady=3)
    tk.Button(r2, text="Detect PSP", bg="#2E6B47", fg="#FFFFFF", relief="flat", padx=10,
              command=lambda: _detect_psp()).pack(side="left", padx=(8, 0))
    tk.Button(r2, text="Browse...", width=10, bg=PANEL, fg=TEXT, activebackground=HEADER, activeforeground=TEXT,
              command=lambda: _pick_out()).pack(side="left", padx=(6, 0))
    tk.Label(body, textvariable=out_msg_var, font=(UI_FONT, 9), fg=MINT, bg=BG).pack(anchor="w", pady=(0, 8))

    tk.Checkbutton(body, text="Include full voice acting (VOICE.PAK + VOICE2.PAK → voice.pak, ~122 MB)",
                   variable=voices_var, bg=BG, fg=TEXT, selectcolor=PANEL, activebackground=BG, activeforeground=TEXT,
                   font=(UI_FONT, 9)).pack(anchor="w", pady=(0, 8))

    bar = ttk.Progressbar(body, mode="determinate", maximum=100)
    bar.pack(fill="x", pady=(0, 4))
    tk.Label(body, textvariable=status_var, font=(UI_FONT, 9), fg=MUTED, bg=BG).pack(anchor="w")

    log_box = tk.Text(body, height=8, font=(MONO_FONT, 9), bg=PANEL, fg=TEXT, relief="solid", bd=1)
    log_box.pack(fill="both", expand=True, pady=(6, 10))

    def log(msg: str) -> None:
        root.after(0, lambda: (log_box.insert("end", msg + "\n"), log_box.see("end")))

    def set_progress(frac: float, msg: str) -> None:
        root.after(0, lambda: (bar.configure(value=int(frac * 100)), status_var.set(msg)))

    def _update_game_msg(*_):
        raw = game_var.get().strip()
        if not raw:
            game_msg_var.set("")
            return
        ok, missing, info = validate_game_dir(Path(raw))
        if ok:
            extras = [k for k in ("VOICE.PAK", "VOICE2.PAK") if info.get(k)]
            extra_txt = (" + " + ", ".join(extras) + "!") if extras else " (no voice paks)"
            game_msg_var.set(f"All required .PAK archives found{extra_txt}")
        else:
            game_msg_var.set("Missing: " + ", ".join(missing))

    def _update_out_msg(*_):
        raw = out_var.get().strip()
        if not raw:
            out_msg_var.set("")
            return
        target, is_psp = resolve_install_target(Path(raw))
        out_msg_var.set(f"{'PSP' if is_psp else 'PC'} target → {target}")

    game_var.trace_add("write", _update_game_msg)
    out_var.trace_add("write", _update_out_msg)

    def _pick_game():
        d = filedialog.askdirectory(title="Select Bible Black PC Game Folder (or BBLACK/)")
        if d:
            game_var.set(d)
            _cfg["game_dir"] = d
            _core_save_cfg(GAME_FOLDER_NAME, _cfg)

    def _pick_out():
        d = filedialog.askdirectory(title="Select Output Folder or PSP Drive")
        if d:
            out_var.set(d)
            _cfg["out_dir"] = d
            _core_save_cfg(GAME_FOLDER_NAME, _cfg)

    def _detect_psp():
        roots = detect_psp_roots()
        if not roots:
            messagebox.showinfo("Luminous Black", "No PSP drive detected. Connect your PSP in USB Mode and try again.")
            return
        target = roots[0] / "PSP" / "GAME" / GAME_FOLDER_NAME
        out_var.set(str(target))
        log(f"PSP detected at {roots[0]} → {target}")

    def _show_check():
        raw = out_var.get().strip()
        if not raw:
            messagebox.showwarning("Luminous Black", "Select an Output / PSP folder first.")
            return
        target, _ = resolve_install_target(Path(raw))
        checks = diagnose_install(target)
        win = tk.Toplevel(root)
        win.title("Luminous Black — Check Install")
        win.geometry("560x350")
        win.configure(bg=BG)
        tk.Label(win, text=f"Target: {target}", font=(UI_FONT, 9, "bold"), fg=TEXT, bg=BG).pack(anchor="w", padx=16, pady=(12, 8))
        for status, title, detail in checks:
            row = tk.Frame(win, bg=PANEL, bd=1, relief="solid")
            row.pack(fill="x", padx=16, pady=3)
            badge_bg = "#2E6B47" if status == "OK" else ("#B05C18" if status == "WARN" else "#9E2434")
            tk.Label(row, text=status, width=5, fg="#FFFFFF", bg=badge_bg, font=(UI_FONT, 9, "bold")).pack(side="left", fill="y")
            info_f = tk.Frame(row, bg=PANEL, padx=10, pady=6)
            info_f.pack(side="left", fill="x", expand=True)
            tk.Label(info_f, text=title, font=(UI_FONT, 10, "bold"), fg=TEXT, bg=PANEL).pack(anchor="w")
            tk.Label(info_f, text=detail, font=(UI_FONT, 9), fg=MUTED, bg=PANEL).pack(anchor="w")
        tk.Button(win, text="Close", command=win.destroy, bg=PANEL, fg=TEXT, padx=16, pady=4).pack(pady=12)

    def _on_check_updates():
        upd_btn.configure(state="disabled", text="Checking...")
        status_var.set("Checking GitHub Releases for launcher updates...")

        def _finish(btn_text: str, status_msg: Optional[str] = None):
            upd_btn.configure(state="normal", text=btn_text)
            if status_msg is not None:
                status_var.set(status_msg)

        def work():
            try:
                rel = check_latest_release() or {}
                tag = rel.get("tag_name", "")
                if not tag or _parse_version(tag) <= _parse_version(APP_VERSION):
                    root.after(0, lambda: _finish("Up to date!", f"Launcher is up to date (v{APP_VERSION})."))
                    return

                assets = {a.get("name", ""): a.get("browser_download_url", "") for a in (rel.get("assets") or [])}
                html_url = rel.get("html_url") or RELEASES_PAGE_URL
                appimage_path = os.environ.get("APPIMAGE")

                # Case 1: Running as Linux AppImage — download & swap in place.
                if appimage_path:
                    want_name = f"{GAME_FOLDER_NAME}Setup-x86_64.AppImage"
                    dl_url = assets.get(want_name) or next((u for n, u in assets.items() if n.endswith(".AppImage") and u), "")
                    if dl_url:
                        def _ask_and_dl_linux():
                            if not messagebox.askyesno(
                                "Update Launcher",
                                f"{GAME_FOLDER_NAME} Setup {tag} is available (you have v{APP_VERSION}).\n\nDownload and update now?",
                            ):
                                _finish("Update Launcher", f"Update {tag} skipped.")
                                return
                            def dl_work():
                                try:
                                    _download_asset(
                                        dl_url,
                                        Path(appimage_path),
                                        f"{GAME_FOLDER_NAME}Setup/{APP_VERSION}",
                                        lambda p, m: set_progress(p, m),
                                    )
                                    log(f"Updated launcher AppImage to {tag}: {appimage_path}")
                                    root.after(0, lambda: (
                                        _finish(f"Updated {tag}", f"Updated to {tag}! Close and reopen launcher."),
                                        messagebox.showinfo(
                                            "Update Complete",
                                            f"Updated to {tag}!\nClose and reopen the launcher to use the new version.",
                                        ),
                                    ))
                                except Exception as exc:
                                    log(f"ERROR updating launcher: {exc}")
                                    root.after(0, lambda err=str(exc): (
                                        _finish("Update Launcher", f"Update failed: {err}"),
                                        messagebox.showerror("Update Failed", err),
                                    ))
                            threading.Thread(target=dl_work, daemon=True).start()
                        root.after(0, _ask_and_dl_linux)
                        return

                # Case 2: Running as Windows frozen EXE — download *-Windows-and-PSP.zip, extract, swap via .bat, and relaunch.
                if getattr(sys, "frozen", False) and os.name == "nt":
                    want_zip = f"{GAME_FOLDER_NAME}-Windows-and-PSP.zip"
                    dl_url = (
                        assets.get(want_zip)
                        or next((u for n, u in assets.items() if "windows" in n.lower() and n.lower().endswith(".zip") and u), "")
                        or assets.get(f"{GAME_FOLDER_NAME}Setup.exe")
                        or next((u for n, u in assets.items() if n.lower().endswith(".exe") and u), "")
                    )
                    if dl_url:
                        is_zip = dl_url.lower().endswith(".zip")
                        exe_path = Path(sys.executable).resolve()
                        tmp_new = exe_path.with_suffix(".exe.new")
                        def _ask_and_dl_win():
                            if not messagebox.askyesno(
                                "Update Launcher",
                                f"{GAME_FOLDER_NAME} Setup {tag} is available (you have v{APP_VERSION}).\n\nDownload, replace, and relaunch automatically?",
                            ):
                                _finish("Update Launcher", f"Update {tag} skipped.")
                                return
                            def dl_work():
                                upd_dir = None
                                try:
                                    import zipfile
                                    if is_zip:
                                        upd_dir = Path(tempfile.mkdtemp(prefix="luminous_upd_"))
                                        zpath = upd_dir / "update.zip"
                                        _download_asset(
                                            dl_url,
                                            zpath,
                                            f"{GAME_FOLDER_NAME}Setup/{APP_VERSION}",
                                            lambda p, m: set_progress(p, m),
                                        )
                                        set_progress(0.95, f"Extracting {tag}...")
                                        with zipfile.ZipFile(zpath, "r") as zf:
                                            zf.extractall(upd_dir / "ext")
                                        ext_root = upd_dir / "ext"
                                        found_exe = next(ext_root.rglob(f"{GAME_FOLDER_NAME}Setup.exe"), None)
                                        if found_exe is None:
                                            found_exe = next((p for p in ext_root.rglob("*Setup*.exe")), None)
                                        if found_exe is None:
                                            raise RuntimeError(f"{GAME_FOLDER_NAME}Setup.exe not found inside update zip.")
                                        shutil.copy2(found_exe, tmp_new)
                                        found_eboot = next(ext_root.rglob("EBOOT.PBP"), None)
                                        if found_eboot is not None:
                                            shutil.copy2(found_eboot, exe_path.parent / "EBOOT.PBP")
                                        shutil.rmtree(upd_dir, ignore_errors=True)
                                        upd_dir = None
                                    else:
                                        _download_asset(
                                            dl_url,
                                            tmp_new,
                                            f"{GAME_FOLDER_NAME}Setup/{APP_VERSION}",
                                            lambda p, m: set_progress(p, m),
                                        )
                                    bat = Path(tempfile.gettempdir()) / f"luminous_swap_{os.getpid()}.bat"
                                    bat.write_text(
                                        "@echo off\r\n"
                                        "setlocal\r\n"
                                        "timeout /t 2 /nobreak >nul\r\n"
                                        "set /a tries=0\r\n"
                                        ":retry\r\n"
                                        f'move /y "{tmp_new}" "{exe_path}" >nul 2>&1\r\n'
                                        "if errorlevel 1 (\r\n"
                                        "  set /a tries+=1\r\n"
                                        "  if %tries% lss 20 (\r\n"
                                        "    timeout /t 1 /nobreak >nul\r\n"
                                        "    goto retry\r\n"
                                        "  )\r\n"
                                        ")\r\n"
                                        f'start "" "{exe_path}"\r\n'
                                        'del "%~f0"\r\n',
                                        encoding="utf-8",
                                    )
                                    log(f"Downloaded {tag} — replacing and relaunching {exe_path.name}...")
                                    subprocess.Popen(["cmd", "/c", str(bat)], creationflags=0x08000000)
                                    root.after(150, root.destroy)
                                except Exception as exc:
                                    log(f"ERROR updating launcher: {exc}")
                                    if upd_dir is not None:
                                        shutil.rmtree(upd_dir, ignore_errors=True)
                                    try:
                                        if tmp_new.exists():
                                            tmp_new.unlink()
                                    except OSError:
                                        pass
                                    root.after(0, lambda err=str(exc): (
                                        _finish("Update Launcher", f"Update failed: {err}"),
                                        messagebox.showerror("Update Failed", err),
                                    ))
                            threading.Thread(target=dl_work, daemon=True).start()
                        root.after(0, _ask_and_dl_win)
                        return

                # Case 3: Running from source — open GitHub release page.
                def _open_rel():
                    import webbrowser
                    if messagebox.askyesno(
                        "Update Available",
                        f"{GAME_FOLDER_NAME} Setup {tag} is available (you have v{APP_VERSION}).\n\nOpen release page?",
                    ):
                        webbrowser.open(html_url)
                    _finish("Update Launcher", f"Update {tag} available on GitHub.")
                root.after(0, _open_rel)
            except Exception as e:
                root.after(0, lambda err=str(e): (
                    _finish("Update Launcher", f"Update check failed: {err}"),
                    messagebox.showerror("Update Check", err),
                ))

        threading.Thread(target=work, daemon=True).start()

    upd_btn.configure(command=_on_check_updates)

    btns = tk.Frame(body, bg=BG)
    btns.pack(fill="x")
    go_btn = tk.Button(btns, text="Convert & Prepare", bg=ACCENT, fg="#140F08", relief="flat",
                       activebackground="#E0AE4E", activeforeground="#140F08",
                       font=(UI_FONT, 10, "bold"), padx=16, pady=7)
    go_btn.pack(side="left")
    tk.Button(btns, text="Check Install", bg=PANEL, fg=TEXT, padx=12, pady=7, command=_show_check).pack(side="left", padx=(8, 0))

    def _fix_sprites():
        gp = game_var.get().strip()
        op = out_var.get().strip()
        if not gp or not op:
            messagebox.showwarning("Luminous Black", "Please choose both a PC game folder and an output / PSP folder.")
            return
        go_btn.configure(state="disabled")
        fix_btn.configure(state="disabled")

        def work():
            try:
                gdir = Path(gp)
                if not (gdir / "A98SYS.PAK").is_file() and (gdir / "BBLACK" / "A98SYS.PAK").is_file():
                    gdir = gdir / "BBLACK"
                target, _is_psp = resolve_install_target(Path(op))
                data_dir = target / "data"
                data_dir.mkdir(parents=True, exist_ok=True)
                sys_dir = str(Path(__file__).resolve().parent)
                if sys_dir not in sys.path:
                    sys.path.insert(0, sys_dir)
                import a98_extract
                import hgo_compile
                import build_black_data

                set_progress(0.15, "Reading A98SYS.PAK...")
                log("Reading A98SYS.PAK for K*.EDT sprites & PIC.HGO mapping...")
                sys_pak = a98_extract.read_all(gdir / "A98SYS.PAK")
                _ref_bgs, ref_voices = build_black_data.scan_refs(sys_pak)
                pic_raw = sys_pak.get("PIC.HGO") or sys_pak.get("pic.hgo") or b""
                pic_map = hgo_compile.parse_pic_map(pic_raw) if pic_raw else {}

                set_progress(0.45, "Extracting 93 character sprites -> data/char/...")
                n_ch, valid_chars = build_black_data.build_chars(sys_pak, data_dir / "char", 4)
                log(f"Extracted {n_ch} character sprites -> {data_dir / 'char'}")

                valid_bgs = {p.stem.lower() for p in (data_dir / "bg").glob("*.png")} if (data_dir / "bg").is_dir() else set()
                valid_bgms = {p.stem.lower() for p in (data_dir / "bgm").glob("*.ogg")} if (data_dir / "bgm").is_dir() else set()
                valid_ses = {p.stem.lower() for p in (data_dir / "se").glob("*.ogg")} if (data_dir / "se").is_dir() else set()

                set_progress(0.80, "Recompiling bb01..bb11.lrvn with OP_CHAR...")
                totals = build_black_data.build_scripts(
                    sys_pak, data_dir / "scripts", valid_bgs, valid_ses, valid_bgms, ref_voices, valid_chars, pic_map
                )
                log(f"Recompiled scripts: {totals}")
                set_progress(1.0, f"Done! {n_ch} sprites + {totals.get('chars', 0)} OP_CHAR cues ready.")
                root.after(0, lambda: messagebox.showinfo(
                    "Luminous Black",
                    f"Fixed sprites & scripts in:\n{data_dir}\n\nSprites: {n_ch}\nCharacter cues: {totals.get('chars', 0)}",
                ))
            except Exception as e:
                log(f"ERROR: {e}")
                root.after(0, lambda err=str(e): (status_var.set(f"Error: {err}"), messagebox.showerror("Error", err)))
            finally:
                root.after(0, lambda: (go_btn.configure(state="normal"), fix_btn.configure(state="normal")))

        threading.Thread(target=work, daemon=True).start()

    fix_btn = tk.Button(btns, text="Fix Sprites", bg="#8A5A28", fg="#FFFFFF", relief="flat",
                        padx=12, pady=7, command=_fix_sprites)
    fix_btn.pack(side="left", padx=(8, 0))
    tk.Button(btns, text="Open Folder", bg=PANEL, fg=TEXT, padx=12, pady=7,
              command=lambda: out_var.get().strip() and open_folder(resolve_install_target(Path(out_var.get().strip()))[0])).pack(side="right")

    def _play_pc():
        raw = out_var.get().strip()
        if not raw:
            return
        target, _ = resolve_install_target(Path(raw))
        exe = target / ("LuminousBlack.exe" if os.name == "nt" else "LuminousBlack")
        if not exe.is_file():
            exe = find_player_binary() or exe
        if not (target / "data" / "scripts").is_dir():
            messagebox.showwarning(GAME_FOLDER_NAME, f"No converted data/scripts found in:\n{target}\n\nRun Convert & Prepare first.")
            return
        if exe.is_file():
            subprocess.Popen([str(exe)], cwd=str(target), env=_core_player_env(exe, app_dir()))
        else:
            messagebox.showwarning("Luminous Black", f"Player binary not found in {target}")

    tk.Button(btns, text="Play on PC", bg="#2E6B47", fg="#FFFFFF", relief="flat",
              padx=12, pady=7, command=_play_pc).pack(side="right", padx=(0, 8))

    def _start():
        gp = game_var.get().strip()
        op = out_var.get().strip()
        if not gp or not op:
            messagebox.showwarning("Luminous Black", "Please choose both a PC game folder and an output folder.")
            return
        go_btn.configure(state="disabled")

        def work():
            try:
                target = run_conversion(Path(gp), Path(op), voices_var.get(), log, set_progress)
                root.after(0, lambda: messagebox.showinfo("Luminous Black", f"Done! Ready in:\n{target}"))
            except Exception as e:
                log(f"ERROR: {e}")
                root.after(0, lambda err=str(e): (status_var.set(f"Error: {err}"), messagebox.showerror("Error", err)))
            finally:
                root.after(0, lambda: go_btn.configure(state="normal"))

        threading.Thread(target=work, daemon=True).start()

    go_btn.configure(command=_start)

    tk.Label(root, text="No game files are included or uploaded  ·  Luminous Black is open-source (MIT)",
             font=(UI_FONT, 8), fg=MUTED, bg=BG).pack(pady=(0, 8))

    root.mainloop()
    return 0


def main() -> int:
    multiprocessing.freeze_support()
    parser = argparse.ArgumentParser(description="Luminous Black GUI/CLI Setup Tool (Bible Black)")
    parser.add_argument("--version", action="version", version=f"{GAME_FOLDER_NAME} Setup {APP_VERSION}")
    parser.add_argument("--game-dir", type=Path, help="Path to Bible Black PC folder (or BBLACK/)")
    parser.add_argument("--out", type=Path, help="Output folder or PSP drive")
    parser.add_argument("--no-voices", action="store_true", help="Skip voice.pak conversion")
    args = parser.parse_args()
    if args.game_dir and args.out:
        run_conversion(args.game_dir, args.out, not args.no_voices, print,
                       lambda f, m: print(f"[{int(f*100):3d}%] {m}"))
        return 0
    return launch_gui()


if __name__ == "__main__":
    raise SystemExit(main())
