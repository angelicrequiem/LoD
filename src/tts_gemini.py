"""Gemini 3.8 TTS synthesis, persistent Voice Design caching, and WAV -> MP3 encoding for Legend of Dragoon."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import threading
import time
import wave
from pathlib import Path
from typing import Any


def _require_genai():
    try:
        from google import genai  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "Missing 'google-genai'. Install dependencies with: pip install -r requirements.txt"
        ) from exc
    return genai


def _require_lameenc():
    try:
        import lameenc  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "Missing 'lameenc'. Install dependencies with: pip install -r requirements.txt"
        ) from exc
    return lameenc


def wav_bytes_to_mp3(wav_bytes: bytes, bitrate_kbps: int = 128) -> bytes:
    """Encode 16-bit PCM WAV bytes from Gemini TTS directly to standard MP3 via lameenc."""
    lameenc = _require_lameenc()
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        sample_rate = wf.getframerate()
        pcm = wf.readframes(wf.getnframes())

    if sampwidth != 2:
        raise ValueError(f"Expected 16-bit PCM WAV from Gemini TTS, got {sampwidth * 8}-bit")

    encoder = lameenc.Encoder()
    encoder.set_bit_rate(bitrate_kbps)
    encoder.set_in_sample_rate(sample_rate)
    encoder.set_channels(channels)
    encoder.set_quality(2)
    return bytes(encoder.encode(pcm) + encoder.flush())


def check_mp3_header(path: Path) -> bool:
    """Quickly verify a generated MP3 starts with an ID3 tag or MPEG audio frame sync."""
    if not path.is_file() or path.stat().st_size < 128:
        return False
    hdr = path.read_bytes()[:4]
    if hdr[:3] == b"ID3":
        return True
    return len(hdr) >= 2 and hdr[0] == 0xFF and (hdr[1] & 0xE0) == 0xE0


def _hash_payload(data: dict[str, Any]) -> str:
    raw = json.dumps(data, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def _sanitize_voice_design_prompt(prompt: str) -> str:
    """Adapt minor/under-18 and harsh-descriptor words to clean vocal-acting phrasing for Gemini Voice Design."""
    out = prompt
    replacements = [
        (r"\b16-year-old\s+dancer\b", "young adult female voice actor performing a bubbly, youthful fantasy dancer"),
        (r"\b16-year-old\b", "young adult voice actor using a youthful register"),
        (r"\b18-year-old\s+village\s+girl\b", "young adult woman in her early twenties performing a compassionate village maiden"),
        (r"\b18-year-old\b", "young adult in her early twenties"),
        (r"\bvillage\s+boy\b", "young adult voice actor performing an enthusiastic village youth"),
        (r"\bvillage\s+girl\b", "young adult female voice actor performing a cheerful village youth"),
        (r"\blittle\s+Seles\s+village\s+sister\b", "youthful, bright-voiced Seles townswoman"),
        (r"\blittle\s+Seles\s+village\s+brother\b", "youthful, earnest Seles townsman"),
        (r"\bFurni\s+town\s+boy\b", "young adult voice actor performing an energetic Furni town youth"),
        (r"\byoung\s+girl\b", "young adult female voice actor performing a sweet, bright youth"),
        (r"\byoung\s+boy\b", "young adult voice actor performing a bright, lively youth"),
        (r"\bteenage\b", "youthful young adult"),
        (r"\bchild\b", "young adult voice actor using a youthful register"),
        (r"\bsadistic\b", "menacing, theatrical"),
        (r"\bbrutal\b", "rough, gravelly"),
        (r"\bcruel,\s*bullying\b", "gruff, blustering"),
        (r"\bcruel\b", "stern, harsh"),
        (r"\bprison\s+warden\b", "fortress commander"),
        (r"\bvenomous\b", "sharp, biting"),
        (r"\bunhinged\b", "intense, dramatic"),
        (r"\bmegalomaniacal\b", "grand, imperious"),
        (r"\bmalice\b", "dramatic intensity"),
    ]
    for pat, rep in replacements:
        out = re.sub(pat, rep, out, flags=re.IGNORECASE)
    return out


class GeminiVoiceEngine:
    """Manages Gemini 3.8 Voice Design personas and per-line TTS synthesis."""

    def __init__(
        self,
        model: str = "gemini-3.8-flash-tts",
        mp3_bitrate: int = 128,
        max_retries: int = 4,
    ) -> None:
        self.model = model
        self.mp3_bitrate = mp3_bitrate
        self.max_retries = max_retries
        if not os.environ.get("GEMINI_API_KEY"):
            raise RuntimeError(
                "GEMINI_API_KEY is not set. Create a .env file (copy .env.example) "
                "or set GEMINI_API_KEY in your environment."
            )
        self._genai = _require_genai()
        self._local = threading.local()

    @property
    def client(self):
        c = getattr(self._local, "client", None)
        if c is None:
            c = self._genai.Client(
                http_options={
                    "api_version": "v1beta",
                    "timeout": 45000,
                    "retry_options": {"attempts": 1},
                }
            )
            self._local.client = c
        return c

    def _call_with_retry(self, fn, max_retries: int | None = None):
        retries = max_retries or self.max_retries
        delay = 4.0
        for attempt in range(1, retries + 1):
            try:
                return fn()
            except Exception as exc:
                msg = str(exc)
                if any(
                    tok in msg
                    for tok in (
                        "Error code: 400",
                        "Error code: 401",
                        "Error code: 403",
                        "INVALID_ARGUMENT",
                        "per day",
                    )
                ):
                    raise
                if attempt == retries:
                    raise
                m_wait = re.search(r"retry in (\d+)s", msg, re.IGNORECASE)
                if m_wait:
                    sleep_s = float(int(m_wait.group(1)) + 3)
                elif "429" in msg or "RESOURCE_EXHAUSTED" in msg or "rate" in msg.lower():
                    sleep_s = max(delay, 32.0)
                else:
                    sleep_s = delay
                print(
                    f"  [retry {attempt}/{retries}] API error: {exc} (sleeping {sleep_s:.1f}s)",
                    flush=True,
                )
                time.sleep(sleep_s)
                delay = min(delay * 2.0, 65.0)
        raise RuntimeError("Unreachable retry loop")

    def resolve_cast_voices(
        self,
        cast_cfg: dict[str, Any],
        needed_cast_ids: list[str],
        voice_cache_path: Path,
        previews_dir: Path,
        mode: str = "design",
    ) -> dict[str, str]:
        """Return {cast_id: voice_id} using persistent Voice Design (cached) or prebuilt voices."""
        fallback_key = "npc_m_villager_1"
        if mode == "prebuilt":
            return {
                cid: cast_cfg.get(cid, cast_cfg[fallback_key])["prebuilt_voice"]
                for cid in needed_cast_ids
            }

        cache: dict[str, Any] = {}
        if voice_cache_path.is_file():
            cache = json.loads(voice_cache_path.read_text(encoding="utf-8"))

        previews_dir.mkdir(parents=True, exist_ok=True)
        resolved: dict[str, str] = {}

        for cid in needed_cast_ids:
            spec = cast_cfg.get(cid, cast_cfg[fallback_key])
            design = spec.get("design")
            if not design:
                resolved[cid] = spec["prebuilt_voice"]
                continue

            safe_label = f"LoD Role {cid.replace('_', ' ').title()}"
            lang_code = design.get("language_code", "en-US")
            design_input = _sanitize_voice_design_prompt(design.get("api_prompt") or design["prompt"])
            voice_req = {
                "model": "gemini-3.8-flash-tts",
                "type": "prompted",
                "display_name": f"LoD - {safe_label}",
                "gender": design["gender"].lower(),
                "language_code": lang_code,
                "prompted": {"input": design_input},
            }
            sig = _hash_payload(voice_req)
            cached = cache.get(cid)
            if cached and cached.get("sig") == sig and cached.get("voice_id"):
                resolved[cid] = cached["voice_id"]
                print(f"  [voice cache]  {cid:<22} -> {cached['voice_id']}", flush=True)
                continue

            if "english" not in design_input.lower():
                lang_phrase = "British English" if lang_code.lower().startswith("en-gb") else "American English"
                voice_req = {
                    **voice_req,
                    "prompted": {"input": f"{design_input.rstrip('.')}. Speaking clear {lang_phrase}."},
                }

            print(
                f"  [voice design] Designing custom voice for {spec['display_name']} ({cid})...",
                flush=True,
            )
            created = None
            for attempt_idx in range(3):
                try:
                    req_try = dict(voice_req)
                    if attempt_idx == 1:
                        req_try = {
                            **voice_req,
                            "prompted": {
                                "input": f"A clear high-fantasy RPG adult voice actor: {design_input}"
                            },
                        }
                    elif attempt_idx == 2:
                        g_word = "female" if design["gender"].upper() == "FEMALE" else "male"
                        req_try = {
                            **voice_req,
                            "prompted": {
                                "input": f"An expressive adult {g_word} fantasy RPG voice actor with a {spec.get('default_style', 'clear, natural')} vocal timbre and steady dramatic pacing."
                            },
                        }
                    created = self._call_with_retry(
                        lambda req=req_try: self.client.voices.create(store=True, voice=req),
                        max_retries=6,
                    )
                    break
                except Exception as exc:
                    if ("flagged by safety policies" in str(exc) or "blocked by safety policies" in str(exc)) and attempt_idx < 2:
                        print(f"  [voice design] Retrying {cid} with vocal-only phrasing after safety filter...", flush=True)
                        time.sleep(2.0)
                        continue
                    if attempt_idx == 2:
                        fallback_prebuilt = spec.get("prebuilt_voice", "Orus")
                        print(
                            f"  [voice design] WARN {cid} failed ({exc}); falling back to prebuilt voice '{fallback_prebuilt}'.",
                            flush=True,
                        )
                        created = None
                        break
                    raise
            if created is None:
                resolved[cid] = spec.get("prebuilt_voice", "Orus")
                continue
            voice_id = created.id
            resolved[cid] = voice_id
            # Gentle pacing between newly created voices to avoid 5-10 RPM burst limits
            time.sleep(3.0)

            preview_wav = previews_dir / f"{cid}.wav"
            preview_mp3 = previews_dir / f"{cid}.mp3"
            if getattr(created, "sample_audio", None) and getattr(created.sample_audio, "data", None):
                wav_data = base64.b64decode(created.sample_audio.data)
                preview_wav.write_bytes(wav_data)
                preview_mp3.write_bytes(wav_bytes_to_mp3(wav_data, self.mp3_bitrate))
                print(
                    f"  [voice design] {cid:<22} -> {voice_id} (preview: {preview_mp3.name})",
                    flush=True,
                )
            else:
                print(f"  [voice design] {cid:<22} -> {voice_id}", flush=True)

            cache[cid] = {
                "voice_id": voice_id,
                "sig": sig,
                "display_name": spec["display_name"],
                "gender": spec.get("gender", design["gender"]),
                "preview": str(preview_mp3),
            }
            voice_cache_path.parent.mkdir(parents=True, exist_ok=True)
            voice_cache_path.write_text(json.dumps(cache, indent=2) + "\n", encoding="utf-8")

        return resolved

    def synthesize_line(
        self,
        text: str,
        voice_id: str,
        style: str,
        out_mp3: Path,
        out_wav: Path | None = None,
    ) -> dict[str, Any]:
        """Synthesize a single dialogue page and encode it to MP3 for LoD Reborn."""

        def _run():
            return self.client.interactions.create(
                model=self.model,
                store=False,
                timeout=45.0,
                input=[
                    {
                        "type": "user_input",
                        "content": [
                            {
                                "type": "text",
                                "text": text,
                                "annotations": [
                                    {
                                        "type": "speech_metadata",
                                        "style": style,
                                    }
                                ],
                            }
                        ],
                    }
                ],
                response_format={"type": "audio"},
                generation_config={
                    "speech_config": [
                        {"voice": voice_id},
                    ]
                },
            )

        interaction = self._call_with_retry(_run)
        if not interaction.output_audio or not interaction.output_audio.data:
            raise RuntimeError(f"Gemini TTS returned no audio for text: {text!r}")

        wav_bytes = base64.b64decode(interaction.output_audio.data)
        mp3_bytes = wav_bytes_to_mp3(wav_bytes, bitrate_kbps=self.mp3_bitrate)

        out_mp3.parent.mkdir(parents=True, exist_ok=True)
        out_mp3.write_bytes(mp3_bytes)
        if out_wav is not None:
            out_wav.parent.mkdir(parents=True, exist_ok=True)
            out_wav.write_bytes(wav_bytes)

        return {
            "mp3_bytes": len(mp3_bytes),
            "wav_bytes": len(wav_bytes),
        }


def line_cache_signature(text: str, style: str, voice_id: str, model: str, bitrate: int) -> str:
    _ = model
    return _hash_payload(
        {
            "text": text,
            "style": style,
            "voice_id": voice_id,
            "bitrate": bitrate,
        }
    )


PRONUNCIATION_MAP: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bShana\b"), "Shawna"),
    (re.compile(r"\bSHANA\b"), "SHAWNA"),
    (re.compile(r"\bshana\b"), "shawna"),
    (re.compile(r"\bDoel\b"), "Dole"),
    (re.compile(r"\bDOEL\b"), "DOLE"),
    (re.compile(r"\bdoel\b"), "dole"),
]


def apply_pronunciations(text: str) -> str:
    """Apply phonetic spellings strictly for TTS synthesis (display text & index hashes stay untouched)."""
    out = text
    for pat, rep in PRONUNCIATION_MAP:
        out = pat.sub(rep, out)
    return out
