"""AI Casting & Acting Director: full-submap story context via Gemini 4 Hydrogen.

Reads entire submaps/chapters at once (leveraging Gemini 4 Hydrogen's 1M-token context window)
so every character, NPC gender, cross-cut continuity, and conversational beat has full story context.
Outputs:
  - Strict gendered cast_id assignments (preserving locked characters & existing manual fixes when requested)
  - Accent-neutral core emotion style (safe for Gemini 3.8 custom voices)
  - Selective conversational `scene_context` for multi-turn story cutscenes (blank for standalone NPC chatter)
  - Optional verbatim `tts_text` with official Gemini 3.8 inline vocal tags (<short pause>, <breath>, <gasp>, <sigh>)
"""

from __future__ import annotations

import collections
import concurrent.futures
import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any


def _require_genai():
    from google import genai  # type: ignore

    return genai


ALLOWED_INLINE_TAGS = {
    "<short pause>",
    "<long pause>",
    "<breath>",
    "<gasp>",
    "<sigh>",
}

# Words known to hijack Gemini 3.8 TTS custom voice accents or pitch embeddings
BANNED_STYLE_PATTERNS = [
    (r"\b(arrogant|sneering|haughty|snobbish|condescending)\b", "dismissive"),
    (r"\b(sadistic|cruel|vicious|murderous|ruthless|callous)\b", "hostile"),
    (r"\b(barking|growling|snarling|booming|shrieking|screaming)\b", "forceful"),
    (r"\b(whispered|whispering|whispers|whisper|hushed|murmuring|murmured|murmur|muttering|mutter)\b", "quiet"),
    (r"\b(dying|fading|faint|breathless|gasping|panting|trembling|shaky|sobbing|whimpering)\b", "pained"),
    (r"\b(chuckle|chuckling|laughing|cackling|raspy|gravelly|monstrous|theatrical)\b", "smug"),
]


def sanitize_tts_style(raw_style: str) -> str:
    """Keep turn-level style cues clean and accent-neutral so custom voices stay locked."""
    s = (raw_style or "").strip()
    if not s:
        return "earnest, natural"
    for pat, rep in BANNED_STYLE_PATTERNS:
        s = re.sub(pat, rep, s, flags=re.IGNORECASE)
    # Deduplicate comma-separated phrases & repeated words across phrases while preserving order
    parts: list[str] = []
    seen_words: set[str] = set()
    for tok in re.split(r"[,;]+", s):
        words = [w for w in re.sub(r"\s{2,}", " ", tok).strip(" .").split() if w.lower() not in seen_words]
        if words:
            for w in words:
                seen_words.add(w.lower())
            parts.append(" ".join(words))
    return ", ".join(parts[:3]) if parts else "earnest, natural"


def sanitize_scene_context(raw_ctx: str) -> str:
    """Keep conversational reaction context short (<= 14 words) and free of accent-hijacking adjectives."""
    s = (raw_ctx or "").strip()
    if not s:
        return ""
    for pat, rep in BANNED_STYLE_PATTERNS:
        s = re.sub(pat, rep, s, flags=re.IGNORECASE)
    s = re.sub(r"[\r\n]+", " ", s)
    s = re.sub(r"\s{2,}", " ", s).strip(" .;,")
    words = s.split()
    if len(words) > 16:
        s = " ".join(words[:16])
    return s


def sanitize_tts_text(raw_text: str, candidate: str | None) -> str:
    """Validate optional inline-tagged transcript is 100% verbatim identical to raw_text once tags are stripped."""
    if not candidate or not candidate.strip():
        return ""
    cand = candidate.strip()
    tags = re.findall(r"<[^>]+>", cand)
    if not tags or len(tags) > 2:
        return ""
    for t in tags:
        if t.lower() not in ALLOWED_INLINE_TAGS:
            return ""
    # Normalize tags to lowercase exact forms
    norm_cand = re.sub(r"<[^>]+>", lambda m: m.group(0).lower(), cand)
    stripped_cand = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", norm_cand)).strip()
    stripped_raw = re.sub(r"\s+", " ", raw_text).strip()
    # Compare alphanumeric + punctuation sequence ignoring tag-introduced whitespace
    cmp_cand = re.sub(r"\s+([,.\?!:;])", r"\1", stripped_cand)
    cmp_raw = re.sub(r"\s+([,.\?!:;])", r"\1", stripped_raw)
    if cmp_cand != cmp_raw:
        return ""
    return norm_cand


