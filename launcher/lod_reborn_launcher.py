"""Legend of Dragoon: Reborn — Unified Full-Game Installer & Launcher for Severed Chains.

Modeled after the Tales of Destiny Reborn launcher, combining:
  - Home / Play dashboard (engine, 4-disc, AI Voice Mod, and update status at a glance)
  - Full Setup & 4-Disc Manager (detect/download Severed Chains + validate/copy Disc 1-4 images)
  - Mods & Assets Installer (bundled JAR + live GitHub Releases download bar w/ SHA-256 & zip-slip protection)
  - Tools & Maintenance (Desktop shortcut, folder shortcuts, debug launch, clean mod uninstall preserving saves)
  - Automatic "Check for Updates on Launch" against GitHub Releases (angelicrequiem/LoD)
"""

from __future__ import annotations

import hashlib
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
import zipfile
from pathlib import Path
from typing import Any

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

APP_TITLE = "The Legend of Dragoon: Reborn"
GITHUB_REPO = "angelicrequiem/LoD"
GITHUB_LATEST_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
GITHUB_RELEASES_URL = f"https://github.com/{GITHUB_REPO}/releases"
SC_GITHUB_LATEST_API = "https://api.github.com/repos/Legend-of-Dragoon-Modding/Severed-Chains/releases/latest"
SC_GITHUB_RELEASES_URL = "https://github.com/Legend-of-Dragoon-Modding/Severed-Chains/releases"
VOICE_ARCHIVE_NAME = "lod_ai_voice_voices_full.zip"
JAR_NAME = "lod_ai_voice.jar"
LAUNCHER_EXE_NAME = "LoD-Reborn-Launcher.exe"

# Legend of Dragoon obsidian, crimson & gold theme
BG_DARK = "#100e14"
BG_SIDEBAR = "#16121d"
BG_CARD = "#1c1724"
BG_INPUT = "#262030"
FG_TEXT = "#f4effa"
FG_MUTED = "#a89cb8"
ACCENT_RED = "#c93636"
ACCENT_RED_HOVER = "#e04848"
ACCENT_GOLD = "#e2b659"
ACCENT_GREEN = "#4ec978"
ACCENT_BLUE = "#5ca4e6"
BORDER = "#332a40"


def resource_base_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parent.parent


def exe_or_script_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def read_app_version() -> str:
    for p in (
        resource_base_dir() / "bundled" / "VERSION",
        resource_base_dir() / "VERSION",
        exe_or_script_dir() / "VERSION",
    ):
        if p.is_file():
            v = p.read_text(encoding="utf-8").strip()
            if v:
                return v
    return "1.1.0"


APP_VERSION = read_app_version()


def _settings_path() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "LoD-Reborn" / "launcher_settings.json"


def load_settings() -> dict[str, Any]:
    defaults: dict[str, Any] = {
        "sc_dir": "",
        "check_updates_on_launch": True,
        "debug_voice_log": False,
    }
    p = _settings_path()
    if p.is_file():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                defaults.update(data)
        except Exception:
            pass
    return defaults


def save_settings(cfg: dict[str, Any]) -> None:
    p = _settings_path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    except Exception:
        pass


def parse_version(tag: str) -> tuple[int, ...]:
    cleaned = tag.strip().lstrip("vV")
    nums: list[int] = []
    for part in cleaned.split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        if digits:
            nums.append(int(digits))
        else:
            break
    return tuple(nums) if nums else (0,)


def is_newer_version(remote_tag: str, local_ver: str) -> bool:
    return parse_version(remote_tag) > parse_version(local_ver)


def looks_like_sc_dir(path: Path) -> bool:
    if not path.is_dir():
        return False
    if any(path.glob("lod-game-*.jar")):
        return True
    if (path / "mods").is_dir() and (path / "jdk25").is_dir():
        return True
    return False


def detect_sc_dir(saved: str = "") -> str:
    candidates: list[Path] = []
    if saved:
        candidates.append(Path(saved))
    candidates.extend([
        Path(r"C:\Recomp Library\severed-chains"),
        Path(r"C:\Games\severed-chains"),
        Path.home() / "Games" / "severed-chains",
        Path.home() / "Desktop" / "severed-chains",
        exe_or_script_dir() / "severed-chains",
        exe_or_script_dir(),
        exe_or_script_dir().parent,
    ])
    for c in candidates:
        if looks_like_sc_dir(c):
            return str(c)
    return saved or r"C:\Recomp Library\severed-chains"


def find_local_jar() -> Path | None:
    for p in (
        resource_base_dir() / "bundled" / JAR_NAME,
        resource_base_dir() / "build" / "release" / JAR_NAME,
        resource_base_dir() / "build" / JAR_NAME,
        exe_or_script_dir() / JAR_NAME,
    ):
        if p.is_file():
            return p
    return None


def find_local_voice_zip() -> Path | None:
    for p in (
        exe_or_script_dir() / VOICE_ARCHIVE_NAME,
        resource_base_dir() / "build" / "release" / VOICE_ARCHIVE_NAME,
        resource_base_dir() / "bundled" / VOICE_ARCHIVE_NAME,
        Path.cwd() / VOICE_ARCHIVE_NAME,
    ):
        if p.is_file():
            return p
    return None


