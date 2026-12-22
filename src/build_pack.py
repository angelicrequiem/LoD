"""CLI entrypoint for building, auditioning, generating, and installing the Legend of Dragoon AI Voice Pack."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

try:
    from dotenv import load_dotenv

    load_dotenv(PROJECT_ROOT / ".env")
except ImportError:
    pass

from src.cast_director import direct_manifest
from src.lod_spec import extract_manifest, fnv1a64_hex
from src.tts_gemini import GeminiVoiceEngine, apply_pronunciations, check_mp3_header, line_cache_signature


def load_configs() -> tuple[dict[str, Any], dict[str, Any]]:
    pack_cfg = json.loads((PROJECT_ROOT / "config" / "pack.json").read_text(encoding="utf-8"))
    cast_cfg = json.loads((PROJECT_ROOT / "config" / "cast.json").read_text(encoding="utf-8"))
    return pack_cfg, cast_cfg


def manifest_path_for(slice_name: str) -> Path:
    return PROJECT_ROOT / "scripts" / f"{slice_name}.json"


def save_manifest(manifest: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _load_or_extract_manifest(slice_name: str, sc_override: str | None = None) -> dict[str, Any]:
    path = manifest_path_for(slice_name)
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    pack_cfg, cast_cfg = load_configs()
    slice_cfg = pack_cfg["slices"].get(slice_name)
    if not slice_cfg:
        raise SystemExit(f"Unknown slice '{slice_name}'. Available: {sorted(pack_cfg['slices'].keys())}")
    sc_dir = sc_override or pack_cfg["severed_chains_dir"]
    manifest = extract_manifest(
        severed_chains_dir=sc_dir,
        cast_cfg=cast_cfg,
        slice_name=slice_name,
        submap_ids=slice_cfg.get("submap_ids"),
        drgn_discs=slice_cfg.get("drgn_discs"),
        include_battle=slice_cfg.get("include_battle", True),
    )
    save_manifest(manifest, path)
    return manifest


def write_voice_index(manifest: dict[str, Any], voices_dir: Path) -> int:
    """Write voice_index.tsv with multi-tier FNV-1a 64-bit hashes matching the LoD Reborn Java voice mod.

    Lookup tiers (highest specificity first):
      0. SM{submap_id:02d}_C{cut:03d}|{speaker_norm}|{full_norm} (exact cut disambiguation)
         SM{submap_id:02d}_C{cut:03d}|{full_norm}
         SM{submap_id:02d}_C{cut:03d}|{speaker_norm}|{first_norm}
         SM{submap_id:02d}_C{cut:03d}|{first_norm}
      1. SM{submap_id:02d}|{speaker_norm}|{full_norm}
      2. SM{submap_id:02d}|{full_norm}  (and SM{submap_id:02d}|{speaker_norm} {full_norm})
      3. SM{submap_id:02d}|{speaker_norm}|{first_norm}
      4. SM{submap_id:02d}|{first_norm}
      5. {speaker_norm}|{full_norm}
      6. {full_norm}  (and {speaker_norm} {full_norm})
    """
    lines_out = [
        "# Legend of Dragoon: LoD Reborn AI Voice Pack Index (FNV-1a 64-bit hex -> relative MP3 path)",
        "# Tiers: SMxx_Cyyy|* -> SMxx|speaker|full -> SMxx|full -> SMxx|speaker|first -> SMxx|first -> speaker|full -> full",
    ]
    seen_hashes: set[str] = set()

    def add_key(raw_key: str, rel_mp3: str) -> None:
        h = fnv1a64_hex(raw_key)
        if h not in seen_hashes:
            seen_hashes.add(h)
            lines_out.append(f"{h}\t{rel_mp3}")

    active = [e for e in manifest["lines"] if not e.get("skip")]

    def _sm_tag(e: dict[str, Any]) -> str:
        sm_id = int(e.get("submap_id", 0))
        return f"SM{sm_id:02d}" if sm_id > 0 else "BATTLE"

    def _cut_tag(e: dict[str, Any]) -> str:
        sm_id = int(e.get("submap_id", 0))
        cut_id = int(e.get("cut", 0))
        if sm_id > 0 and cut_id > 0:
            return f"SM{sm_id:02d}_C{cut_id:03d}"
        m = str(e.get("map", ""))
        return m if m.startswith("SM") and "_C" in m else ""

    # Pass 0: exact submap + cut specificity (prevents cross-cut collisions like Cut 677 vs Cut 704 "Who are you!?")
    for e in active:
        mp3_path = voices_dir / e["rel_mp3"]
        if not mp3_path.is_file():
            continue
        ct = _cut_tag(e)
        if not ct:
            continue
        spk = e.get("speaker_norm", "")
        full = e.get("full_norm", "")
        if not full:
            continue
        if spk:
            add_key(f"{ct}|{spk}|{full}", e["rel_mp3"])
            add_key(f"{ct}|{spk}|{spk} {full}", e["rel_mp3"])
            add_key(f"{ct}|{spk} {full}", e["rel_mp3"])
        add_key(f"{ct}|{full}", e["rel_mp3"])

    for e in active:
        mp3_path = voices_dir / e["rel_mp3"]
        if not mp3_path.is_file():
            continue
        ct = _cut_tag(e)
        if not ct:
            continue
        spk = e.get("speaker_norm", "")
        first = e.get("first_norm", "")
        if not first:
            continue
        if spk:
            add_key(f"{ct}|{spk}|{first}", e["rel_mp3"])
        add_key(f"{ct}|{first}", e["rel_mp3"])

    # Pass 1: highest specificity (submap + speaker + full text)
    for e in active:
        mp3_path = voices_dir / e["rel_mp3"]
        if not mp3_path.is_file():
            continue
        sm = _sm_tag(e)
        spk = e.get("speaker_norm", "")
        full = e.get("full_norm", "")
        if not full:
            continue
        if spk:
            add_key(f"{sm}|{spk}|{full}", e["rel_mp3"])
            add_key(f"{sm}|{spk}|{spk} {full}", e["rel_mp3"])
            add_key(f"{sm}|{spk} {full}", e["rel_mp3"])
        add_key(f"{sm}|{full}", e["rel_mp3"])

    # Pass 2: submap + first-line anchors
    for e in active:
        mp3_path = voices_dir / e["rel_mp3"]
        if not mp3_path.is_file():
            continue
        sm = _sm_tag(e)
        spk = e.get("speaker_norm", "")
        first = e.get("first_norm", "")
        if not first:
            continue
        if spk:
            add_key(f"{sm}|{spk}|{first}", e["rel_mp3"])
        add_key(f"{sm}|{first}", e["rel_mp3"])

    # Pass 3: cross-map fallbacks (speaker + full, full)
    for e in active:
        mp3_path = voices_dir / e["rel_mp3"]
        if not mp3_path.is_file():
            continue
        spk = e.get("speaker_norm", "")
        full = e.get("full_norm", "")
        if not full:
            continue
        if spk:
            add_key(f"{spk}|{full}", e["rel_mp3"])
            add_key(f"{spk} {full}", e["rel_mp3"])
        add_key(full, e["rel_mp3"])

    tsv_path = voices_dir / "voice_index.tsv"
    tsv_path.parent.mkdir(parents=True, exist_ok=True)
    tsv_path.write_text("\n".join(lines_out) + "\n", encoding="utf-8")
    return len(seen_hashes)


def cmd_extract(args: argparse.Namespace) -> int:
    pack_cfg, cast_cfg = load_configs()
    sc_dir = args.sc_dir or pack_cfg["severed_chains_dir"]
    if args.submaps:
        sm_ids = [int(x.strip()) for x in args.submaps.split(",") if x.strip()]
        slice_name = args.out_name or "submaps_" + "_".join(str(x) for x in sm_ids[:4])
        manifest = extract_manifest(
            severed_chains_dir=sc_dir,
            cast_cfg=cast_cfg,
            slice_name=slice_name,
            submap_ids=sm_ids,
            include_battle=False,
        )
    else:
        slice_cfg = pack_cfg["slices"].get(args.slice)
        if not slice_cfg:
            raise SystemExit(f"Unknown slice '{args.slice}'. Available: {sorted(pack_cfg['slices'].keys())}")
        slice_name = args.slice
        manifest = extract_manifest(
            severed_chains_dir=sc_dir,
            cast_cfg=cast_cfg,
            slice_name=slice_name,
            submap_ids=slice_cfg.get("submap_ids"),
            drgn_discs=slice_cfg.get("drgn_discs"),
            include_battle=slice_cfg.get("include_battle", True),
        )

    out = manifest_path_for(slice_name)
    save_manifest(manifest, out)
    s = manifest["summary"]
    print(f"Extracted '{slice_name}' -> {out}")
    print(f"  Total pages  : {s['total_pages']}")
    print(f"  Active lines : {s['active_lines']} (unique clips: {s['unique_clips']})")
    print(f"  Skipped      : {s['skipped_lines']}")
    print(f"  By gender    : {s['by_gender']}")
    top_cast = list(s["by_cast"].items())[:15]
    print(f"  Top cast     : {dict(top_cast)}")
    return 0


def cmd_direct(args: argparse.Namespace) -> int:
    pack_cfg, cast_cfg = load_configs()
    path = manifest_path_for(args.slice)
    manifest = _load_or_extract_manifest(args.slice, sc_override=args.sc_dir)
    model = args.model or pack_cfg["director"]["model"]
    sm_filter = (
        {int(x.strip()) for x in args.submaps.split(",") if x.strip()}
        if args.submaps
        else None
    )
    print(f"Running full-chapter AI Casting Director on '{args.slice}' with {model}...", flush=True)
    updated = direct_manifest(
        manifest=manifest,
        cast_cfg=cast_cfg,
        model=model,
        only_unassigned=not args.all_lines,
        batch_size=args.batch_size or 80,
        workers=args.workers,
        save_path=path,
        submap_filter=sm_filter,
        preserve_existing_cast=args.preserve_cast,
    )
    save_manifest(updated, path)
    print(f"Saved directed manifest -> {path}")
    print(f"  Active lines : {updated['summary']['active_lines']} (unique clips: {updated['summary']['unique_clips']})")
    print(f"  By gender    : {updated['summary'].get('by_gender')}")
    return 0


def cmd_audition(args: argparse.Namespace) -> int:
    pack_cfg, cast_cfg = load_configs()
    if args.cast:
        c = args.cast.strip().lower()
        if c == "all":
            needed = sorted(cast_cfg.keys())
        elif c == "main":
            needed = [k for k, v in cast_cfg.items() if v.get("role") == "main"]
        elif c == "npcs":
            needed = [k for k, v in cast_cfg.items() if v.get("role") == "npc"]
        else:
            needed = [x.strip().lower() for x in c.split(",") if x.strip()]
            unknown = [x for x in needed if x not in cast_cfg]
            if unknown:
                raise SystemExit(f"Unknown cast id(s): {unknown}")
    else:
        manifest = _load_or_extract_manifest(args.slice, sc_override=args.sc_dir)
        needed = sorted({e["cast_id"] for e in manifest["lines"] if not e.get("skip") and e["cast_id"] in cast_cfg})

    print(f"Designing & auditioning {len(needed)} voice(s): {needed}", flush=True)
    engine = GeminiVoiceEngine(
        model=args.model or pack_cfg["tts"]["model"],
        mp3_bitrate=pack_cfg["tts"]["mp3_bitrate"],
        max_retries=pack_cfg["tts"]["max_retries"],
    )
    voices = engine.resolve_cast_voices(
        cast_cfg=cast_cfg,
        needed_cast_ids=needed,
        voice_cache_path=PROJECT_ROOT / "build" / "voice_cache.json",
        previews_dir=PROJECT_ROOT / "build" / "previews",
        mode="design",
    )
    print(f"Audition complete: {len(voices)} custom voice(s) cached in build/voice_cache.json & build/previews/")
    return 0


def cmd_generate(args: argparse.Namespace) -> int:
    pack_cfg, cast_cfg = load_configs()
    manifest = _load_or_extract_manifest(args.slice, sc_override=args.sc_dir)
    model = args.model or (pack_cfg["tts"]["fast_model"] if args.fast else pack_cfg["tts"]["model"])
    bitrate = pack_cfg["tts"]["mp3_bitrate"]
    voices_root = PROJECT_ROOT / "build" / "voices"
    line_cache_path = PROJECT_ROOT / "build" / "line_cache.json"

    by_canon: dict[str, dict[str, Any]] = {}
    for e in manifest["lines"]:
        if e.get("skip"):
            continue
        cid = e["canonical_id"]
        if cid not in by_canon:
            by_canon[cid] = e

    targets = list(by_canon.values())
    if args.limit and args.limit > 0:
        targets = targets[: args.limit]

    def _fallback_cid(e: dict[str, Any]) -> str:
        return "npc_f_villager_1" if e.get("gender_hint") == "FEMALE" else "npc_m_villager_1"

    needed_cast = sorted(
        {e["cast_id"] if e["cast_id"] in cast_cfg else _fallback_cid(e) for e in targets}
    )

    engine = GeminiVoiceEngine(
        model=model,
        mp3_bitrate=bitrate,
        max_retries=pack_cfg["tts"]["max_retries"],
    )
    voice_ids = engine.resolve_cast_voices(
        cast_cfg=cast_cfg,
        needed_cast_ids=needed_cast,
        voice_cache_path=PROJECT_ROOT / "build" / "voice_cache.json",
        previews_dir=PROJECT_ROOT / "build" / "previews",
        mode=args.voice_mode,
    )

    line_cache: dict[str, str] = {}
    if line_cache_path.is_file():
        line_cache = json.loads(line_cache_path.read_text(encoding="utf-8"))

    def _effective_style(e: dict[str, Any], cid: str) -> str:
        base_style = e.get("style") or cast_cfg.get(cid, {}).get("default_style", "earnest, natural")
        scene_ctx = (e.get("scene_context") or "").strip()
        styled = f"{base_style}; {scene_ctx}" if scene_ctx else base_style
        if args.voice_mode == "prebuilt" and cid in cast_cfg:
            spec = cast_cfg[cid]
            dmeta = spec.get("dictionary")
            if dmeta:
                cue = f"{dmeta['pitch']}; {dmeta['timbre']}; {dmeta['accent']}; {dmeta['pacing']}"
            else:
                cue = spec["design"]["prompt"]
            return f"{cue}. Delivery: {styled}"
        return styled

    todo: list[tuple[dict[str, Any], str, str, str, str, str, Path]] = []
    cached_n = 0
    for e in targets:
        cid = e["cast_id"] if e["cast_id"] in voice_ids else _fallback_cid(e)
        vid = voice_ids[cid]
        style = _effective_style(e, cid)
        tts_text = apply_pronunciations(str(e.get("tts_text") or e["text"]))
        sig = line_cache_signature(tts_text, style, vid, model, bitrate)
        out_mp3 = voices_root / e["rel_mp3"]
        if not args.force and line_cache.get(e["canonical_id"]) == sig and check_mp3_header(out_mp3):
            cached_n += 1
            continue
        todo.append((e, cid, vid, tts_text, style, sig, out_mp3))

    print(
        f"Generating '{args.slice}' ({model}, mode={args.voice_mode}): {len(todo)} to synthesize, {cached_n} cached, "
        f"{len(targets)} unique clips total.",
        flush=True,
    )

    lock = threading.Lock()
    done_n = 0
    err_n = 0
    t0 = time.time()

    def _synth(item: tuple[dict[str, Any], str, str, str, str, str, Path]) -> None:
        nonlocal done_n, err_n
        e, cid, vid, tts_text, style, sig, out_mp3 = item
        try:
            info = engine.synthesize_line(text=tts_text, voice_id=vid, style=style, out_mp3=out_mp3)
            with lock:
                done_n += 1
                line_cache[e["canonical_id"]] = sig
                if done_n % 10 == 0 or done_n == len(todo):
                    line_cache_path.parent.mkdir(parents=True, exist_ok=True)
                    tmp = line_cache_path.with_suffix(".json.tmp")
                    tmp.write_text(json.dumps(line_cache, indent=2) + "\n", encoding="utf-8")
                    tmp.replace(line_cache_path)
                    elapsed = max(0.1, time.time() - t0)
                    rate = done_n / elapsed
                    print(
                        f"  [{done_n}/{len(todo)}] {e['canonical_id']} ({cid}, {info['mp3_bytes']}B) "
                        f"[{rate:.2f} lines/s]",
                        flush=True,
                    )
        except Exception as exc:
            with lock:
                err_n += 1
                print(f"  [ERROR] {e['canonical_id']} ({cid}): {exc}", flush=True)

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = [pool.submit(_synth, item) for item in todo]
        for fut in concurrent.futures.as_completed(futs):
            fut.result()

    n_keys = write_voice_index(manifest, voices_root)
    print(f"Generation complete: {done_n} synthesized, {cached_n} cached, {err_n} errors. Index keys: {n_keys}")
    return 1 if err_n > 0 else 0


def cmd_install(args: argparse.Namespace) -> int:
    pack_cfg, _ = load_configs()
    manifest = _load_or_extract_manifest(args.slice, sc_override=args.sc_dir)
    src_root = PROJECT_ROOT / "build" / "voices"
    dst_root = Path(args.dest or pack_cfg["install_dir"])
    dst_root.mkdir(parents=True, exist_ok=True)

    copied = 0
    missing = 0
    seen: set[str] = set()
    for e in manifest["lines"]:
        if e.get("skip"):
            continue
        rel = e["rel_mp3"]
        if rel in seen:
            continue
        seen.add(rel)
        src = src_root / rel
        if not check_mp3_header(src):
            missing += 1
            continue
        dst = dst_root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        copied += 1

    n_keys = write_voice_index(manifest, dst_root)
    print(f"Installed '{args.slice}' -> {dst_root}")
    print(f"  MP3 clips copied : {copied} (missing: {missing})")
    print(f"  voice_index.tsv  : {n_keys} lookup keys")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    pack_cfg, _ = load_configs()
    manifest = _load_or_extract_manifest(args.slice, sc_override=args.sc_dir)
    dst_root = Path(args.dest or pack_cfg["install_dir"])
    tsv = dst_root / "voice_index.tsv"
    if not tsv.is_file():
        print(f"FAIL: Missing {tsv}")
        return 1

    ok = 0
    bad = 0
    seen: set[str] = set()
    for e in manifest["lines"]:
        if e.get("skip"):
            continue
        rel = e["rel_mp3"]
        if rel in seen:
            continue
        seen.add(rel)
        p = dst_root / rel
        if check_mp3_header(p):
            ok += 1
        else:
            bad += 1
            if bad <= 10:
                print(f"  MISSING/BAD MP3: {p}")

    index_lines = [ln for ln in tsv.read_text(encoding="utf-8").splitlines() if ln and not ln.startswith("#")]
    print(f"Verify '{args.slice}' in {dst_root}: {ok}/{ok + bad} valid MP3s, {len(index_lines)} index entries.")
    return 0 if bad == 0 and len(index_lines) > 0 else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="Legend of Dragoon: LoD Reborn AI Voice Pack Builder")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_ext = sub.add_parser("extract", help="Extract dialogue script from LoD Reborn files/SECT")
    p_ext.add_argument("--slice", default="opening_slice")
    p_ext.add_argument("--submaps", default=None, help="Comma-separated submap IDs (e.g. 1,2,3,4)")
    p_ext.add_argument("--out-name", default=None)
    p_ext.add_argument("--sc-dir", default=None)

    p_dir = sub.add_parser("direct", help="Run Gemini 4 Hydrogen full-chapter AI Casting Director on NPCs & styles")
    p_dir.add_argument("--slice", default="opening_slice")
    p_dir.add_argument("--all-lines", action="store_true", help="Direct situational styles & cutscene context for all lines")
    p_dir.add_argument("--submaps", default=None, help="Optional comma-separated submap IDs to direct (e.g. 57,3)")
    p_dir.add_argument("--preserve-cast", action="store_true", help="Keep existing cast_id assignments; only refresh styles & cutscene context")
    p_dir.add_argument("--model", default=None)
    p_dir.add_argument("--batch-size", type=int, default=None)
    p_dir.add_argument("--workers", type=int, default=4)
    p_dir.add_argument("--sc-dir", default=None)

    p_aud = sub.add_parser("audition", help="Design & audition custom Gemini 3.8 TTS voices")
    p_aud.add_argument("--slice", default="opening_slice")
    p_aud.add_argument("--cast", default=None, help="'main', 'npcs', 'all', or comma-separated cast IDs")
    p_aud.add_argument("--model", default=None)
    p_aud.add_argument("--sc-dir", default=None)

    p_gen = sub.add_parser("generate", help="Synthesize MP3 voice lines with Gemini 3.8 TTS")
    p_gen.add_argument("--slice", default="opening_slice")
    p_gen.add_argument("--model", default=None)
    p_gen.add_argument("--fast", action="store_true", help="Use gemini-3.8-flash-lite-tts")
    p_gen.add_argument("--voice-mode", choices=("design", "prebuilt"), default="design")
    p_gen.add_argument("--workers", type=int, default=4)
    p_gen.add_argument("--limit", type=int, default=0)
    p_gen.add_argument("--force", action="store_true")
    p_gen.add_argument("--sc-dir", default=None)

    p_ins = sub.add_parser("install", help="Install voice clips & voice_index.tsv into LoD Reborn")
    p_ins.add_argument("--slice", default="opening_slice")
    p_ins.add_argument("--dest", default=None)
    p_ins.add_argument("--sc-dir", default=None)

    p_ver = sub.add_parser("verify", help="Verify installed MP3 headers and voice_index.tsv")
    p_ver.add_argument("--slice", default="opening_slice")
    p_ver.add_argument("--dest", default=None)
    p_ver.add_argument("--sc-dir", default=None)

    args = ap.parse_args()
    dispatch = {
        "extract": cmd_extract,
        "direct": cmd_direct,
        "audition": cmd_audition,
        "generate": cmd_generate,
        "install": cmd_install,
        "verify": cmd_verify,
    }
    return dispatch[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
