## v0.1.29

- **Much faster Windows 11 voice conversion (`tools/build_black_data.py`, `tools/setup_gui.py`):** batched `ffmpeg` transcoding (32 WAVs per invocation — ~32× fewer `ffmpeg.exe` process launches & Windows Defender scans), added `CREATE_NO_WINDOW` on Windows, gentler worker cap (`min(4, max(2, cpu_count - 1))`), live GUI progress (`Transcoding voices (d / t)...`), and automatic reuse of an existing valid `voice.pak` (`>= 7,000` lines).
- No script rebuild or `EBOOT.PBP` change required — this upgrade speeds up the Windows/Linux Setup installer.

---

## v0.1.28

- **99% fewer textbox draw calls (`src/vn_render.cpp`, `src/vn_engine.hpp`, `src/vn_engine.cpp`):** cached the protruding gold `SYS` hexagram medallion (`80×80`, 16 px GU-aligned, 25 KB) and crimson arcane watermark (`96×96`, 36 KB) into static textures — replacing ~325 `SDL_RenderDrawLine` + ~150 `cos`/`sin`/`sqrt` calls per frame with just **2 `SDL_RenderCopy` calls**, cleanly freed in `release_vram()` and `~VnEngine()`.
- **Deferred FX clocks & responsive transitions (`src/vn_engine.cpp`, `src/vn_vm.cpp`, `src/vn_render.cpp`):** defers `bg_fade`, `flash`, `camera`, `zoom`, `shake`, `char_fade`, `move_char`, and `trans_start` until the first rendered frame (`-1.f`/`-2.f`) so Memory Stick I/O never eats animations; pauses typewriter/Auto Mode during active transitions and lets Confirm (`X`) finish transitions immediately without skipping unread dialogue.
- **`SoftText` VRAM halving & `wrap_px` LRU cache (`src/soft_ui.hpp`, `src/soft_ui.cpp`):** renders pure-white glyph textures once and tints via hardware `SDL_SetTextureColorMod`/`AlphaMod` (cuts outlined/shadowed dialogue VRAM in half and stops fading alpha from thrashing cache), lowers PSP glyph cap to `48`, and caches the last 16 `wrap_px()` layouts to eliminate per-frame `TTF_SizeUTF8()` storms on 333 MHz MIPS.
- **Reduced Memory Stick FAT32 wear (`src/vn_vm.cpp`, `src/vn_render.cpp`):** raised periodic autosave interval from every `10` to every `25` lines (scenario transitions, choices, and pause/exit still save immediately).
- No script rebuild required — just update **`EBOOT.PBP`** (via Luminous Hub or GitHub Releases).
- Synced `kVersion` and `APP_VERSION` to **`0.1.28`**.

---

## v0.1.27

- **Instant memory-only Save/Load replay (`src/vn_engine.hpp`, `src/vn_saves.cpp`):** rewritten `load_state_file()` replays `0..saved.pc` in RAM with zero intermediate Memory Stick I/O, saves/restores `C <last_select>` (backward-compatible) for `OP_IF`/`OP_JUMP`, clears sprites on `OP_BLACKOUT` and `b0XX -> b0YY` scene cuts, and restores the date/location plaque (`plaque_date_`/`plaque_location_`), camera, and tone state.
- No script rebuild required — just update **`EBOOT.PBP`** (via Luminous Hub or GitHub Releases).
- Synced `kVersion` and `APP_VERSION` to **`0.1.27`**.

---

## v0.1.26