def inspect_game_state(sc_dir: Path) -> dict[str, Any]:
    state: dict[str, Any] = {
        "sc_ok": looks_like_sc_dir(sc_dir),
        "discs": [False, False, False, False],
        "disc_files": 0,
        "jar_ok": (sc_dir / "mods" / JAR_NAME).is_file(),
        "tsv_ok": (sc_dir / "mods" / "lod_ai_voice" / "voices" / "voice_index.tsv").is_file(),
        "mp3_count": 0,
        "index_keys": 0,
        "installed_version": "",
    }
    isos_dir = sc_dir / "isos"
    if isos_dir.is_dir():
        imgs = [p for p in isos_dir.iterdir() if p.is_file() and p.suffix.lower() in (".bin", ".iso", ".img", ".chd")]
        state["disc_files"] = len(imgs)
        for p in imgs:
            low = p.name.lower()
            for idx in range(4):
                num = str(idx + 1)
                if f"disc {num}" in low or f"disc{num}" in low or f"cd{num}" in low or f"d{num}" in low:
                    state["discs"][idx] = True
    voices_dir = sc_dir / "mods" / "lod_ai_voice" / "voices"
    if voices_dir.is_dir():
        state["mp3_count"] = sum(1 for _ in voices_dir.rglob("*.mp3"))
    tsv = voices_dir / "voice_index.tsv"
    if tsv.is_file():
        try:
            with tsv.open("r", encoding="utf-8", errors="ignore") as f:
                state["index_keys"] = sum(1 for ln in f if ln.strip() and not ln.startswith("#"))
        except Exception:
            pass
    ver_file = sc_dir / "mods" / "lod_ai_voice" / "installed_version.json"
    if ver_file.is_file():
        try:
            state["installed_version"] = str(json.loads(ver_file.read_text(encoding="utf-8")).get("version", ""))
        except Exception:
            pass
    return state


def fetch_json(url: str, timeout: float = 8.0) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"LoD-Reborn-Launcher/{APP_VERSION}",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            buf = f.read(1024 * 1024)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest().lower()


