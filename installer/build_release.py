"""Builds release artifacts for GitHub Releases & the custom installer:
  - build/release/lod_ai_voice.jar
  - build/release/lod_ai_voice_voices_full.zip  (8,700 MP3s + voice_index.tsv, ZIP_STORED for fast extraction)
  - build/release/release_manifest.json         (version, sizes, SHA-256 checksums)
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
import time
import zipfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from mod.build_mod import build_mod, read_version

MOD_VERSION = read_version()
VOICE_ARCHIVE_NAME = "lod_ai_voice_voices_full.zip"
JAR_NAME = "lod_ai_voice.jar"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def build_release(include_voices: bool = True) -> None:
    out_dir = PROJECT_ROOT / "build" / "release"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Build fresh Java mod JAR
    jar_path = build_mod(install=False)
    rel_jar = out_dir / JAR_NAME
    shutil.copy2(jar_path, rel_jar)
    print(f"[release] Copied {rel_jar} ({rel_jar.stat().st_size:,} bytes)", flush=True)

    assets = {
        JAR_NAME: {
            "bytes": rel_jar.stat().st_size,
            "sha256": sha256_file(rel_jar),
        }
    }

    # 2. Bundle voice pack archive (ZIP_STORED because MP3s are already compressed -> instant extraction!)
    if include_voices:
        voices_dir = PROJECT_ROOT / "build" / "voices"
        if not voices_dir.is_dir():
            raise SystemExit(f"Voices directory missing: {voices_dir}")
        rel_zip = out_dir / VOICE_ARCHIVE_NAME
        files = sorted(
            p for p in voices_dir.rglob("*")
            if p.is_file() and (p.suffix.lower() == ".mp3" or p.name == "voice_index.tsv")
        )
        print(f"[release] Packaging {len(files):,} voice files -> {rel_zip}...", flush=True)
        t0 = time.time()
        with zipfile.ZipFile(rel_zip, "w", compression=zipfile.ZIP_STORED) as zf:
            for p in files:
                zf.write(p, p.relative_to(voices_dir).as_posix())
        elapsed = time.time() - t0
        size_mb = rel_zip.stat().st_size / 1048576.0
        print(f"[release] Built {rel_zip.name} ({size_mb:.1f} MB in {elapsed:.1f}s)", flush=True)
        assets[VOICE_ARCHIVE_NAME] = {
            "bytes": rel_zip.stat().st_size,
            "sha256": sha256_file(rel_zip),
            "files": len(files),
        }

    manifest = {
        "version": MOD_VERSION,
        "repo": "angelicrequiem/LoD",
        "built_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "assets": assets,
    }
    manifest_path = out_dir / "release_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"[release] Wrote {manifest_path}", flush=True)


if __name__ == "__main__":
    build_release(include_voices="--no-voices" not in sys.argv)
