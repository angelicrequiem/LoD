# The Legend of Dragoon (1999) — Severed Chains AI Voice Mod & Pack Builder

Turnkey AI voice acting pipeline and native **Severed Chains 3.0.0** Java mod for **The Legend of Dragoon**, powered by **Gemini 4 Hydrogen** (full-chapter AI Casting & Acting Director) and **Gemini 3.8 TTS** (custom Voice Design + 50%-off Batch API).

> **Note:** This repository contains only the mod source code, casting configuration, and build pipeline. No copyrighted game scripts, ROM data, or generated audio files are included—everything is extracted locally from your own legal **Severed Chains** installation.

## Features

1. **Native Severed Chains Java Voice Mod** (`mod/src/main/java/lodvoice/` → `mods/lod_ai_voice.jar`):
   - Built with Severed Chains' official ModLoader (`@Mod(id = "lod_ai_voice", version = "^3.0.0")`) — **zero core game JAR modifications**.
   - Hooks live `legend.game.Text.textboxText_800bdf38[0..7]` pages (`HAS_NAME` speaker headers, `MULTIBOX`, and `BUTTON` page breaks) with dual-textbox deduplication.
   - Multi-tier FNV-1a 64-bit lookup (`voice_index.tsv`) with **exact cut-level disambiguation (`SMxx_Cyyy`)** via `Scus94491BpeSegment_8005.submapCut_80052c30` so repeated phrases across cuts always match the right speaker.
   - Asynchronous FFmpeg/JavaCV decoding on `GameEngine.AUDIO_THREAD` (OpenAL) with **click-free 35 ms fade-outs**, **smooth BGM ducking**, and **lossless real-time active-speech loudness normalization** (`-16 dBFS` RMS target + soft-knee peak limiter).
   - Adds **AI Voice Acting**, **Voice Volume**, **Voice BGM Ducking**, **Voice Loudness Normalization**, and **Check for Updates on Launch** to **Settings → Audio**, plus an editable **Replay Voice Line** hotkey (default **`F8`**) in **Controls**.
2. **106-Voice High-Fantasy Casting Roster** (`config/cast.json` & `config/main_characters.json`):
   - **9 Playable Characters** (`Dart Feld`, `Shana`, `Lavitz Slambert`, `Rose`, `Haschel`, `Albert`, `Meru`, `Kongol`, `Miranda`) and **5 Key NPCs & Villains** (`Lloyd`, `Zieg Feld / Emperor Diaz`, `Melbu Frahma`, `Emperor Doel`, `Lenus`).
   - **69 Named Story NPCs & Bosses** across all 4 discs plus `Narrator`.
   - **23 Gendered NPC Archetypes** (**13 Male** + **10 Female**) with strict gender enforcement across both the deterministic extractor and the AI Casting Director.
3. **Full-Chapter Context Director & Selective Cutscene Context** (`src/cast_director.py`, `src/batch_tts.py`):
   - Feeds entire submaps/chapters at once to `gemini-4-hydrogen` (1M-token context window) for cross-cut NPC continuity, gender accuracy, and conversational reaction beats.
   - Applies concise `scene_context` reaction cues and optional verbatim Gemini 3.8 inline vocal tags (`<short pause>`, `<breath>`, `<gasp>`, `<sigh>`) selectively to story cutscenes while keeping standalone town NPC chatter lean.
   - Built-in style safety sanitizer prevents accent/voice drift across lines.

## Setup

1. Install Python 3.11+ and dependencies:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\pip.exe install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and add your `GEMINI_API_KEY`.
3. Update `severed_chains_dir` and `install_dir` in `config/pack.json` if your Severed Chains installation is not at `C:\Recomp Library\severed-chains`.

## Legend of Dragoon: Reborn — Unified Launcher & Full-Game Installer

Modeled after the Tales of Destiny Reborn launcher, `launcher/` provides a single branded app (`LoD-Reborn-Launcher.exe` or `launcher\Run LoD Reborn.cmd`) that handles:

- **Play / Overview dashboard:** Live status for the Severed Chains engine, all 4 game discs, AI Voice Mod, and GitHub update check.
- **Setup & 4 Discs:** Auto-detects or downloads the latest **Severed Chains** release, and lets players select and copy their own legal **Disc 1–4** `.bin/.cue` or `.iso` images into `isos\`.
- **Mods & Voice Pack:** Installs the bundled `lod_ai_voice.jar` and downloads/extracts `lod_ai_voice_voices_full.zip` (~585 MB, 8,700 MP3s) with a live progress bar (MB, MB/s, ETA), SHA-256 checksum verification, zip-slip protection, and Cancel support.
- **Tools & Settings:** Desktop shortcut creator, folder shortcuts, `LOD_VOICE_LOG=1` debug toggle, **Check for Updates on Launch**, and clean mod uninstall (preserving player saves and discs).
- **Single source of truth versioning:** `VERSION` is shared by the launcher, release packager, and Java mod (`lod_ai_voice/version.txt`).

## Custom Installer & Auto-Updater (Standalone Mod Installer)

A dark-themed GUI installer is included in `installer/`:

- **Launch the installer:** Double-click `installer\Run Installer.cmd` (or run `python installer\lod_voice_installer.py`).
- **Auto-detects Severed Chains** and shows currently installed JAR/voice counts.
- **Checks for updates on launch** against `https://github.com/angelicrequiem/LoD/releases/latest` (with a toggle checkbox and manual **Check for Updates** button).
- **Live download bar & extraction bar:** Automatically uses a local `lod_ai_voice_voices_full.zip` if placed beside the installer (or in `build/release/`), or streams it from GitHub Releases with MB progress, speed, ETA, and clean Cancel support.
- **Package a GitHub Release locally:**
  ```powershell
  .\.venv\Scripts\python.exe installer\build_release.py
  ```
  Outputs `lod_ai_voice.jar`, `lod_ai_voice_voices_full.zip` (~585 MB, `ZIP_STORED` for fast extraction), and `release_manifest.json` (with SHA-256 checksums) into `build\release\`.

## Building the Voice Pack

### Opening Slice (Quick Test)
```powershell
.\.venv\Scripts\python.exe src\build_pack.py extract --slice opening_slice
.\.venv\Scripts\python.exe src\build_pack.py direct --slice opening_slice --all-lines --workers 4
.\.venv\Scripts\python.exe src\batch_tts.py run --slice opening_slice --chunk-size 350 --install
.\.venv\Scripts\python.exe src\build_pack.py verify --slice opening_slice
```

### Full 4-Disc Game (50% Off Gemini Batch API)
```powershell
.\.venv\Scripts\python.exe src\build_pack.py extract --slice full_game
.\.venv\Scripts\python.exe src\build_pack.py direct --slice full_game --all-lines --workers 4
.\.venv\Scripts\python.exe src\batch_tts.py run --slice full_game --chunk-size 400 --max-inflight 3 --install
.\.venv\Scripts\python.exe src\build_pack.py verify --slice full_game
```

## Building the Severed Chains Java Mod

Compiles `mod/src/main/java/lodvoice/*.java` using Severed Chains' bundled JDK 25 (`--release 21`) and installs `mods/lod_ai_voice.jar`:

```powershell
.\.venv\Scripts\python.exe mod\build_mod.py
```

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Debugging In-Game

Set `LOD_VOICE_LOG=1` before launching Severed Chains to log live `(cut, speaker, text) -> MP3` lookups to `mods/lod_ai_voice/lod_voice.log`:

```powershell
$env:LOD_VOICE_LOG = "1"
.\launch.bat
```