def create_windows_shortcut(target: Path, shortcut_name: str, working_dir: Path) -> None:
    desktop = Path.home() / "Desktop"
    lnk = desktop / f"{shortcut_name}.lnk"
    ps_script = (
        f"$s=(New-Object -COM WScript.Shell).CreateShortcut('{str(lnk).replace(chr(39), chr(39)*2)}');"
        f"$s.TargetPath='{str(target).replace(chr(39), chr(39)*2)}';"
        f"$s.WorkingDirectory='{str(working_dir).replace(chr(39), chr(39)*2)}';"
        f"$s.Save()"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", ps_script], check=True)


class LoDRebornApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(f"{APP_TITLE} — Launcher & Installer (v{APP_VERSION})")
        self.geometry("880x620")
        self.minsize(800, 560)
        self.configure(bg=BG_DARK)

        self.settings = load_settings()
        self.events: queue.Queue[tuple[str, Any]] = queue.Queue()
        self.cancel_flag = threading.Event()
        self.busy = False
        self.latest_release: dict[str, Any] | None = None

        self.sc_dir_var = tk.StringVar(value=detect_sc_dir(self.settings.get("sc_dir", "")))
        self.local_zip_var = tk.StringVar(value=str(find_local_voice_zip() or ""))
        self.install_jar_var = tk.BooleanVar(value=True)
        self.install_voices_var = tk.BooleanVar(value=True)
        self.check_updates_var = tk.BooleanVar(value=bool(self.settings.get("check_updates_on_launch", True)))
        self.debug_log_var = tk.BooleanVar(value=bool(self.settings.get("debug_voice_log", False)))

        self.update_badge_var = tk.StringVar(value=f"v{APP_VERSION}")
        self.status_var = tk.StringVar(value="Ready.")
        self.progress_detail_var = tk.StringVar(value="")
        self.progress_pct_var = tk.DoubleVar(value=0.0)

        # Dashboard status variables
        self.engine_status_var = tk.StringVar(value="Checking...")
        self.discs_status_var = tk.StringVar(value="Checking...")
        self.mod_status_var = tk.StringVar(value="Checking...")
        self.update_detail_var = tk.StringVar(value=f"Launcher v{APP_VERSION}")

        self.nav_buttons: dict[str, tk.Button] = {}
        self.pages: dict[str, tk.Frame] = {}

        self._configure_styles()
        self._build_layout()
        self._show_page("home")
        self.refresh_state_async()

        self.after(80, self._poll_events)
        if self.check_updates_var.get():
            self.after(250, self.check_updates_async)

    def _configure_styles(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            "LoD.Horizontal.TProgressbar",
            troughcolor=BG_INPUT,
            background=ACCENT_RED,
            bordercolor=BORDER,
            lightcolor=ACCENT_GOLD,
            darkcolor=ACCENT_RED,
            thickness=16,
        )

    def _build_layout(self) -> None:
        # Left sidebar
        sidebar = tk.Frame(self, bg=BG_SIDEBAR, width=210, highlightthickness=1, highlightbackground=BORDER)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        brand = tk.Frame(sidebar, bg=BG_SIDEBAR)
        brand.pack(fill="x", padx=16, pady=(20, 18))
        tk.Label(brand, text="LEGEND OF", font=("Georgia", 11, "bold"), fg=FG_MUTED, bg=BG_SIDEBAR).pack(anchor="w")
        tk.Label(brand, text="DRAGOON", font=("Georgia", 18, "bold"), fg=ACCENT_GOLD, bg=BG_SIDEBAR).pack(anchor="w")
        tk.Label(brand, text="REBORN LAUNCHER", font=("Segoe UI", 8, "bold"), fg=ACCENT_RED, bg=BG_SIDEBAR).pack(anchor="w", pady=(2, 0))

        for key, label in (
            ("home", "  Play / Overview"),
            ("setup", "  Setup & 4 Discs"),
            ("mods", "  Mods & Voice Pack"),
            ("tools", "  Tools & Settings"),
        ):
            btn = tk.Button(
                sidebar,
                text=label,
                anchor="w",
                command=lambda k=key: self._show_page(k),
                bg=BG_SIDEBAR,
                fg=FG_TEXT,
                activebackground=BG_CARD,
                activeforeground=ACCENT_GOLD,
                relief="flat",
                padx=14,
                pady=10,
                cursor="hand2",
                font=("Segoe UI", 10),
            )
            btn.pack(fill="x", padx=8, pady=2)
            self.nav_buttons[key] = btn

        # Bottom sidebar version + update button
        sb_bot = tk.Frame(sidebar, bg=BG_SIDEBAR)
        sb_bot.pack(side="bottom", fill="x", padx=14, pady=14)
        self.lbl_sidebar_update = tk.Label(
            sb_bot,
            textvariable=self.update_badge_var,
            font=("Segoe UI", 8, "bold"),
            fg=FG_MUTED,
            bg=BG_SIDEBAR,
            wraplength=180,
            justify="left",
        )
        self.lbl_sidebar_update.pack(anchor="w", pady=(0, 6))
        tk.Button(
            sb_bot,
            text="Check for Updates",
            command=self.check_updates_async,
            bg=BG_INPUT,
            fg=FG_TEXT,
            activebackground="#352c44",
            activeforeground=FG_TEXT,
            relief="flat",
            padx=10,
            pady=6,
            cursor="hand2",
            font=("Segoe UI", 9),
        ).pack(fill="x")

        # Main right area
        right = tk.Frame(self, bg=BG_DARK)
        right.pack(side="right", fill="both", expand=True)

        self.page_container = tk.Frame(right, bg=BG_DARK)
        self.page_container.pack(fill="both", expand=True, padx=22, pady=(18, 10))

        self.pages["home"] = self._build_home_page(self.page_container)
        self.pages["setup"] = self._build_setup_page(self.page_container)
        self.pages["mods"] = self._build_mods_page(self.page_container)
        self.pages["tools"] = self._build_tools_page(self.page_container)

        # Persistent bottom progress bar strip
        strip = tk.Frame(right, bg=BG_CARD, highlightthickness=1, highlightbackground=BORDER)
        strip.pack(fill="x", side="bottom", padx=22, pady=(0, 16))
        top_row = tk.Frame(strip, bg=BG_CARD)
        top_row.pack(fill="x", padx=12, pady=(8, 3))
        tk.Label(top_row, textvariable=self.status_var, font=("Segoe UI", 9, "bold"), fg=FG_TEXT, bg=BG_CARD).pack(side="left")
        tk.Label(top_row, textvariable=self.progress_detail_var, font=("Consolas", 8), fg=ACCENT_GOLD, bg=BG_CARD).pack(side="right")

        bar_row = tk.Frame(strip, bg=BG_CARD)
        bar_row.pack(fill="x", padx=12, pady=(0, 10))
        ttk.Progressbar(
            bar_row,
            style="LoD.Horizontal.TProgressbar",
            variable=self.progress_pct_var,
            maximum=100.0,
            mode="determinate",
        ).pack(side="left", fill="x", expand=True)
        self.btn_cancel = tk.Button(
            bar_row,
            text="Cancel",
            command=lambda: self.cancel_flag.set(),
            bg=BG_INPUT,
            fg=FG_TEXT,
            activebackground="#3a3049",
            activeforeground=FG_TEXT,
            relief="flat",
            padx=10,
            pady=2,
            state="disabled",
            font=("Segoe UI", 8),
        )
        self.btn_cancel.pack(side="right", padx=(8, 0))

    def _card(self, parent: tk.Widget, title: str) -> tk.Frame:
        outer = tk.Frame(parent, bg=BG_CARD, highlightthickness=1, highlightbackground=BORDER)
        outer.pack(fill="x", pady=(0, 12))
        tk.Label(outer, text=title, font=("Segoe UI", 10, "bold"), fg=ACCENT_GOLD, bg=BG_CARD).pack(anchor="w", padx=14, pady=(10, 4))
        inner = tk.Frame(outer, bg=BG_CARD)
        inner.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        return inner

    def _build_home_page(self, parent: tk.Widget) -> tk.Frame:
        frame = tk.Frame(parent, bg=BG_DARK)

        hero = tk.Frame(frame, bg="#20141c", highlightthickness=1, highlightbackground=ACCENT_RED)
        hero.pack(fill="x", pady=(0, 14))
        tk.Label(hero, text="The Legend of Dragoon: Reborn", font=("Georgia", 20, "bold"), fg=ACCENT_GOLD, bg="#20141c").pack(anchor="w", padx=18, pady=(16, 2))
        tk.Label(
            hero,
            text="Severed Chains 3.0.0  •  Full 4-Disc AI Voice Mod  •  Auto-Updater",
            font=("Segoe UI", 10),
            fg=FG_MUTED,
            bg="#20141c",
        ).pack(anchor="w", padx=18, pady=(0, 14))

        btn_row = tk.Frame(hero, bg="#20141c")
        btn_row.pack(anchor="w", padx=18, pady=(0, 16))
        self.btn_play = tk.Button(
            btn_row,
            text="  PLAY GAME  ",
            command=self._launch_game,
            bg=ACCENT_RED,
            fg="#ffffff",
            activebackground=ACCENT_RED_HOVER,
            activeforeground="#ffffff",
            relief="flat",
            padx=22,
            pady=10,
            cursor="hand2",
            font=("Segoe UI", 11, "bold"),
        )
        self.btn_play.pack(side="left")

        self.btn_quick_install = tk.Button(
            btn_row,
            text="Install / Update Mod",
            command=self.start_mod_install,
            bg=BG_INPUT,
            fg=ACCENT_GOLD,
            activebackground="#352c44",
            activeforeground=ACCENT_GOLD,
            relief="flat",
            padx=16,
            pady=10,
            cursor="hand2",
            font=("Segoe UI", 10, "bold"),
        )
        self.btn_quick_install.pack(side="left", padx=(10, 0))

        # Status card
        sc = self._card(frame, "Installation Status")
        self.lbl_engine = self._status_row(sc, "Severed Chains Engine:", self.engine_status_var)
        self.lbl_discs = self._status_row(sc, "Game Discs (isos/):", self.discs_status_var)
        self.lbl_mod = self._status_row(sc, "AI Voice Mod:", self.mod_status_var)
        self.lbl_upd = self._status_row(sc, "Updates:", self.update_detail_var)

        # Log panel
        log_card = self._card(frame, "Activity Log")
        self.log_box = tk.Text(
            log_card,
            height=9,
            bg="#0e0b12",
            fg="#d0c6df",
            font=("Consolas", 8),
            relief="flat",
            state="disabled",
            wrap="word",
        )
        self.log_box.pack(fill="both", expand=True)

        return frame

    def _status_row(self, parent: tk.Widget, label: str, var: tk.StringVar) -> tk.Label:
        row = tk.Frame(parent, bg=BG_CARD)
        row.pack(fill="x", pady=3)
        tk.Label(row, text=label, width=22, anchor="w", font=("Segoe UI", 9, "bold"), fg=FG_MUTED, bg=BG_CARD).pack(side="left")
        val = tk.Label(row, textvariable=var, anchor="w", font=("Segoe UI", 9), fg=FG_TEXT, bg=BG_CARD)
        val.pack(side="left", fill="x", expand=True)
        return val

    def _build_setup_page(self, parent: tk.Widget) -> tk.Frame:
        frame = tk.Frame(parent, bg=BG_DARK)

        c1 = self._card(frame, "Severed Chains Installation Folder")
        r1 = tk.Frame(c1, bg=BG_CARD)
        r1.pack(fill="x", pady=(2, 6))
        tk.Entry(r1, textvariable=self.sc_dir_var, bg=BG_INPUT, fg=FG_TEXT, insertbackground=FG_TEXT, relief="flat", font=("Consolas", 10)).pack(side="left", fill="x", expand=True, ipady=6, padx=(0, 8))
        tk.Button(r1, text="Browse...", command=self._browse_sc_dir, bg=BG_INPUT, fg=FG_TEXT, relief="flat", padx=12, pady=5, cursor="hand2").pack(side="right")

        r2 = tk.Frame(c1, bg=BG_CARD)
        r2.pack(fill="x")
        tk.Button(
            r2,
            text="Download / Install Severed Chains Engine",
            command=self.start_sc_download,
            bg=ACCENT_BLUE,
            fg="#0e1118",
            relief="flat",
            padx=14,
            pady=6,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
        ).pack(side="left")
        tk.Button(
            r2,
            text="Open Official Releases",
            command=lambda: webbrowser.open(SC_GITHUB_RELEASES_URL),
            bg=BG_INPUT,
            fg=FG_TEXT,
            relief="flat",
            padx=12,
            pady=6,
            cursor="hand2",
            font=("Segoe UI", 9),
        ).pack(side="left", padx=(8, 0))

        c2 = self._card(frame, "4-Disc PS1 Image Setup (Bring Your Own Legal Discs)")
        tk.Label(
            c2,
            text="Select your Disc 1–4 .bin/.cue (or .iso) files. They will be copied into Severed Chains' isos\\ folder automatically.",
            font=("Segoe UI", 9),
            fg=FG_MUTED,
            bg=BG_CARD,
            wraplength=560,
            justify="left",
        ).pack(anchor="w", pady=(0, 8))

        self.disc_btn_row = tk.Frame(c2, bg=BG_CARD)
        self.disc_btn_row.pack(fill="x", pady=(0, 6))
        for d in range(1, 5):
            tk.Button(
                self.disc_btn_row,
                text=f"Add Disc {d}...",
                command=lambda num=d: self._add_disc_file(num),
                bg=BG_INPUT,
                fg=FG_TEXT,
                activebackground="#352c44",
                activeforeground=ACCENT_GOLD,
                relief="flat",
                padx=12,
                pady=7,
                cursor="hand2",
                font=("Segoe UI", 9, "bold"),
            ).pack(side="left", padx=(0, 8))

        tk.Label(c2, textvariable=self.discs_status_var, font=("Segoe UI", 9), fg=ACCENT_GOLD, bg=BG_CARD).pack(anchor="w", pady=(4, 0))
        return frame

    def _build_mods_page(self, parent: tk.Widget) -> tk.Frame:
        frame = tk.Frame(parent, bg=BG_DARK)

        c1 = self._card(frame, "AI Voice Mod Components")
        tk.Checkbutton(
            c1,
            text="Java Mod (lod_ai_voice.jar) — Cut-level lookup, lossless loudness normalization, F8 replay",
            variable=self.install_jar_var,
            bg=BG_CARD,
            fg=FG_TEXT,
            selectcolor=BG_INPUT,
            activebackground=BG_CARD,
            activeforeground=FG_TEXT,
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=3)
        tk.Checkbutton(
            c1,
            text="Full 4-Disc AI Voice Pack (8,700 MP3s + 90,592 index keys, ~585 MB)",
            variable=self.install_voices_var,
            bg=BG_CARD,
            fg=FG_TEXT,
            selectcolor=BG_INPUT,
            activebackground=BG_CARD,
            activeforeground=FG_TEXT,
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=3)

        tk.Label(
            c1,
            text="Local voice pack archive (.zip) — leave blank to download from GitHub Releases automatically:",
            font=("Segoe UI", 8),
            fg=FG_MUTED,
            bg=BG_CARD,
        ).pack(anchor="w", pady=(8, 2))
        rz = tk.Frame(c1, bg=BG_CARD)
        rz.pack(fill="x", pady=(0, 10))
        tk.Entry(rz, textvariable=self.local_zip_var, bg=BG_INPUT, fg=FG_TEXT, insertbackground=FG_TEXT, relief="flat", font=("Consolas", 9)).pack(side="left", fill="x", expand=True, ipady=5, padx=(0, 8))
        tk.Button(rz, text="Choose Zip...", command=self._browse_voice_zip, bg=BG_INPUT, fg=FG_TEXT, relief="flat", padx=10, pady=4, cursor="hand2").pack(side="right")

        tk.Button(
            c1,
            text="Install / Update Selected Components",
            command=self.start_mod_install,
            bg=ACCENT_RED,
            fg="#ffffff",
            activebackground=ACCENT_RED_HOVER,
            activeforeground="#ffffff",
            relief="flat",
            padx=18,
            pady=9,
            cursor="hand2",
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor="w")

        return frame

    def _build_tools_page(self, parent: tk.Widget) -> tk.Frame:
        frame = tk.Frame(parent, bg=BG_DARK)

        c1 = self._card(frame, "Launcher Preferences")
        tk.Checkbutton(
            c1,
            text="Check for updates automatically on launch",
            variable=self.check_updates_var,
            command=self._save_prefs,
            bg=BG_CARD,
            fg=FG_TEXT,
            selectcolor=BG_INPUT,
            activebackground=BG_CARD,
            activeforeground=FG_TEXT,
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=3)
        tk.Checkbutton(
            c1,
            text="Enable live voice lookup logging (LOD_VOICE_LOG=1) when launching",
            variable=self.debug_log_var,
            command=self._save_prefs,
            bg=BG_CARD,
            fg=FG_TEXT,
            selectcolor=BG_INPUT,
            activebackground=BG_CARD,
            activeforeground=FG_TEXT,
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=3)

        c2 = self._card(frame, "Shortcuts & Maintenance")
        row = tk.Frame(c2, bg=BG_CARD)
        row.pack(fill="x", pady=4)
        for text, cmd in (
            ("Create Desktop Shortcut", self._create_shortcut),
            ("Open Game Folder", lambda: self._open_dir(Path(self.sc_dir_var.get().strip()))),
            ("Open Mods Folder", lambda: self._open_dir(Path(self.sc_dir_var.get().strip()) / "mods")),
            ("GitHub Page", lambda: webbrowser.open(f"https://github.com/{GITHUB_REPO}")),
        ):
            tk.Button(row, text=text, command=cmd, bg=BG_INPUT, fg=FG_TEXT, relief="flat", padx=11, pady=6, cursor="hand2", font=("Segoe UI", 9)).pack(side="left", padx=(0, 8))

        c3 = self._card(frame, "Uninstall AI Voice Mod (Saves Are Preserved)")
        tk.Label(
            c3,
            text="Removes mods\\lod_ai_voice.jar and mods\\lod_ai_voice\\. Your Severed Chains saves and discs are never touched.",
            font=("Segoe UI", 9),
            fg=FG_MUTED,
            bg=BG_CARD,
        ).pack(anchor="w", pady=(0, 8))
        tk.Button(
            c3,
            text="Uninstall AI Voice Mod",
            command=self._uninstall_mod,
            bg="#4a2025",
            fg="#ffaaaa",
            activebackground="#682830",
            activeforeground="#ffffff",
            relief="flat",
            padx=14,
            pady=6,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
        ).pack(anchor="w")

        return frame

    def _show_page(self, key: str) -> None:
        for k, f in self.pages.items():
            if k == key:
                f.pack(fill="both", expand=True)
            else:
                f.pack_forget()
        for k, b in self.nav_buttons.items():
            if k == key:
                b.configure(bg=BG_CARD, fg=ACCENT_GOLD, font=("Segoe UI", 10, "bold"))
            else:
                b.configure(bg=BG_SIDEBAR, fg=FG_TEXT, font=("Segoe UI", 10))

    def _log(self, msg: str) -> None:
        self.log_box.configure(state="normal")
        self.log_box.insert("end", msg + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _save_prefs(self) -> None:
        self.settings["sc_dir"] = self.sc_dir_var.get().strip()
        self.settings["check_updates_on_launch"] = bool(self.check_updates_var.get())
        self.settings["debug_voice_log"] = bool(self.debug_log_var.get())
        save_settings(self.settings)

    def _browse_sc_dir(self) -> None:
        chosen = filedialog.askdirectory(initialdir=self.sc_dir_var.get() or "C:\\")
        if chosen:
            self.sc_dir_var.set(chosen)
            self._save_prefs()
            self.refresh_state_async()

    def _browse_voice_zip(self) -> None:
        chosen = filedialog.askopenfilename(title="Select Voice Pack Archive", filetypes=[("ZIP archives", "*.zip"), ("All files", "*.*")])
        if chosen:
            self.local_zip_var.set(chosen)

    def _open_dir(self, path: Path) -> None:
        if path.is_dir():
            os.startfile(str(path))
        else:
            messagebox.showinfo(APP_TITLE, f"Folder not found:\n{path}")

    def _create_shortcut(self) -> None:
        if getattr(sys, "frozen", False):
            target = Path(sys.executable).resolve()
        else:
            cmd_path = exe_or_script_dir() / "Run LoD Reborn.cmd"
            target = cmd_path if cmd_path.is_file() else Path(__file__).resolve()
        try:
            create_windows_shortcut(target, "Legend of Dragoon Reborn", target.parent)
            self._log("[shortcut] Created Desktop shortcut: Legend of Dragoon Reborn.lnk")
            messagebox.showinfo(APP_TITLE, "Desktop shortcut created!")
        except Exception as exc:
            messagebox.showerror(APP_TITLE, f"Could not create shortcut: {exc}")

    def _add_disc_file(self, disc_num: int) -> None:
        sc_dir = Path(self.sc_dir_var.get().strip())
        if not sc_dir.is_dir():
            messagebox.showerror(APP_TITLE, "Set a valid Severed Chains folder first.")
            return
        files = filedialog.askopenfilenames(
            title=f"Select Disc {disc_num} image (.bin/.cue or .iso)",
            filetypes=[("Disc images", "*.bin *.cue *.iso *.img *.chd"), ("All files", "*.*")],
        )
        if not files:
            return
        isos_dir = sc_dir / "isos"
        isos_dir.mkdir(parents=True, exist_ok=True)
        for fp in files:
            src = Path(fp)
            shutil.copy2(src, isos_dir / src.name)
            # If user picked a .cue, also copy matching .bin if in same folder
            if src.suffix.lower() == ".cue":
                bin_match = src.with_suffix(".bin")
                if bin_match.is_file() and not (isos_dir / bin_match.name).is_file():
                    shutil.copy2(bin_match, isos_dir / bin_match.name)
            self._log(f"[disc {disc_num}] Copied {src.name} -> {isos_dir}")
        self.refresh_state_async()

    def _uninstall_mod(self) -> None:
        sc_dir = Path(self.sc_dir_var.get().strip())
        if not messagebox.askyesno(
            APP_TITLE,
            f"Remove the AI Voice Mod from:\n{sc_dir}\n\nYour saves and discs will NOT be touched.",
        ):
            return
        jar = sc_dir / "mods" / JAR_NAME
        mod_dir = sc_dir / "mods" / "lod_ai_voice"
        if jar.is_file():
            jar.unlink()
        if mod_dir.is_dir():
            shutil.rmtree(mod_dir)
        self._log("[uninstall] AI Voice Mod removed (saves and discs preserved).")
        self.refresh_state_async()

    def refresh_state_async(self) -> None:
        sc_dir = Path(self.sc_dir_var.get().strip())
        threading.Thread(target=lambda: self.events.put(("state", inspect_game_state(sc_dir))), daemon=True).start()

    def check_updates_async(self) -> None:
        self.update_badge_var.set("Checking GitHub...")
        self.lbl_sidebar_update.configure(fg=ACCENT_BLUE)
        self.update_detail_var.set("Checking GitHub for updates...")
        threading.Thread(target=self._update_worker, daemon=True).start()

    def _update_worker(self) -> None:
        try:
            rel = fetch_json(GITHUB_LATEST_API)
            self.events.put(("update_ok", rel))
        except urllib.error.HTTPError as err:
            self.events.put(("update_err", "No releases yet" if err.code == 404 else f"HTTP {err.code}"))
        except Exception:
            self.events.put(("update_err", "Offline"))

    def start_sc_download(self) -> None:
        if self.busy:
            return
        sc_dir = Path(self.sc_dir_var.get().strip())
        self._save_prefs()
        self.cancel_flag.clear()
        self.busy = True
        self.btn_cancel.configure(state="normal")
        self.btn_quick_install.configure(state="disabled")
        threading.Thread(target=self._sc_download_worker, args=(sc_dir,), daemon=True).start()

    def _sc_download_worker(self, sc_dir: Path) -> None:
        tmp_zip = Path(os.environ.get("TEMP") or Path.home()) / "sc_latest.zip"
        try:
            self.events.put(("status", "Fetching latest Severed Chains release..."))
            rel = fetch_json(SC_GITHUB_LATEST_API, timeout=12.0)
            win_asset = None
            for a in rel.get("assets") or []:
                nm = str(a.get("name") or "").lower()
                if nm.endswith(".zip") and ("win" in nm or "windows" in nm or "x64" in nm):
                    win_asset = a
                    break
            if not win_asset:
                raise RuntimeError("Could not find Windows zip in Severed Chains releases. Opening browser page.")
            self.events.put(("log", f"[engine] Downloading {win_asset['name']}..."))
            self._download_file(win_asset["browser_download_url"], tmp_zip, "Severed Chains")
            self.events.put(("status", "Extracting Severed Chains..."))
            self._extract_zip_safe(tmp_zip, sc_dir, "Extracting Engine")
            self.events.put(("done", "Severed Chains engine installed!"))
        except Exception as exc:
            self.events.put(("error", str(exc)))
        finally:
            tmp_zip.unlink(missing_ok=True)

    def start_mod_install(self) -> None:
        if self.busy:
            return
        sc_dir = Path(self.sc_dir_var.get().strip())
        if not self.install_jar_var.get() and not self.install_voices_var.get():
            messagebox.showwarning(APP_TITLE, "Select at least one component on the Mods tab.")
            return
        self._save_prefs()
        self.cancel_flag.clear()
        self.busy = True
        self.btn_cancel.configure(state="normal")
        self.btn_quick_install.configure(state="disabled")
        threading.Thread(
            target=self._mod_install_worker,
            args=(sc_dir, self.install_jar_var.get(), self.install_voices_var.get(), self.local_zip_var.get().strip()),
            daemon=True,
        ).start()

    def _find_asset(self, name: str) -> dict[str, Any] | None:
        if not self.latest_release:
            return None
        for a in self.latest_release.get("assets") or []:
            if a.get("name") == name:
                return a
        return None

    def _download_file(self, url: str, dest: Path, label: str) -> None:
        tmp = dest.with_suffix(dest.suffix + ".part")
        req = urllib.request.Request(url, headers={"User-Agent": f"LoD-Reborn-Launcher/{APP_VERSION}"})
        start = time.time()
        downloaded = 0
        with urllib.request.urlopen(req, timeout=30) as resp, tmp.open("wb") as out:
            total = int(resp.headers.get("Content-Length") or 0)
            while True:
                if self.cancel_flag.is_set():
                    out.close()
                    tmp.unlink(missing_ok=True)
                    raise RuntimeError("Cancelled by user.")
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                downloaded += len(chunk)
                elapsed = max(0.05, time.time() - start)
                speed = downloaded / elapsed
                if total > 0:
                    pct = (downloaded / total) * 100.0
                    eta = (total - downloaded) / max(1.0, speed)
                    self.events.put(("progress", (pct, f"{label}: {downloaded/1048576:.1f}/{total/1048576:.1f} MB ({speed/1048576:.1f} MB/s, ETA {eta:.0f}s)")))
                else:
                    self.events.put(("progress", (0.0, f"{label}: {downloaded/1048576:.1f} MB")))
        tmp.replace(dest)

    def _extract_zip_safe(self, zip_path: Path, target_dir: Path, label: str) -> int:
        target_dir.mkdir(parents=True, exist_ok=True)
        root_resolved = target_dir.resolve()
        with zipfile.ZipFile(zip_path, "r") as zf:
            members = [m for m in zf.infolist() if not m.is_dir()]
            total = max(1, len(members))
            for idx, member in enumerate(members, 1):
                if self.cancel_flag.is_set():
                    raise RuntimeError("Cancelled by user.")
                out_path = (root_resolved / member.filename).resolve()
                if not out_path.is_relative_to(root_resolved):
                    raise RuntimeError(f"Unsafe archive path rejected: {member.filename}")
                out_path.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member, "r") as src, out_path.open("wb") as dst:
                    shutil.copyfileobj(src, dst, length=256 * 1024)
                if idx == 1 or idx % 50 == 0 or idx == total:
                    pct = (idx / total) * 100.0
                    self.events.put(("progress", (pct, f"{label}: {idx:,}/{total:,} ({pct:.1f}%)")))
            return total

    def _verify_sha256(self, file_path: Path, asset_name: str) -> None:
        m_asset = self._find_asset("release_manifest.json")
        if not m_asset:
            return
        try:
            manifest = fetch_json(m_asset["browser_download_url"], timeout=12.0)
            expected = str(((manifest.get("assets") or {}).get(asset_name) or {}).get("sha256") or "").lower()
            if not expected:
                return
            self.events.put(("status", f"Verifying {asset_name}..."))
            actual = sha256_file(file_path)
            if actual != expected:
                raise RuntimeError(f"Checksum mismatch for {asset_name}.")
            self.events.put(("log", f"[verify] SHA-256 OK ({actual[:12]}...)"))
        except RuntimeError:
            raise
        except Exception:
            pass

    def _mod_install_worker(self, sc_dir: Path, do_jar: bool, do_voices: bool, local_zip_str: str) -> None:
        dl_dir = Path(os.environ.get("TEMP") or Path.home()) / "lod_reborn_dl"
        try:
            mods_dir = sc_dir / "mods"
            voices_dir = mods_dir / "lod_ai_voice" / "voices"
            mods_dir.mkdir(parents=True, exist_ok=True)
            voices_dir.mkdir(parents=True, exist_ok=True)

            ver = APP_VERSION
            if self.latest_release and self.latest_release.get("tag_name"):
                tag = str(self.latest_release["tag_name"])
                if is_newer_version(tag, APP_VERSION):
                    ver = tag.lstrip("vV")

            if do_jar:
                self.events.put(("status", "Installing Java mod (lod_ai_voice.jar)..."))
                remote_jar = self._find_asset(JAR_NAME)
                local_jar = find_local_jar()
                dst_jar = mods_dir / JAR_NAME
                if remote_jar and (not local_jar or (self.latest_release and is_newer_version(str(self.latest_release.get("tag_name", "")), APP_VERSION))):
                    dl_dir.mkdir(parents=True, exist_ok=True)
                    tmp_jar = dl_dir / JAR_NAME
                    try:
                        self._download_file(remote_jar["browser_download_url"], tmp_jar, "Mod JAR")
                        self._verify_sha256(tmp_jar, JAR_NAME)
                        shutil.copy2(tmp_jar, dst_jar)
                        self.events.put(("log", f"[mod] Downloaded & installed {dst_jar}"))
                    finally:
                        tmp_jar.unlink(missing_ok=True)
                elif local_jar:
                    shutil.copy2(local_jar, dst_jar)
                    self.events.put(("log", f"[mod] Installed bundled {local_jar.name} -> {dst_jar}"))
                else:
                    raise RuntimeError(f"Could not find {JAR_NAME} locally or in GitHub Releases.")

            if do_voices:
                zip_path: Path | None = None
                cleanup = False
                if local_zip_str and Path(local_zip_str).is_file():
                    zip_path = Path(local_zip_str)
                    self.events.put(("log", f"[voices] Using local archive: {zip_path.name}"))
                else:
                    remote_zip = self._find_asset(VOICE_ARCHIVE_NAME)
                    if not remote_zip:
                        try:
                            self.latest_release = fetch_json(GITHUB_LATEST_API)
                            remote_zip = self._find_asset(VOICE_ARCHIVE_NAME)
                        except Exception:
                            remote_zip = None
                    if not remote_zip:
                        raise RuntimeError(f"'{VOICE_ARCHIVE_NAME}' not found locally or in GitHub Releases.")
                    dl_dir.mkdir(parents=True, exist_ok=True)
                    zip_path = dl_dir / VOICE_ARCHIVE_NAME
                    cleanup = True
                    self.events.put(("status", "Downloading full 4-disc voice pack..."))
                    self._download_file(remote_zip["browser_download_url"], zip_path, "Voice Pack")

                try:
                    if cleanup:
                        self._verify_sha256(zip_path, VOICE_ARCHIVE_NAME)
                    self.events.put(("status", "Extracting voice pack..."))
                    n = self._extract_zip_safe(zip_path, voices_dir, "Extracting Voices")
                    self.events.put(("log", f"[voices] Extracted {n:,} files -> {voices_dir}"))
                finally:
                    if cleanup and zip_path.is_file():
                        zip_path.unlink(missing_ok=True)

            ver_file = mods_dir / "lod_ai_voice" / "installed_version.json"
            ver_file.write_text(
                json.dumps({"version": ver, "repo": GITHUB_REPO, "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, indent=2) + "\n",
                encoding="utf-8",
            )
            self.events.put(("progress", (100.0, "Complete!")))
            self.events.put(("done", f"Installed / updated to v{ver}!"))
        except Exception as exc:
            self.events.put(("error", str(exc)))

    def _launch_game(self) -> None:
        sc_dir = Path(self.sc_dir_var.get().strip())
        env = os.environ.copy()
        if self.debug_log_var.get():
            env["LOD_VOICE_LOG"] = "1"
        for candidate in ("severed-chains.exe", "launch.bat", "launch.cmd"):
            p = sc_dir / candidate
            if p.is_file():
                try:
                    cmd = [str(p)] if p.suffix.lower() == ".exe" else ["cmd", "/c", str(p)]
                    subprocess.Popen(cmd, cwd=str(sc_dir), env=env)
                    self._log(f"[play] Launched {p.name}")
                    return
                except Exception as exc:
                    messagebox.showerror(APP_TITLE, f"Launch failed: {exc}")
                    return
        messagebox.showinfo(APP_TITLE, f"Severed Chains launcher not found in:\n{sc_dir}\n\nUse the Setup & 4 Discs tab.")

    def _poll_events(self) -> None:
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "status":
                    self.status_var.set(payload)
                elif kind == "log":
                    self._log(payload)
                elif kind == "progress":
                    pct, detail = payload
                    self.progress_pct_var.set(pct)
                    self.progress_detail_var.set(detail)
                elif kind == "state":
                    st = payload
                    if st["sc_ok"]:
                        self.engine_status_var.set(f"Ready ({self.sc_dir_var.get().strip()})")
                        self.lbl_engine.configure(fg=ACCENT_GREEN)
                    else:
                        self.engine_status_var.set("Not detected — configure in Setup & 4 Discs")
                        self.lbl_engine.configure(fg=ACCENT_GOLD)
                    found_n = sum(1 for x in st["discs"] if x)
                    if found_n == 4:
                        self.discs_status_var.set(f"All 4 discs detected ({st['disc_files']} image files)")
                        self.lbl_discs.configure(fg=ACCENT_GREEN)
                    else:
                        self.discs_status_var.set(f"{found_n}/4 discs detected ({st['disc_files']} image files)")
                        self.lbl_discs.configure(fg=ACCENT_GOLD)
                    if st["jar_ok"] and st["mp3_count"] > 0:
                        ver = f" v{st['installed_version']}" if st["installed_version"] else ""
                        self.mod_status_var.set(f"Installed{ver} ({st['mp3_count']:,} MP3s, {st['index_keys']:,} index keys)")
                        self.lbl_mod.configure(fg=ACCENT_GREEN)
                    else:
                        self.mod_status_var.set("Not installed yet — click Install / Update Mod")
                        self.lbl_mod.configure(fg=ACCENT_GOLD)
                elif kind == "update_ok":
                    self.latest_release = payload
                    tag = str(payload.get("tag_name") or "").strip()
                    if tag and is_newer_version(tag, APP_VERSION):
                        self.update_badge_var.set(f"Update: {tag}")
                        self.lbl_sidebar_update.configure(fg=ACCENT_GOLD)
                        self.update_detail_var.set(f"Update available: {tag} (current v{APP_VERSION})")
                        self._log(f"[update] New release available: {tag}")
                    elif tag:
                        self.update_badge_var.set(f"Up to date ({tag})")
                        self.lbl_sidebar_update.configure(fg=ACCENT_GREEN)
                        self.update_detail_var.set(f"Up to date ({tag})")
                    else:
                        self.update_badge_var.set(f"v{APP_VERSION}")
                elif kind == "update_err":
                    self.update_badge_var.set(f"v{APP_VERSION} ({payload})")
                    self.lbl_sidebar_update.configure(fg=FG_MUTED)
                    self.update_detail_var.set(f"Launcher v{APP_VERSION} ({payload})")
                elif kind == "done":
                    self.busy = False
                    self.btn_cancel.configure(state="disabled")
                    self.btn_quick_install.configure(state="normal")
                    self.status_var.set(payload)
                    self._log(f"[done] {payload}")
                    self.refresh_state_async()
                elif kind == "error":
                    self.busy = False
                    self.btn_cancel.configure(state="disabled")
                    self.btn_quick_install.configure(state="normal")
                    self.status_var.set("Stopped.")
                    self._log(f"[ERROR] {payload}")
                    if "Cancelled" not in payload:
                        messagebox.showerror(APP_TITLE, payload)
                    self.refresh_state_async()
        except queue.Empty:
            pass
        self.after(80, self._poll_events)


def main() -> int:
    app = LoDRebornApp()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