- **Fixed pose-clone sprites (`src/vn_engine.cpp`):** `char_slot_key()` now maps ActiveSoft `k##*` sprites by their 3-character ID (`k01`..`k16`) instead of 4 chars (`k01a` vs `k01b`), so pose/outfit changes swap cleanly in place instead of spawning duplicate character clones.
- **Fixed ghost characters across location cuts (`src/vn_vm.cpp`):** `OP_CG` now clears active character sprites when switching between different `b0XX → b0YY` room backgrounds (fixes **81** location cuts across *Bible Black*).
- **PSP GU safety (`src/vn_engine.cpp`):** added `clamp_char_surface()` width guard (`<= 480 px`) and `std::stable_sort` for deterministic sprite Z-order.
- No script rebuild required — just update **`EBOOT.PBP`** (via Luminous Hub or GitHub Releases).
- Synced `kVersion` and `APP_VERSION` to **`0.1.26`**.

> **Note:** No copyrighted game files are included. Supply your own PC copy of the game.

---

## v0.1.25

- **Setup Launcher reliability & Windows/Linux polish (`tools/setup_gui.py`, `tools/setup_base.py`):**
  - Fixed Python 3 `NameError` closure bug in conversion error dialogs.
  - Fixed **Play on PC** inside Linux AppImages (auto-injects bundled `usr/lib/player` into `LD_LIBRARY_PATH`) and Windows `pc_bin` DLL lookup, plus checks for `data/scripts` before launch.
  - Enabled **Windows HiDPI awareness** (`SetProcessDpiAwareness`), safe Windows PSP drive detection (`GetLogicalDrives` + `GetDriveTypeW` + `SetErrorMode`, zero "No Disk" popups), silent `CREATE_NO_WINDOW` `ffmpeg` calls, window icon (`iconphoto`), cross-platform fonts (`Segoe UI` / `Noto Sans`), remembered source/output folders, and `--version` CLI flag.
- Synced `kVersion` and `APP_VERSION` to **`0.1.25`**.

> **Note:** No copyrighted game files are included. Supply your own PC copy of the game.

---

## v0.1.24

- **Performance optimization (`src/vn_engine.cpp`):** added early-return in `VnEngine::set_char()` when the same sprite is already active at the slot (eliminating redundant `IMG_Load()`, RGBA conversion, CPU pixel scans, and VRAM uploads) plus in-memory `s_bottom_pad_cache` per sprite stem.
- Synced `kVersion` and `APP_VERSION` to **`0.1.24`**.

> **Note:** No copyrighted game files are included. Supply your own PC copy of the game.

---

## v0.1.23

- **Fixed mid-sentence text truncation in `Original` style (`src/vn_render.cpp`):**
  - Replaced the mismatched wrap width (`bw - 82` for sizing vs `bw - pad_x - pad_r` for drawing) with a single shared `text_max_w` pass.
  - Raised the `Original` line cap from `4` to `7` lines and auto-expanded box height (`bh`) cleanly so long paragraphs never cut off mid-sentence.
  - Bounded the `SYS` hexagram medallion radius (`med_r = 34`) so taller boxes never squeeze the text column narrower.
- **Hard-break for long unbroken tokens (`SoftText::wrap_px`):** added UTF-8-safe character-level breaking when a single token exceeds `max_w`.
- Synced `kVersion` and `APP_VERSION` to **`0.1.23`**.

> **Note:** No copyrighted game files are included. Supply your own PC copy of the game.

---

## v0.1.22

- Synced `kVersion` and installer `APP_VERSION` to **`0.1.22`**.

> **Note:** No copyrighted game files are included. Supply your own PC copy of the game.

---

## v0.1.21

- Polished the **`Original` Bible Black textbox** against live `BBLACK.EXE` captures (`GE-Proton10-34`):
  - Added metallic **gold corner rivets** with specular highlights to all four corners of the frame.
  - Enlarged the right-side **`SYS` hexagram medallion** so it protrudes slightly above and below the textbox border, matching the real PC frame.
- Updated `kVersion` to `0.1.21`.

> **Note:** No copyrighted game files are included. Supply your own PC copy of the game.

---

## v0.1.20

- Updated the in-game title screen `kVersion` string from `0.1.8` to `0.1.20` so it matches the actual release tag.

