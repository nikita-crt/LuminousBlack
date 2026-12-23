<div align="center">
  <img src="docs/assets/luminous-black.png" width="160" alt="Luminous Black logo — obsidian gold occult bunny">

  # Luminous Black

  **Bring your legal PC copy of *Bible Black* to PlayStation Portable (PSP), PPSSPP, Windows, and Linux.**

  Built on the **Luminous Series** C++/SDL2 visual novel runtime — **100% pure Python ActiveSoft A98SYS (`.PAK`/`.EDT`/`.ED8`/`.HGO`) converter** with bundled `ffmpeg`, zero Mono, zero copyrighted game assets included.
</div>

---

## Screenshots

| Opening Scene (*Obsidian Gold*) | Branching Choice |
| :---: | :---: |
| ![Gameplay](docs/screenshots/gameplay-bb01.png) | ![Choice](docs/screenshots/gameplay-bb01-choice.png) |

---

## What is this?

The PC release of *Bible Black* runs on **ActiveSoft A98SYS** (`.PAK` archives holding `.HGO` bytecode scripts, `.EDT`/`.ED8` images, and `.WAV` audio/voices). **Luminous Black** converts your local PC copy (`BBLACK/`) into a compact **`~174 MB`** PSP/PC-ready pack:

- **11 story scenarios (`bb01`..`bb11`)** compiled directly from `01.HGO`..`11.HGO` (**`16,900` lines**, **`86` choices** with `54` 2-option `OP_IF`/`OP_JUMP` branches)
- **613 backgrounds & Event CGs** decoded from `.EDT` / `.ED8` (resized cleanly to `480×272`, plus `black.png` & `white.png`)
- **20 BGM & 20 SFX tracks** converted from `STREAM.PAK` and `A98SYS.PAK` to Ogg Vorbis (`264` BGM cues, `113` SFX cues)
- **7,564 voice lines** transcoded from `VOICE.PAK` + `VOICE2.PAK` → single fast `voice.pak` (`LRPK v1`, mono 22050 Hz Ogg Vorbis, `121.9 MB`), powering **`7,614` voiced dialogue cues**
- **Obsidian Gold** charcoal & antique-gold aesthetic with matching **Luminous Series** `PIC1.PNG` & `ICON0.PNG`
- Full engine features: **36 save slots** (exact flag & line restoration), backlog with voice replay, auto-mode, skip mode, CG gallery & wallpaper export, soundtrack player & WAV export, control remapping, and crash logging.

## Quick Setup (GUI Installer)

Download the latest release from [GitHub Releases](https://github.com/nikita-crt/LuminousBlack/releases):

- **Windows:** extract `LuminousBlack-Windows-and-PSP.zip` and run **`LuminousBlackSetup.exe`** (`LuminousBlack.exe`, `EBOOT.PBP`, and `ffmpeg` via `imageio-ffmpeg` included!).
- **Linux:** download **`LuminousBlackSetup-x86_64.AppImage`**, mark it executable (`chmod +x LuminousBlackSetup-x86_64.AppImage`), and launch it. **Bundles `EBOOT.PBP` and `ffmpeg` inside** and auto-installs both `data/` and `EBOOT.PBP`!
- **PSP / PPSSPP:** select your **Bible Black** PC folder (containing `BBLACK/`), click **Detect PSP** (auto-targets `PSP/GAME/LuminousBlack`), and click **Convert & Prepare**.

## Building from Source

```bash
mkdir -p build
g++ -std=c++17 -O2 -Wall -Wextra -Isrc \
  src/main.cpp src/museum.cpp src/music_player.cpp src/pak_archive.cpp \
  src/soft_ui.cpp src/theme.cpp src/vn_engine.cpp \
  $(pkg-config --cflags --libs sdl2 SDL2_ttf SDL2_image SDL2_mixer vorbisfile vorbis ogg) \
  -lz -pthread -lm -o build/LuminousBlack
```

### Converting Your Legal Copy (CLI)

```bash
python3 tools/build_black_data.py \
  --game-dir "/path/to/BibleBlack/BBLACK" \
  --work "/path/to/work_dir"
```

## License

MIT License (`LICENSE`). Zero copyrighted game assets are included, bundled, or uploaded.
