"""Custom GUI Installer & Updater for The Legend of Dragoon: Severed Chains AI Voice Mod.

Features:
  - Bundled dark fantasy UI (no extra runtime dependencies beyond Python stdlib + optional requests).
  - Embeds / locates lod_ai_voice.jar automatically and detects Severed Chains installations.
  - Checks GitHub Releases (angelicrequiem/LoD) for updates automatically on launch.
  - Streams large voice pack archives with a live download bar (MB, speed, ETA, Cancel support)
    or installs instantly from a local/bundled lod_ai_voice_voices_full.zip.
  - Verifies installed MP3 count and voice_index.tsv integrity after extraction.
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

APP_NAME = "LoD: Severed Chains — AI Voice Mod Installer"
MOD_VERSION = "1.0.0"
GITHUB_REPO = "angelicrequiem/LoD"
GITHUB_LATEST_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
GITHUB_RELEASES_URL = f"https://github.com/{GITHUB_REPO}/releases"
VOICE_ARCHIVE_NAME = "lod_ai_voice_voices_full.zip"
JAR_NAME = "lod_ai_voice.jar"

# Theme palette (Legend of Dragoon obsidian, crimson & warm gold)
BG_DARK = "#121016"
BG_CARD = "#1c1822"
BG_INPUT = "#26202e"
FG_TEXT = "#f2ecf7"
FG_MUTED = "#a99db8"
ACCENT_RED = "#c93838"
ACCENT_RED_HOVER = "#df4a4a"
ACCENT_GOLD = "#e0b354"
ACCENT_GREEN = "#4ec978"
ACCENT_BLUE = "#5ca4e6"
BORDER = "#332b3d"


def _settings_path() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "LoD-AI-Voice" / "installer_settings.json"


def load_settings() -> dict[str, Any]:
    p = _settings_path()
    defaults: dict[str, Any] = {
        "check_updates_on_launch": True,
        "last_sc_dir": "",
    }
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


def resource_base_dir() -> Path:
    """When frozen with PyInstaller, _MEIPASS holds bundled resources."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parent.parent


def exe_or_script_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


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


def detect_severed_chains_dir(saved_dir: str = "") -> str:
    candidates: list[Path] = []
    if saved_dir:
        candidates.append(Path(saved_dir))
    candidates.extend([
        Path(r"C:\Recomp Library\severed-chains"),
        Path(r"C:\Games\severed-chains"),
        Path.home() / "Games" / "severed-chains",
        Path.home() / "Desktop" / "severed-chains",
        exe_or_script_dir(),
        exe_or_script_dir().parent,
    ])
    for c in candidates:
        if _looks_like_sc_dir(c):
            return str(c)
    return saved_dir or r"C:\Recomp Library\severed-chains"


def _looks_like_sc_dir(path: Path) -> bool:
    if not path.is_dir():
        return False
    if any(path.glob("lod-game-*.jar")):
        return True
    if (path / "mods").is_dir() and (path / "jdk25").is_dir():
        return True
    return False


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


def find_local_voice_archive() -> Path | None:
    for p in (
        exe_or_script_dir() / VOICE_ARCHIVE_NAME,
        resource_base_dir() / "build" / "release" / VOICE_ARCHIVE_NAME,
        resource_base_dir() / "bundled" / VOICE_ARCHIVE_NAME,
        Path.cwd() / VOICE_ARCHIVE_NAME,
    ):
        if p.is_file():
            return p
    return None