> **Note:** No copyrighted game files are included. Supply your own PC copy of the game.

---

## v0.1.19

- Added a **Screen Mode** setting in **Settings → Text Box** (saved in `settings.ini`):
  - **`Original 4:3` (default):** centered `362×272` pillarbox with zero cropping and zero stretching.
  - **`Cropped (Fill)`:** full `480×272` cover-crop preserving aspect ratio.
  - **`Stretched`:** full `480×272` widescreen stretch.
- Adjusted the **dialogue textbox (`Original` and styled)** to fit cleanly inside the **`362px` `4:3` stage** with automatic height expansion so text never overflows past the borders or `SYS` medallion.
- Automatically constrained multi-character sprite placement inside the active `4:3` stage when `Original 4:3` is selected.

> **Note:** No copyrighted game files are included. Supply your own PC copy of the game.

---

## v0.1.18

- Fixed Windows self-updater asset lookup to download and extract `<Game>-Windows-and-PSP.zip` (replacing `<Game>Setup.exe` + `EBOOT.PBP` in place and relaunching automatically).
- Synced launcher `APP_VERSION` to `0.1.18`.

> **Note:** No copyrighted game files are included. Supply your own PC copy of the game.

---

## v0.1.17

- Fixed **Gallery** classification for **Bible Black**: `Event CG` now recognizes `e*`, `f*`, and `a*` numbered CGs (`554` images instead of `0`), and `All CG` / `Scenery` hide utility cards (`black`, `white`, `kaisou`, `opscroll`).
- Synced `is_event_cg_name()` in `vn_saves.cpp` so loading a save on an Event CG clears lingering sprites properly.

> **Note:** No copyrighted game files are included. Supply your own PC copy of the game.

---

## v0.1.16

- Windows Setup launcher now self-updates in place (downloads `.exe.new`, swaps via `.bat`, and relaunches automatically instead of downloading side-by-side or opening GitHub).
- Synced launcher `APP_VERSION` to `0.1.16`.

> **Note:** No copyrighted game files are included. Supply your own PC copy of the game.

---

## v0.1.15

- Added **`Fix Sprites`** button in the Setup launcher (Windows & Linux) to extract the `93` cropped RGBA `K*.EDT` character sprites into `data/char/` and recompile `bb01..bb11.lrvn` with `560 OP_CHAR` calls without redoing audio/backgrounds.

> **Note:** No copyrighted game files are included. Supply your own PC copy of the game.

---

## v0.1.14

- Added Bible Black PC's riveted metallic **location & date corner plaque** (e.g. `Classroom` / `4/28 (TUE)`) in the **Original** style, parsed automatically from existing `[ April DD - Location ]` script banners (no script rebuild needed).

> **Note:** No copyrighted game files are included. Supply your own PC copy of the game.

---

## v0.1.13

- Upgraded the **Original** textbox style to closely match **Bible Black PC**: dark charcoal translucent panel with subtle crimson arcane circle watermark, antique gold double metallic border, and right-side hexagram `SYS` medallion.

> **Note:** No copyrighted game files are included. Supply your own PC copy of the game.

---

## v0.1.12

- Fixed the 1-frame Auto Mode text flicker when advancing to the next line.
- Added **`Auto: Wait for Voice`** option in Settings (`Display, Fonts & Audio`).

> **Note:** No copyrighted game files are included. Supply your own PC copy of the game.

---

## v0.1.11

- Fixed `Display Font` override so dialogue fonts work independently of `GUI Font`.
- Dynamic `line_h` scaling and auto-sized choice hint pill for `480×272` PSP fit.

> **Note:** No copyrighted game files are included. Supply your own PC copy of the game.

---

# Luminous Black Release Notes

## v0.1.3

