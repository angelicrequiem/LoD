"""End-to-end automated tests for Legend of Dragoon: Legend of Dragoon: Reborn AI Voice Mod & Pipeline."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.build_pack import write_voice_index
from src.cast_director import classify_story_cutscenes, sanitize_scene_context, sanitize_tts_style, sanitize_tts_text
from src.lod_spec import (
    deterministic_gendered_npc_cast,
    extract_manifest,
    fnv1a64_hex,
    infer_gender_hint,
    normalize_text,
)
from src.tts_gemini import _sanitize_voice_design_prompt


class TestLodVoicePipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.pack_cfg = json.loads((PROJECT_ROOT / "config" / "pack.json").read_text(encoding="utf-8"))
        cls.cast_cfg = json.loads((PROJECT_ROOT / "config" / "cast.json").read_text(encoding="utf-8"))
        cls.main_dict = json.loads((PROJECT_ROOT / "config" / "main_characters.json").read_text(encoding="utf-8"))
        cls.sc_dir = Path(cls.pack_cfg["severed_chains_dir"])

    def test_main_dictionary_verbatim_and_genders(self) -> None:
        pc = self.main_dict["voice_casting"]["playable_characters"]
        kv = self.main_dict["voice_casting"]["key_npcs_and_villains"]
        expected = [
            ("dart", pc["Dart Feld"]),
            ("shana", pc["Shana"]),
            ("lavitz", pc["Lavitz Slambert"]),
            ("rose", pc["Rose"]),
            ("haschel", pc["Haschel"]),
            ("albert", pc["Albert"]),
            ("meru", pc["Meru"]),
            ("kongol", pc["Kongol"]),
            ("miranda", pc["Miranda"]),
            ("lloyd", kv["Lloyd"]),
            ("zieg", kv["Zieg Feld (Emperor Diaz)"]),
            ("melbu_frahma", kv["Melbu Frahma"]),
            ("emperor_doel", kv["Emperor Doel"]),
            ("lenus", kv["Lenus"]),
        ]
        for cid, meta in expected:
            self.assertIn(cid, self.cast_cfg)
            self.assertEqual(self.cast_cfg[cid]["design"]["prompt"], meta["voice_direction_prompt"])
            self.assertEqual(self.cast_cfg[cid]["gender"], meta["gender"].upper())

        # Every single voice in cast.json must have valid gender + prebuilt + design
        for cid, spec in self.cast_cfg.items():
            self.assertIn(spec["gender"], ("MALE", "FEMALE"), f"Bad gender on {cid}")
            self.assertTrue(spec["prebuilt_voice"], f"Missing prebuilt voice on {cid}")
            self.assertTrue(spec["design"]["prompt"], f"Missing design prompt on {cid}")

    def test_gendered_npc_inference_and_casting(self) -> None:
        female_labels = [
            "Woman", "Girl in Town", "Old Woman", "Pregnant Mother",
            "Midwife Gilda", "Ghost Nanny", "Sacred Sister", "Wingly Woman",
        ]
        for lbl in female_labels:
            g = infer_gender_hint(lbl)
            self.assertEqual(g, "FEMALE", f"Expected FEMALE for {lbl!r}, got {g!r}")
            cid = deterministic_gendered_npc_cast(lbl, g, 0)
            self.assertEqual(self.cast_cfg[cid]["gender"], "FEMALE", f"{lbl!r} mapped to non-female {cid}")

        male_labels = [
            "Man at Obstacle Course", "Young Man", "Boy", "Old Man",
            "Gatekeeper of Hellena", "Hellena Warden A", "Soldier of Imperial Sandora",
            "Mayor of Furni", "Father", "Sailor", "Young Wingly Man",
        ]
        for lbl in male_labels:
            g = infer_gender_hint(lbl)
            self.assertEqual(g, "MALE", f"Expected MALE for {lbl!r}, got {g!r}")
            cid = deterministic_gendered_npc_cast(lbl, g, 1)
            self.assertEqual(self.cast_cfg[cid]["gender"], "MALE", f"{lbl!r} mapped to non-male {cid}")

        # Gender-neutral labels must stay None so AI Director + context decide without forcing a gender
        for neutral in ("Villager", "Child", "Merchant", "Attendant"):
            self.assertIsNone(infer_gender_hint(neutral), f"Expected None for gender-neutral {neutral!r}")

    def test_age_prompt_sanitization(self) -> None:
        meru_prompt = self.cast_cfg["meru"]["design"]["prompt"]
        sanitized = _sanitize_voice_design_prompt(meru_prompt)
        self.assertNotIn("16-year-old", sanitized)
        self.assertIn("adult", sanitized.lower())

    def test_director_style_context_and_verbatim_tags(self) -> None:
        self.assertEqual(sanitize_tts_style("arrogant, sneering, sadistic"), "dismissive, hostile")
        self.assertEqual(sanitize_tts_style("faint, dying whisper"), "pained, quiet")
        self.assertEqual(sanitize_tts_text("What a monster!", "<gasp> What a monster!"), "<gasp> What a monster!")
        # Reject altered spoken words or unsupported tags
        self.assertEqual(sanitize_tts_text("What a monster!", "<gasp> What a huge monster!"), "")
        self.assertEqual(sanitize_tts_text("What a monster!", "<explosion> What a monster!"), "")
        self.assertNotIn("sneering", sanitize_scene_context("sneering at Dart during the ambush"))

        sample_entries = [
            {"map": "SM57_C704", "cast_id": "dart", "speaker": "Dart", "skip": False},
            {"map": "SM57_C704", "cast_id": "rose", "speaker": "Rose", "skip": False},
            {"map": "SM03_C099", "cast_id": "npc_m_villager_1", "speaker": "Villager", "skip": False},
        ]
        story_cuts = classify_story_cutscenes(sample_entries, self.cast_cfg)
        self.assertIn("SM57_C704", story_cuts)
        self.assertNotIn("SM03_C099", story_cuts)

    def test_python_java_fnv1a_and_normalization_parity(self) -> None:
        java_exe = self.sc_dir / "jdk25" / "bin" / "java.exe"
        mod_jar = PROJECT_ROOT / "build" / "lod_ai_voice.jar"
        self.assertTrue(java_exe.is_file(), f"Missing {java_exe}")
        self.assertTrue(mod_jar.is_file(), f"Missing {mod_jar}")

        samples = [
            'SM02|dart|"Leave Shana alone!"',
            "SM02|dart|It's coming from the Forest.",
            "SM04|fruegel|Don't make me laugh, boy!",
            "BATTLE|rose|Wait <VAR:0> seconds... <ACT>",
            "SM18|albert|By the honor of Basil, we shall not falter.",
        ]
        proc = subprocess.run(
            [str(java_exe), "-cp", str(mod_jar), "lodvoice.VoiceIndex", *samples],
            capture_output=True,
            text=True,
            check=True,
        )
        lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        self.assertEqual(len(lines), len(samples))
        for sample, out_line in zip(samples, lines):
            j_norm, j_raw_hash, j_norm_hash = out_line.split("\t")
            p_norm = normalize_text(sample)
            self.assertEqual(j_norm, p_norm, f"Norm mismatch for {sample!r}")
            self.assertEqual(j_raw_hash, fnv1a64_hex(sample), f"Raw hash mismatch for {sample!r}")
            self.assertEqual(j_norm_hash, fnv1a64_hex(p_norm), f"Norm hash mismatch for {sample!r}")

    def test_opening_slice_extraction_and_index(self) -> None:
        manifest = extract_manifest(
            severed_chains_dir=self.sc_dir,
            cast_cfg=self.cast_cfg,
            slice_name="opening_slice",
            submap_ids=[1, 2, 3, 4],
            include_battle=False,
        )
        self.assertGreater(manifest["summary"]["active_lines"], 500)
        by_cast = manifest["summary"]["by_cast"]
        for expected_cid in ("dart", "shana", "lavitz", "fruegel", "plos", "isha", "lowe"):
            self.assertIn(expected_cid, by_cast, f"Expected {expected_cid} in opening slice")

        # Ensure debug/dummy strings are filtered out
        for e in manifest["lines"]:
            if not e["skip"]:
                self.assertNotIn("dummy_memory_", e["text"].lower())
                self.assertNotIn("debag menu", e["text"].lower())

        # Test voice_index.tsv generation with mock MP3 files
        with tempfile.TemporaryDirectory() as tmp:
            vroot = Path(tmp)
            active = [e for e in manifest["lines"] if not e["skip"]][:10]
            for e in active:
                p = vroot / e["rel_mp3"]
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b"ID3" + b"\x00" * 256)
            n_keys = write_voice_index(manifest, vroot)
            self.assertGreater(n_keys, 10)
            self.assertTrue((vroot / "voice_index.tsv").is_file())


if __name__ == "__main__":
    unittest.main()