def inspect_installed_mod(sc_dir: Path) -> dict[str, Any]:
    jar = sc_dir / "mods" / JAR_NAME
    voices_dir = sc_dir / "mods" / "lod_ai_voice" / "voices"
    tsv = voices_dir / "voice_index.tsv"
    ver_file = sc_dir / "mods" / "lod_ai_voice" / "installed_version.json"
    info: dict[str, Any] = {
        "jar_exists": jar.is_file(),
        "tsv_exists": tsv.is_file(),
        "mp3_count": 0,
        "index_keys": 0,
        "installed_version": "",
    }
    if voices_dir.is_dir():
        info["mp3_count"] = sum(1 for _ in voices_dir.rglob("*.mp3"))
    if tsv.is_file():
        try:
            with tsv.open("r", encoding="utf-8", errors="ignore") as f:
                info["index_keys"] = sum(1 for ln in f if ln.strip() and not ln.startswith("#"))
        except Exception:
            pass
    if ver_file.is_file():
        try:
            vdata = json.loads(ver_file.read_text(encoding="utf-8"))
            info["installed_version"] = str(vdata.get("version", ""))
        except Exception:
            pass
    return info


def fetch_latest_release(timeout: float = 8.0) -> dict[str, Any]:
    req = urllib.request.Request(
        GITHUB_LATEST_API,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"LoD-AI-Voice-Installer/{MOD_VERSION}",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


class LoDInstallerApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(APP_NAME)
        self.geometry("760x620")
        self.minsize(700, 580)
        self.configure(bg=BG_DARK)

        self.settings = load_settings()
        self.events: queue.Queue[tuple[str, Any]] = queue.Queue()
        self.cancel_flag = threading.Event()
        self.busy = False
        self.latest_release: dict[str, Any] | None = None

        self.sc_dir_var = tk.StringVar(value=detect_severed_chains_dir(self.settings.get("last_sc_dir", "")))
        self.local_zip_var = tk.StringVar(value="")
        found_zip = find_local_voice_archive()
        if found_zip:
            self.local_zip_var.set(str(found_zip))

        self.install_jar_var = tk.BooleanVar(value=True)
        self.install_voices_var = tk.BooleanVar(value=True)
        self.check_updates_var = tk.BooleanVar(value=bool(self.settings.get("check_updates_on_launch", True)))

        self.update_status_var = tk.StringVar(value=f"Installed installer version: v{MOD_VERSION}")
        self.current_status_var = tk.StringVar(value="Ready.")
        self.progress_detail_var = tk.StringVar(value="")
        self.progress_pct_var = tk.DoubleVar(value=0.0)
        self.sc_status_var = tk.StringVar(value="")

        self._configure_styles()
        self._build_ui()
        self._refresh_sc_status()

        self.after(80, self._poll_events)
        if self.check_updates_var.get():
            self.after(250, self.check_for_updates_async)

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
            thickness=18,
        )

    def _build_ui(self) -> None:
        # Header banner
        header = tk.Frame(self, bg="#18121e", height=86, highlightthickness=1, highlightbackground=BORDER)
        header.pack(fill="x")
        header.pack_propagate(False)

        left = tk.Frame(header, bg="#18121e")
        left.pack(side="left", padx=22, pady=14)
        tk.Label(
            left,
            text="THE LEGEND OF DRAGOON",
            font=("Georgia", 18, "bold"),
            fg=ACCENT_GOLD,
            bg="#18121e",
        ).pack(anchor="w")
        tk.Label(
            left,
            text=f"Severed Chains AI Voice Mod — Installer & Updater (v{MOD_VERSION})",
            font=("Segoe UI", 10),
            fg=FG_MUTED,
            bg="#18121e",
        ).pack(anchor="w")

        right = tk.Frame(header, bg="#18121e")
        right.pack(side="right", padx=20, pady=16)
        self.btn_update = tk.Button(
            right,
            text="Check for Updates",
            command=self.check_for_updates_async,
            bg=BG_INPUT,
            fg=FG_TEXT,
            activebackground="#352c40",
            activeforeground=FG_TEXT,
            relief="flat",
            padx=12,
            pady=6,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
        )
        self.btn_update.pack(anchor="e")
        self.lbl_update = tk.Label(
            right,
            textvariable=self.update_status_var,
            font=("Segoe UI", 8),
            fg=FG_MUTED,
            bg="#18121e",
        )
        self.lbl_update.pack(anchor="e", pady=(4, 0))

        body = tk.Frame(self, bg=BG_DARK)
        body.pack(fill="both", expand=True, padx=22, pady=16)

        # Card 1: Severed Chains Folder
        c1 = self._card(body, "1. Severed Chains Installation Folder")
        row1 = tk.Frame(c1, bg=BG_CARD)
        row1.pack(fill="x", pady=(4, 4))
        tk.Entry(
            row1,
            textvariable=self.sc_dir_var,
            bg=BG_INPUT,
            fg=FG_TEXT,
            insertbackground=FG_TEXT,
            relief="flat",
            font=("Consolas", 10),
        ).pack(side="left", fill="x", expand=True, ipady=6, padx=(0, 8))
        tk.Button(
            row1,
            text="Browse...",
            command=self._browse_sc_dir,
            bg=BG_INPUT,
            fg=FG_TEXT,
            activebackground="#352c40",
            activeforeground=FG_TEXT,
            relief="flat",
            padx=12,
            pady=5,
            cursor="hand2",
            font=("Segoe UI", 9),
        ).pack(side="right")

        self.lbl_sc_status = tk.Label(
            c1,
            textvariable=self.sc_status_var,
            font=("Segoe UI", 9),
            fg=FG_MUTED,
            bg=BG_CARD,
            anchor="w",
        )
        self.lbl_sc_status.pack(fill="x")

        # Card 2: Components & Voice Pack Source
        c2 = self._card(body, "2. Components to Install")
        tk.Checkbutton(
            c2,
            text="Java Mod (lod_ai_voice.jar) — Cut-level lookup, loudness normalization, F8 replay hotkey",
            variable=self.install_jar_var,
            bg=BG_CARD,
            fg=FG_TEXT,
            selectcolor=BG_INPUT,
            activebackground=BG_CARD,
            activeforeground=FG_TEXT,
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(2, 2))

        tk.Checkbutton(
            c2,
            text="Full 4-Disc AI Voice Pack (8,700 MP3s + 90,592 index keys, ~583 MB)",
            variable=self.install_voices_var,
            bg=BG_CARD,
            fg=FG_TEXT,
            selectcolor=BG_INPUT,
            activebackground=BG_CARD,
            activeforeground=FG_TEXT,
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(2, 6))

        src_lbl = tk.Label(
            c2,
            text="Voice Pack Archive (.zip) — leave blank to download automatically from GitHub Releases:",
            font=("Segoe UI", 8),
            fg=FG_MUTED,
            bg=BG_CARD,
        )
        src_lbl.pack(anchor="w")

        row2 = tk.Frame(c2, bg=BG_CARD)
        row2.pack(fill="x", pady=(3, 4))
        tk.Entry(
            row2,
            textvariable=self.local_zip_var,
            bg=BG_INPUT,
            fg=FG_TEXT,
            insertbackground=FG_TEXT,
            relief="flat",
            font=("Consolas", 9),
        ).pack(side="left", fill="x", expand=True, ipady=5, padx=(0, 8))
        tk.Button(
            row2,
            text="Choose Zip...",
            command=self._browse_voice_zip,
            bg=BG_INPUT,
            fg=FG_TEXT,
            activebackground="#352c40",
            activeforeground=FG_TEXT,
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            font=("Segoe UI", 9),
        ).pack(side="right")

        tk.Checkbutton(
            c2,
            text="Check for updates automatically on launch",
            variable=self.check_updates_var,
            command=self._save_prefs,
            bg=BG_CARD,
            fg=FG_MUTED,
            selectcolor=BG_INPUT,
            activebackground=BG_CARD,
            activeforeground=FG_TEXT,
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(4, 0))

        # Card 3: Progress & Log
        c3 = self._card(body, "3. Progress")
        tk.Label(
            c3,
            textvariable=self.current_status_var,
            font=("Segoe UI", 10, "bold"),
            fg=FG_TEXT,
            bg=BG_CARD,
            anchor="w",
        ).pack(fill="x")

        self.progress = ttk.Progressbar(
            c3,
            style="LoD.Horizontal.TProgressbar",
            variable=self.progress_pct_var,
            maximum=100.0,
            mode="determinate",
        )
        self.progress.pack(fill="x", pady=(6, 4))

        tk.Label(
            c3,
            textvariable=self.progress_detail_var,
            font=("Consolas", 8),
            fg=ACCENT_GOLD,
            bg=BG_CARD,
            anchor="w",
        ).pack(fill="x", pady=(0, 6))

        self.log_box = tk.Text(
            c3,
            height=7,
            bg="#100d14",
            fg="#cfc5dc",
            font=("Consolas", 8),
            relief="flat",
            state="disabled",
            wrap="word",
        )
        self.log_box.pack(fill="both", expand=True)

        # Action bar
        footer = tk.Frame(self, bg=BG_DARK)
        footer.pack(fill="x", padx=22, pady=(0, 18))

        self.btn_install = tk.Button(
            footer,
            text="Install / Update Mod",
            command=self.start_install,
            bg=ACCENT_RED,
            fg="#ffffff",
            activebackground=ACCENT_RED_HOVER,
            activeforeground="#ffffff",
            relief="flat",
            padx=20,
            pady=10,
            cursor="hand2",
            font=("Segoe UI", 10, "bold"),
        )
        self.btn_install.pack(side="left")

        self.btn_cancel = tk.Button(
            footer,
            text="Cancel",
            command=self.cancel_install,
            bg=BG_INPUT,
            fg=FG_TEXT,
            activebackground="#3a3047",
            activeforeground=FG_TEXT,
            relief="flat",
            padx=14,
            pady=10,
            state="disabled",
            font=("Segoe UI", 10),
        )
        self.btn_cancel.pack(side="left", padx=(10, 0))

        self.btn_launch = tk.Button(
            footer,
            text="Launch Severed Chains",
            command=self._launch_game,
            bg=BG_INPUT,
            fg=ACCENT_GOLD,
            activebackground="#352c40",
            activeforeground=ACCENT_GOLD,
            relief="flat",
            padx=16,
            pady=10,
            cursor="hand2",
            font=("Segoe UI", 10, "bold"),
        )
        self.btn_launch.pack(side="right")

        tk.Button(
            footer,
            text="GitHub",
            command=lambda: webbrowser.open(f"https://github.com/{GITHUB_REPO}"),
            bg=BG_DARK,
            fg=FG_MUTED,
            activebackground=BG_DARK,
            activeforeground=FG_TEXT,
            relief="flat",
            padx=10,
            pady=10,
            cursor="hand2",
            font=("Segoe UI", 9, "underline"),
        ).pack(side="right", padx=(0, 8))

    def _card(self, parent: tk.Widget, title: str) -> tk.Frame:
        outer = tk.Frame(parent, bg=BG_CARD, highlightthickness=1, highlightbackground=BORDER)
        outer.pack(fill="x", pady=(0, 12))
        tk.Label(
            outer,
            text=title,
            font=("Segoe UI", 10, "bold"),
            fg=ACCENT_GOLD,
            bg=BG_CARD,
        ).pack(anchor="w", padx=14, pady=(10, 4))
        inner = tk.Frame(outer, bg=BG_CARD)
        inner.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        return inner

    def _log(self, msg: str) -> None:
        self.log_box.configure(state="normal")
        self.log_box.insert("end", msg + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _save_prefs(self) -> None:
        self.settings["check_updates_on_launch"] = bool(self.check_updates_var.get())
        self.settings["last_sc_dir"] = self.sc_dir_var.get().strip()
        save_settings(self.settings)

    def _browse_sc_dir(self) -> None:
        chosen = filedialog.askdirectory(initialdir=self.sc_dir_var.get() or "C:\\")
        if chosen:
            self.sc_dir_var.set(chosen)
            self._save_prefs()
            self._refresh_sc_status()

    def _browse_voice_zip(self) -> None:
        chosen = filedialog.askopenfilename(
            title="Select LoD AI Voice Pack Archive",
            filetypes=[("ZIP archives", "*.zip"), ("All files", "*.*")],
        )
        if chosen:
            self.local_zip_var.set(chosen)

    def _refresh_sc_status(self) -> None:
        sc_dir = Path(self.sc_dir_var.get().strip())
        if not sc_dir.is_dir():
            self.sc_status_var.set("Folder not found. Select your Severed Chains directory.")
            self.lbl_sc_status.configure(fg="#e07070")
            return
        info = inspect_installed_mod(sc_dir)
        valid = _looks_like_sc_dir(sc_dir)
        jar_txt = "JAR installed" if info["jar_exists"] else "JAR missing"
        ver_txt = f" (v{info['installed_version']})" if info["installed_version"] else ""
        voice_txt = f"{info['mp3_count']:,} MP3s / {info['index_keys']:,} index keys"
        if valid:
            self.sc_status_var.set(f"Detected Severed Chains — {jar_txt}{ver_txt}, {voice_txt}")
            self.lbl_sc_status.configure(fg=ACCENT_GREEN if info["jar_exists"] and info["mp3_count"] else ACCENT_GOLD)
        else:
            self.sc_status_var.set(f"Warning: lod-game-*.jar not found here — {jar_txt}, {voice_txt}")
            self.lbl_sc_status.configure(fg=ACCENT_GOLD)

    def check_for_updates_async(self) -> None:
        self.update_status_var.set("Checking GitHub for updates...")
        self.lbl_update.configure(fg=ACCENT_BLUE)
        threading.Thread(target=self._update_check_worker, daemon=True).start()

    def _update_check_worker(self) -> None:
        try:
            rel = fetch_latest_release()
            tag = str(rel.get("tag_name") or "").strip()
            assets = rel.get("assets") or []
            self.events.put(("update_ok", (tag, rel, len(assets))))
        except urllib.error.HTTPError as err:
            if err.code == 404:
                self.events.put(("update_none", "No GitHub Release published yet"))
            else:
                self.events.put(("update_err", f"Update check HTTP {err.code}"))
        except Exception:
            self.events.put(("update_err", "Offline / update check unavailable"))

    def start_install(self) -> None:
        if self.busy:
            return
        sc_dir = Path(self.sc_dir_var.get().strip())
        if not self.sc_dir_var.get().strip():
            messagebox.showerror(APP_NAME, "Please select your Severed Chains installation folder.")
            return
        if not self.install_jar_var.get() and not self.install_voices_var.get():
            messagebox.showwarning(APP_NAME, "Select at least one component to install.")
            return

        self._save_prefs()
        self.cancel_flag.clear()
        self.busy = True
        self.btn_install.configure(state="disabled")
        self.btn_cancel.configure(state="normal")
        self.progress_pct_var.set(0.0)
        self.progress_detail_var.set("")

        t = threading.Thread(
            target=self._install_worker,
            args=(
                sc_dir,
                self.install_jar_var.get(),
                self.install_voices_var.get(),
                self.local_zip_var.get().strip(),
            ),
            daemon=True,
        )
        t.start()

    def cancel_install(self) -> None:
        self.cancel_flag.set()
        self.events.put(("status", "Cancelling..."))

    def _find_release_asset(self, asset_name: str) -> dict[str, Any] | None:
        if not self.latest_release:
            return None
        for a in self.latest_release.get("assets") or []:
            if a.get("name") == asset_name:
                return a
        return None

    def _download_file(self, url: str, dest: Path, label: str) -> None:
        tmp = dest.with_suffix(dest.suffix + ".part")
        req = urllib.request.Request(url, headers={"User-Agent": f"LoD-AI-Voice-Installer/{MOD_VERSION}"})
        start = time.time()
        downloaded = 0
        with urllib.request.urlopen(req, timeout=30) as resp, tmp.open("wb") as out:
            total = int(resp.headers.get("Content-Length") or 0)
            while True:
                if self.cancel_flag.is_set():
                    out.close()
                    tmp.unlink(missing_ok=True)
                    raise RuntimeError("Cancelled by user.")
                chunk = resp.read(1024 * 256)
                if not chunk:
                    break
                out.write(chunk)
                downloaded += len(chunk)
                elapsed = max(0.05, time.time() - start)
                speed = downloaded / elapsed
                if total > 0:
                    pct = (downloaded / total) * 100.0
                    eta = (total - downloaded) / max(1.0, speed)
                    detail = (
                        f"{label}: {downloaded / 1048576:.1f} / {total / 1048576:.1f} MB "
                        f"({pct:.1f}%) — {speed / 1048576:.1f} MB/s — ETA {eta:.0f}s"
                    )
                    self.events.put(("progress", (pct, detail)))
                else:
                    detail = f"{label}: {downloaded / 1048576:.1f} MB — {speed / 1048576:.1f} MB/s"
                    self.events.put(("progress", (0.0, detail)))
        tmp.replace(dest)

    def _verify_sha256_if_listed(self, file_path: Path, asset_name: str) -> None:
        manifest_asset = self._find_release_asset("release_manifest.json")
        if not manifest_asset:
            return
        try:
            req = urllib.request.Request(
                manifest_asset["browser_download_url"],
                headers={"User-Agent": f"LoD-AI-Voice-Installer/{MOD_VERSION}"},
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                manifest = json.loads(resp.read().decode("utf-8"))
            expected = str(((manifest.get("assets") or {}).get(asset_name) or {}).get("sha256") or "").lower()
            if not expected:
                return
            self.events.put(("status", f"Verifying {asset_name} checksum..."))
            h = hashlib.sha256()
            with file_path.open("rb") as f:
                while True:
                    chunk = f.read(1024 * 1024)
                    if not chunk:
                        break
                    h.update(chunk)
            actual = h.hexdigest().lower()
            if actual != expected:
                raise RuntimeError(
                    f"Checksum mismatch for {asset_name} (expected {expected[:12]}..., got {actual[:12]}...)."
                )
            self.events.put(("log", f"[verify] SHA-256 OK for {asset_name} ({actual[:12]}...)"))
        except RuntimeError:
            raise
        except Exception:
            # Non-fatal if manifest couldn't be fetched (e.g. rate limit / transient error)
            pass

    def _extract_voices(self, zip_path: Path, voices_dir: Path) -> int:
        voices_dir.mkdir(parents=True, exist_ok=True)
        root_resolved = voices_dir.resolve()
        with zipfile.ZipFile(zip_path, "r") as zf:
            members = [m for m in zf.infolist() if not m.is_dir()]
            total = max(1, len(members))
            for idx, member in enumerate(members, 1):
                if self.cancel_flag.is_set():
                    raise RuntimeError("Cancelled by user.")
                target_path = (root_resolved / member.filename).resolve()
                if not target_path.is_relative_to(root_resolved):
                    raise RuntimeError(f"Unsafe path in archive rejected: {member.filename}")
                target_path.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member, "r") as src, target_path.open("wb") as dst:
                    shutil.copyfileobj(src, dst, length=256 * 1024)
                if idx == 1 or idx % 50 == 0 or idx == total:
                    pct = (idx / total) * 100.0
                    self.events.put(("progress", (pct, f"Extracting voices: {idx:,} / {total:,} files ({pct:.1f}%)")))
            return total

    def _install_worker(
        self,
        sc_dir: Path,
        do_jar: bool,
        do_voices: bool,
        local_zip_str: str,
    ) -> None:
        temp_dl_dir = Path(os.environ.get("TEMP") or Path.home()) / "lod_ai_voice_dl"
        try:
            mods_dir = sc_dir / "mods"
            voices_dir = mods_dir / "lod_ai_voice" / "voices"
            mods_dir.mkdir(parents=True, exist_ok=True)
            voices_dir.mkdir(parents=True, exist_ok=True)

            installed_ver = MOD_VERSION
            if self.latest_release and self.latest_release.get("tag_name"):
                remote_tag = str(self.latest_release["tag_name"])
                if is_newer_version(remote_tag, MOD_VERSION):
                    installed_ver = remote_tag.lstrip("vV")

            # 1. Install Java Mod JAR
            if do_jar:
                self.events.put(("status", "Installing Java mod (lod_ai_voice.jar)..."))
                self.events.put(("log", "[mod] Resolving lod_ai_voice.jar..."))
                dst_jar = mods_dir / JAR_NAME
                remote_jar = self._find_release_asset(JAR_NAME)
                local_jar = find_local_jar()
                if remote_jar and (
                    not local_jar
                    or (self.latest_release and is_newer_version(str(self.latest_release.get("tag_name", "")), MOD_VERSION))
                ):
                    temp_dl_dir.mkdir(parents=True, exist_ok=True)
                    dl_jar = temp_dl_dir / JAR_NAME
                    try:
                        self._download_file(remote_jar["browser_download_url"], dl_jar, "Downloading JAR")
                        self._verify_sha256_if_listed(dl_jar, JAR_NAME)
                        shutil.copy2(dl_jar, dst_jar)
                        self.events.put(("log", f"[mod] Downloaded & installed {dst_jar}"))
                    finally:
                        dl_jar.unlink(missing_ok=True)
                elif local_jar:
                    shutil.copy2(local_jar, dst_jar)
                    self.events.put(("progress", (100.0, f"Copied {local_jar.name}")))
                    self.events.put(("log", f"[mod] Installed bundled {local_jar} -> {dst_jar}"))
                else:
                    raise RuntimeError(
                        f"Could not find {JAR_NAME} locally or in GitHub Releases ({GITHUB_RELEASES_URL})."
                    )

            # 2. Install Voice Pack
            if do_voices:
                self.events.put(("status", "Preparing AI Voice Pack..."))
                zip_to_extract: Path | None = None
                cleanup_zip = False

                if local_zip_str and Path(local_zip_str).is_file():
                    zip_to_extract = Path(local_zip_str)
                    self.events.put(("log", f"[voices] Using local archive: {zip_to_extract}"))
                else:
                    remote_zip = self._find_release_asset(VOICE_ARCHIVE_NAME)
                    if not remote_zip:
                        try:
                            self.events.put(("log", "[voices] Checking latest GitHub Release for voice pack..."))
                            rel = fetch_latest_release()
                            self.latest_release = rel
                            remote_zip = self._find_release_asset(VOICE_ARCHIVE_NAME)
                        except Exception:
                            remote_zip = None
                    if remote_zip:
                        temp_dl_dir.mkdir(parents=True, exist_ok=True)
                        dl_zip = temp_dl_dir / VOICE_ARCHIVE_NAME
                        self.events.put(("status", "Downloading full 4-disc voice pack..."))
                        self.events.put(("log", f"[voices] Downloading {VOICE_ARCHIVE_NAME} from GitHub Releases..."))
                        self._download_file(remote_zip["browser_download_url"], dl_zip, "Downloading Voices")
                        zip_to_extract = dl_zip
                        cleanup_zip = True
                    else:
                        raise RuntimeError(
                            f"Voice pack archive '{VOICE_ARCHIVE_NAME}' was not found locally or in GitHub Releases.\n"
                            f"Choose your local .zip archive or upload '{VOICE_ARCHIVE_NAME}' to {GITHUB_RELEASES_URL}."
                        )

                try:
                    if zip_to_extract and cleanup_zip:
                        self._verify_sha256_if_listed(zip_to_extract, VOICE_ARCHIVE_NAME)
                    self.events.put(("status", "Extracting voice pack MP3s & index..."))
                    count = self._extract_voices(zip_to_extract, voices_dir)
                    self.events.put(("log", f"[voices] Extracted {count:,} files -> {voices_dir}"))
                finally:
                    if cleanup_zip and zip_to_extract and zip_to_extract.is_file():
                        zip_to_extract.unlink(missing_ok=True)

            # 3. Record version stamp
            ver_file = mods_dir / "lod_ai_voice" / "installed_version.json"
            ver_file.parent.mkdir(parents=True, exist_ok=True)
            ver_file.write_text(
                json.dumps(
                    {
                        "version": installed_ver,
                        "repo": GITHUB_REPO,
                        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    },
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )

            info = inspect_installed_mod(sc_dir)
            self.events.put(("progress", (100.0, f"Done! {info['mp3_count']:,} MP3s & {info['index_keys']:,} index keys ready.")))
            self.events.put(("done", f"Installation complete! (v{installed_ver})"))
        except Exception as exc:
            self.events.put(("error", str(exc)))

    def _launch_game(self) -> None:
        sc_dir = Path(self.sc_dir_var.get().strip())
        for candidate in ("severed-chains.exe", "launch.bat", "launch.cmd"):
            p = sc_dir / candidate
            if p.is_file():
                try:
                    if p.suffix.lower() == ".exe":
                        subprocess.Popen([str(p)], cwd=str(sc_dir))
                    else:
                        subprocess.Popen(["cmd", "/c", str(p)], cwd=str(sc_dir))
                    return
                except Exception as exc:
                    messagebox.showerror(APP_NAME, f"Failed to launch {p.name}: {exc}")
                    return
        messagebox.showinfo(APP_NAME, f"Could not find severed-chains.exe or launch.bat in:\n{sc_dir}")

    def _poll_events(self) -> None:
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "status":
                    self.current_status_var.set(payload)
                elif kind == "log":
                    self._log(payload)
                elif kind == "progress":
                    pct, detail = payload
                    self.progress_pct_var.set(pct)
                    self.progress_detail_var.set(detail)
                elif kind == "update_ok":
                    tag, rel, n_assets = payload
                    self.latest_release = rel
                    if tag and is_newer_version(tag, MOD_VERSION):
                        self.update_status_var.set(f"Update available: {tag} (click Install / Update)")
                        self.lbl_update.configure(fg=ACCENT_GOLD)
                        self._log(f"[update] New version found on GitHub: {tag} ({n_assets} release asset(s))")
                    elif tag:
                        self.update_status_var.set(f"Up to date ({tag})")
                        self.lbl_update.configure(fg=ACCENT_GREEN)
                        self._log(f"[update] Up to date ({tag}).")
                    else:
                        self.update_status_var.set("Connected to GitHub Releases")
                        self.lbl_update.configure(fg=FG_MUTED)
                elif kind == "update_none":
                    self.update_status_var.set(payload)
                    self.lbl_update.configure(fg=FG_MUTED)
                elif kind == "update_err":
                    self.update_status_var.set(payload)
                    self.lbl_update.configure(fg=FG_MUTED)
                elif kind == "done":
                    self.busy = False
                    self.btn_install.configure(state="normal")
                    self.btn_cancel.configure(state="disabled")
                    self.current_status_var.set(payload)
                    self._log(f"[done] {payload}")
                    self._refresh_sc_status()
                elif kind == "error":
                    self.busy = False
                    self.btn_install.configure(state="normal")
                    self.btn_cancel.configure(state="disabled")
                    self.current_status_var.set("Install stopped.")
                    self._log(f"[ERROR] {payload}")
                    self._refresh_sc_status()
                    if "Cancelled" not in payload:
                        messagebox.showerror(APP_NAME, payload)
        except queue.Empty:
            pass
        self.after(80, self._poll_events)


def main() -> int:
    app = LoDInstallerApp()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