### Improved
- **Custom Music & SFX player:** replaced the inherited summer landscape with a bespoke themed deck, horizon, orb glow, status pill, and footer for this port.
- **Right-aligned XMB `PIC1.PNG`:** moved all title text, divider, and bunny art to the right so the PSP XMB game icon never covers them.
- **Authentic `PC Original` text box:** replaced *Yosuga no Sora*'s sky-blue strip with a game-accurate **early-2000s ActiveSoft charcoal/gold** dialogue box (selectable under **Display & Fonts → Style → PC Original**).
- **Custom theme pair:** replaced *Sora Summer* with **Obsidian Gold / Crimson Ritual** themes and matching live backgrounds.

---

## v0.1.2

### Improved
- **Dynamic word-wrapping choice cards**: synced Milk's auto-wrapping `render_choices()` layout (preserving each game's signature dark palette).
- **Exact choice save/load**: saving right on a decision (`OP_START_SELECT`) now restores the exact choice menu and flags on reload.
- **UTF-8 / Latin-1 polish**: synced `utf8_snap_len()` typewriter clipping and printable Latin-1 support across all 6 Luminous engines.
- **Theme-matched backlog & comment cleanup**: matched backlog cards to each game's palette and cleaned up legacy template comments.

---

## v0.1.1

### Changed

- **Logo & XMB art:** replaced the occult seal with the signature **Luminous Series bunny in pitch black** across `docs/assets/luminous-black.png`, `assets/logo_120.png`, `src/logo_data.h`, `assets/PIC1.PNG`, and `assets/ICON0.PNG` (plus Windows `.ico` and Linux AppImage icon).

---

## v0.1.0

First public release of **Luminous Black** — bring your legal PC copy of *Bible Black* (ActiveSoft `A98SYS`) to **PSP**, **PPSSPP**, **Windows**, and **Linux** with zero copyrighted assets included.

### Added

- **Pure-Python ActiveSoft A98SYS converter pipeline (`a98_extract.py`, `edt_decode.py`, `hgo_compile.py`, `build_black_data.py`):**
  - Parses `A98SYS.PAK`, `A98FAST.PAK`, `STREAM.PAK`, `VOICE.PAK`, and `VOICE2.PAK` cleanly and builds a **`~174 MB`** PSP/PC pack (zero Mono).
  - Compiles all **11 story scenarios (`bb01`..`bb11`)** (**`16,900` lines**, **`86` choices**, `54` 2-option `OP_IF`/`OP_JUMP` branches), **613** `480×272` BG/CG PNGs, **20 BGM + 20 SFX** `.ogg`, and **7,564** voices packed in `voice.pak` (`LRPK v1`, `121.9 MB`, `7,614` voiced cues).
  - Uses bundled **`imageio-ffmpeg`** automatically when system `ffmpeg` is absent.
- **Obsidian Gold aesthetic & unified *Luminous Series* XMB art:**
  - Deep charcoal, smoked bronze, and antique-gold UI, matching text box, choice cards, `Log` pill, `PIC1.PNG` (`480×272`), and `ICON0.PNG` (`144×80`).
  - Route Flowchart covering `bb01`..`bb11` and updated Digital Museum rooms.
- **GUI installers for Windows & Linux:**
  - **`LuminousBlack-Windows-and-PSP.zip`**: `LuminousBlackSetup.exe`, `LuminousBlack.exe` PC player, PSP `EBOOT.PBP`, and bundled `ffmpeg`.
  - **`LuminousBlackSetup-x86_64.AppImage`**: self-contained Linux GUI installer + PC player **+ bundled `EBOOT.PBP` & `ffmpeg`**.
  - Hardened `resolve_install_target()` so a drive labeled `PSP` is never mistaken for the inner `PSP/GAME/` directory.
- **Engine stability:**
  - Includes exact save/load dialogue & flag restoration (`SAVE_LOAD=1`).
  - Verified full 11-scenario headless QA: `11/11` scenarios, `31,190` steps, `79` choices hit, `0` crashes, `SAVE_LOAD=1`.
