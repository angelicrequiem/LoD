"""Compiles and installs the Severed Chains native Java voice mod (mods/lod_ai_voice.jar)."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MOD_ROOT = PROJECT_ROOT / "mod"
SRC_DIR = MOD_ROOT / "src" / "main" / "java"
RES_DIR = MOD_ROOT / "src" / "main" / "resources"
CLASSES_DIR = PROJECT_ROOT / "build" / "mod_classes"
OUT_JAR = PROJECT_ROOT / "build" / "lod_ai_voice.jar"


def read_version() -> str:
    vf = PROJECT_ROOT / "VERSION"
    if vf.is_file():
        v = vf.read_text(encoding="utf-8").strip()
        if v:
            return v
    return "1.0.0"


def build_mod(install: bool = True) -> Path:
    pack_cfg = json.loads((PROJECT_ROOT / "config" / "pack.json").read_text(encoding="utf-8"))
    sc_dir = Path(pack_cfg["severed_chains_dir"])
    javac = sc_dir / "jdk25" / "bin" / "javac.exe"
    if not javac.is_file():
        raise FileNotFoundError(f"Bundled JDK 25 javac not found: {javac}")

    game_jars = sorted(
        p for p in sc_dir.glob("lod-game-*.jar") if not p.name.endswith("-sources.jar")
    )
    if not game_jars:
        raise FileNotFoundError(f"No lod-game-*.jar found in {sc_dir}")

    lib_jars = sorted((sc_dir / "libs").glob("*.jar"))
    classpath = ";".join(str(p) for p in [game_jars[0], *lib_jars])

    java_files = sorted(SRC_DIR.rglob("*.java"))
    if not java_files:
        raise RuntimeError(f"No Java sources found in {SRC_DIR}")

    if CLASSES_DIR.exists():
        shutil.rmtree(CLASSES_DIR)
    CLASSES_DIR.mkdir(parents=True, exist_ok=True)

    cmd = [
        str(javac),
        "--release",
        "21",
        "-encoding",
        "UTF-8",
        "-cp",
        classpath,
        "-d",
        str(CLASSES_DIR),
        *[str(p) for p in java_files],
    ]
    print(f"[mod] Compiling {len(java_files)} Java source(s) with {javac.name}...", flush=True)
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        print(proc.stdout)
        print(proc.stderr, file=sys.stderr)
        raise SystemExit(f"javac failed with exit code {proc.returncode}")

    # Copy resources (lod_ai_voice/lang/en.lang)
    if RES_DIR.is_dir():
        for res in RES_DIR.rglob("*"):
            if res.is_file():
                rel = res.relative_to(RES_DIR)
                dst = CLASSES_DIR / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(res, dst)

    version = read_version()
    ver_out = CLASSES_DIR / "lod_ai_voice" / "version.txt"
    ver_out.parent.mkdir(parents=True, exist_ok=True)
    ver_out.write_text(version + "\n", encoding="utf-8")

    OUT_JAR.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUT_JAR, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        manifest = f"Manifest-Version: 1.0\nImplementation-Title: Legend of Dragoon AI Voice Mod\nImplementation-Version: {version}\n"
        zf.writestr("META-INF/MANIFEST.MF", manifest)
        for item in sorted(CLASSES_DIR.rglob("*")):
            if item.is_file():
                zf.write(item, item.relative_to(CLASSES_DIR).as_posix())

    print(f"[mod] Built {OUT_JAR} ({OUT_JAR.stat().st_size:,} bytes)", flush=True)

    if install:
        dst_jar = Path(pack_cfg["mod_jar_path"])
        dst_jar.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(OUT_JAR, dst_jar)
        voices_dir = Path(pack_cfg["install_dir"])
        voices_dir.mkdir(parents=True, exist_ok=True)
        print(f"[mod] Installed -> {dst_jar}", flush=True)

    return OUT_JAR


if __name__ == "__main__":
    build_mod(install="--no-install" not in sys.argv)