def classify_story_cutscenes(entries: list[dict[str, Any]], cast_cfg: dict[str, Any]) -> set[str]:
    """Identify cuts (`map` keys) that are multi-turn story cutscenes vs standalone town NPC chatter.

    A cut qualifies for selective conversational TTS context if:
      - It contains >= 2 dialogue lines involving main playable/villain characters, OR
      - It has a back-and-forth exchange of >= 4 active lines across >= 2 distinct speakers/cast_ids.
    """
    by_cut: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for e in entries:
        if not e.get("skip"):
            by_cut[e["map"]].append(e)

    story_cuts: set[str] = set()
    main_ids = {cid for cid, spec in cast_cfg.items() if spec.get("role") == "main"}
    for cut_key, lines in by_cut.items():
        if len(lines) < 2:
            continue
        main_lines = sum(1 for e in lines if e.get("cast_id") in main_ids)
        speakers = {e.get("cast_id") or e.get("speaker") for e in lines if (e.get("cast_id") or e.get("speaker"))}
        if main_lines >= 2 or (len(lines) >= 4 and len(speakers) >= 2):
            story_cuts.add(cut_key)
    return story_cuts


def direct_manifest(
    manifest: dict[str, Any],
    cast_cfg: dict[str, Any],
    model: str = "gemini-4-hydrogen",
    only_unassigned: bool = True,
    batch_size: int = 80,
    workers: int = 4,
    save_path: Path | None = None,
    submap_filter: set[int] | None = None,
    cut_filter: set[str] | None = None,
    preserve_existing_cast: bool = False,
) -> dict[str, Any]:
    """Use Gemini 4 Hydrogen with full-submap story context to cast NPCs & direct conversational beats."""
    if not os.environ.get("GEMINI_API_KEY"):
        raise RuntimeError("GEMINI_API_KEY is not set.")

    genai = _require_genai()
    local = threading.local()

    def get_client():
        c = getattr(local, "client", None)
        if c is None:
            c = genai.Client(http_options={"timeout": 120000})
            local.client = c
        return c

    all_choices = sorted(cast_cfg.keys())
    male_npc_pool = [cid for cid, spec in cast_cfg.items() if spec.get("role") == "npc" and spec.get("gender") == "MALE"]
    female_npc_pool = [cid for cid, spec in cast_cfg.items() if spec.get("role") == "npc" and spec.get("gender") == "FEMALE"]

    # Group by submap_id so the Director reads ALL cuts of a chapter/area together!
    by_submap: dict[int, list[dict[str, Any]]] = collections.defaultdict(list)
    for entry in manifest["lines"]:
        if entry.get("skip"):
            continue
        sm_id = int(entry.get("submap_id", 0))
        by_submap[sm_id].append(entry)

    cast_roster_desc = "\n".join(
        f"- {cid} [{cast_cfg[cid].get('role', 'npc')} | {cast_cfg[cid].get('gender', 'MALE')}]: "
        f"{cast_cfg[cid]['display_name']} — {cast_cfg[cid]['design']['prompt']}"
        for cid in all_choices
    )

    schema = {
        "type": "object",
        "properties": {
            "assignments": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "cast_id": {"type": "string", "enum": all_choices},
                        "gender": {"type": "string", "enum": ["MALE", "FEMALE"]},
                        "style": {"type": "string"},
                        "scene_context": {"type": "string"},
                        "tts_text": {"type": "string"},
                        "skip": {"type": "boolean"},
                    },
                    "required": ["id", "cast_id", "gender", "style", "scene_context", "tts_text", "skip"],
                },
            }
        },
        "required": ["assignments"],
    }

    lock = threading.Lock()
    totals = {"updated": 0, "skipped": 0, "gender_corrected": 0, "scene_ctx": 0, "inline_tags": 0}

    def _refresh_summary() -> None:
        counts: collections.Counter[str] = collections.Counter()
        genders: collections.Counter[str] = collections.Counter()
        active_n = 0
        unique_clips = set()
        for e in manifest["lines"]:
            if not e.get("skip"):
                active_n += 1
                counts[e["cast_id"]] += 1
                if e["cast_id"] in cast_cfg:
                    genders[cast_cfg[e["cast_id"]]["gender"]] += 1
                else:
                    genders["UNASSIGNED"] += 1
                unique_clips.add(e["canonical_id"])
        manifest["summary"]["total_pages"] = len(manifest["lines"])
        manifest["summary"]["active_lines"] = active_n
        manifest["summary"]["unique_clips"] = len(unique_clips)
        manifest["summary"]["skipped_lines"] = len(manifest["lines"]) - active_n
        manifest["summary"]["by_gender"] = dict(genders)
        manifest["summary"]["by_cast"] = dict(counts.most_common())

    def _process_submap(sm_id: int, entries: list[dict[str, Any]]) -> None:
        if submap_filter is not None and sm_id not in submap_filter:
            return

        targets = []
        for e in entries:
            if cut_filter is not None and e["map"] not in cut_filter:
                continue
            if (not only_unassigned) or e.get("cast_id") == "unassigned" or e.get("needs_director"):
                targets.append(e)
        if not targets:
            return

        area_name = entries[0].get("area_name", f"SM{sm_id:02d}")
        story_cuts = classify_story_cutscenes(entries, cast_cfg)
        cuts_in_submap = sorted({e["map"] for e in entries})
        print(
            f"  [director] Submap SM{sm_id:02d} ({area_name}): {len(targets)} target(s) across "
            f"{len(cuts_in_submap)} cut(s) (full chapter context: {len(entries)} lines, "
            f"{len(story_cuts)} story cutscene(s))...",
            flush=True,
        )

        # Build compact full-submap script so Gemini 4 Hydrogen sees the ENTIRE area/chapter at once
        # Cap full script context at 900 lines per call (for huge multi-act hubs, slice into contiguous chapter chunks)
        sm_updated = 0
        sm_skipped = 0

        for start in range(0, len(targets), batch_size):
            batch = targets[start : start + batch_size]
            batch_ids = {e["id"] for e in batch}

            # Include ALL lines in this submap (or a 600-line contiguous window around the batch if submap > 900 lines)
            if len(entries) <= 900:
                ctx_entries = entries
            else:
                first_idx = next(i for i, e in enumerate(entries) if e["id"] == batch[0]["id"])
                last_idx = next(i for i, e in enumerate(entries) if e["id"] == batch[-1]["id"])
                lo = max(0, first_idx - 250)
                hi = min(len(entries), last_idx + 250)
                ctx_entries = entries[lo:hi]

            chapter_script = [
                {
                    "id": e["id"],
                    "cut": e["map"],
                    "is_story_cutscene": e["map"] in story_cuts,
                    "sobj_idx": e.get("sobj_idx", 0),
                    "speaker_label": e.get("speaker") or e.get("speaker_label") or "",
                    "gender_hint": e.get("gender_hint"),
                    "current_cast": e["cast_id"],
                    "text": e["text"],
                    "needs_casting": e["id"] in batch_ids,
                }
                for e in ctx_entries
            ]

            cast_lock_note = (
                "IMPORTANT: preserve_existing_cast is ON — keep every line's existing `current_cast` unchanged "
                "unless `current_cast` is 'unassigned'. Focus on accurate `style`, `scene_context`, and optional `tts_text`.\n"
                if preserve_existing_cast
                else ""
            )

            prompt = (
                f"You are the Voice Casting & Acting Director for The Legend of Dragoon (1999 high-fantasy JRPG).\n"
                f"You are reading the ENTIRE chapter script for Submap SM{sm_id:02d} ({area_name}) so every speaker, "
                f"NPC gender, cross-cut continuity, and conversational reaction has complete story context.\n"
                "Return an assignment ONLY for every line where needs_casting=true.\n\n"
                f"{cast_lock_note}"
                "Rules:\n"
                "1. NEVER override locked main characters or named story NPCs! Keep:\n"
                "   - Dart -> dart; Shana -> shana; Lavitz -> lavitz; Rose -> rose; Haschel -> haschel;\n"
                "   - Albert / King Albert -> albert; Meru -> meru; Kongol -> kongol;\n"
                "   - Miranda / First Sacred Sister Miranda -> miranda;\n"
                "   - Lloyd -> lloyd; Zieg / Emperor Diaz / Diaz -> zieg; Melbu Frahma -> melbu_frahma;\n"
                "   - Emperor Doel / Doel -> emperor_doel; Lenus -> lenus.\n"
                "2. STRICT GENDERED NPC CASTING & CONTINUITY:\n"
                "   - Every NPC MUST match their gender (FEMALE -> [FEMALE] cast_id, MALE -> [MALE] cast_id).\n"
                "   - Keep the SAME character/NPC on the SAME cast_id across all lines and across connected cuts in this submap.\n"
                "   - When two unnamed soldiers or villagers talk in the same scene, assign distinct same-gender voices cleanly per actor.\n"
                "3. Unnamed speech bubbles: Use the full chapter transcript to determine exactly who is speaking.\n"
                "   Only use 'narrator' for genuine non-character narration, stone tablets, or lore.\n"
                "4. Skip rule: Set skip=true ONLY for pure non-spoken UI menus, shop/inn choice lists, item pickups, or button tutorials.\n"
                "5. `style`: Write ONLY 1-2 simple, accent-neutral emotion words for Gemini 3.8 TTS so each custom voice stays 100% consistent "
                "(e.g. 'earnest, warm', 'urgent, tense', 'angry, firm', 'sad, somber', 'pained, weary', 'smug, hostile', 'surprised, tense', 'calm, serious', 'cheerful, warm'). "
                "NEVER use accent-shifting or vocal-distortion words like 'arrogant', 'sneering', 'sadistic', 'barking', 'whisper', 'breathless', 'dying', 'chuckle', 'sobbing', or 'trembling'.\n"
                "6. `scene_context` (SELECTIVE CONVERSATIONAL CONTEXT):\n"
                "   - When `is_story_cutscene` is true: write a crisp 6-12 word conversational beat describing what the speaker is reacting to "
                "in the immediate dialogue (e.g. 'reacting to hearing his home village was attacked', 'interrupting two soldiers threatening a wounded villager', "
                "'answering Dart with calm certainty after saving him', 'weakly recognizing Dart after the raid').\n"
                "   - When `is_story_cutscene` is false (standalone town NPC chatter): return an EMPTY string \"\".\n"
                "   - NEVER include accent words or banned adjectives in `scene_context`.\n"
                "7. `tts_text` (OPTIONAL INLINE VOCAL TAGS — STORY CUTSCENES ONLY):\n"
                "   - Leave EMPTY \"\" for most lines (~80%).\n"
                "   - Only on key dramatic beats inside story cutscenes (e.g. sudden shock, exhaustion, dramatic hesitation), you may copy `text` "
                "VERBATIM (do NOT change, add, or remove a single spoken word or punctuation mark!) and insert at most ONE official tag from: "
                "<short pause>, <breath>, <gasp>, <sigh>. Example: '<gasp> What a monster!' or 'Are... <short pause> are you... really... Dart?'.\n\n"
                f"Available Cast Roster:\n{cast_roster_desc}\n\n"
                f"Full Submap Chapter Script (JSON):\n{json.dumps(chapter_script, ensure_ascii=False)}"
            )

            parsed = None
            for attempt in range(1, 5):
                try:
                    interaction = get_client().interactions.create(
                        model=model,
                        store=False,
                        input=prompt,
                        response_format={
                            "type": "text",
                            "mime_type": "application/json",
                            "schema": schema,
                        },
                    )
                    parsed = json.loads(interaction.output_text)
                    break
                except Exception as exc:
                    if attempt == 4:
                        print(f"  [director] WARN SM{sm_id:02d} batch {start} failed: {exc}", flush=True)
                    else:
                        time.sleep(3.0 * attempt)

            if not parsed:
                continue

            by_id = {item["id"]: item for item in parsed.get("assignments", [])}
            with lock:
                for e in batch:
                    pick = by_id.get(e["id"])
                    if not pick:
                        continue

                    can_reassign = (
                        (not preserve_existing_cast and (e.get("needs_director") or e["cast_id"] == "unassigned"))
                        or e["cast_id"] == "unassigned"
                    )
                    if can_reassign:
                        chosen_cid = pick["cast_id"]
                        req_gender = e.get("gender_hint") or pick.get("gender")
                        if chosen_cid in cast_cfg:
                            # Hard safety guard: never allow a gender mismatch when gender is known
                            if req_gender in ("MALE", "FEMALE") and cast_cfg[chosen_cid]["gender"] != req_gender:
                                pool = female_npc_pool if req_gender == "FEMALE" else male_npc_pool
                                chosen_cid = pool[e.get("sobj_idx", 0) % len(pool)]
                                totals["gender_corrected"] += 1
                            e["cast_id"] = chosen_cid
                            e["gender_hint"] = cast_cfg[chosen_cid]["gender"]
                            e["needs_director"] = False

                    # Preserve Rose's user-approved SM57 lines untouched
                    if e["map"].startswith("SM57") and e.get("cast_id") == "rose":
                        sm_updated += 1
                        continue

                    clean_style = sanitize_tts_style(pick.get("style", ""))
                    if clean_style:
                        e["style"] = clean_style

                    if e["map"] in story_cuts:
                        clean_ctx = sanitize_scene_context(pick.get("scene_context", ""))
                        e["scene_context"] = clean_ctx
                        if clean_ctx:
                            totals["scene_ctx"] += 1
                        clean_tts = sanitize_tts_text(e["text"], pick.get("tts_text", ""))
                        if clean_tts:
                            e["tts_text"] = clean_tts
                            totals["inline_tags"] += 1
                        else:
                            e.pop("tts_text", None)
                    else:
                        e["scene_context"] = ""
                        e.pop("tts_text", None)

                    if pick.get("skip") and not preserve_existing_cast:
                        e["skip"] = True
                        e["skip_reason"] = "director_non_spoken"
                        sm_skipped += 1
                    sm_updated += 1

        with lock:
            totals["updated"] += sm_updated
            totals["skipped"] += sm_skipped
            _refresh_summary()
            if save_path is not None:
                tmp = save_path.with_suffix(".json.tmp")
                tmp.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                tmp.replace(save_path)
            print(
                f"  [director] Done SM{sm_id:02d} ({area_name}): {sm_updated} directed, {sm_skipped} non-spoken.",
                flush=True,
            )

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futs = [pool.submit(_process_submap, sm_id, entries) for sm_id, entries in sorted(by_submap.items())]
        for fut in concurrent.futures.as_completed(futs):
            fut.result()

    _refresh_summary()
    print(
        f"  [director] Total directed: {totals['updated']} line(s) "
        f"({totals['skipped']} non-spoken, {totals['gender_corrected']} gender-enforced, "
        f"{totals['scene_ctx']} story cutscene context cues, {totals['inline_tags']} inline vocal tags).",
        flush=True,
    )
    return manifest
