"""Exact Legend of Dragoon (LoD Reborn) script & dialogue extractor.

Reads LoD Reborn' unpacked assets directly:
  - files/SUBMAP/NEWROOT.RDT (cut -> disc & DRGN2x file index)
  - files/SECT/DRGN21.BIN .. DRGN24.BIN (all submap controller & object scripts)
  - files/SECT/DRGN1.BIN (in-battle story & boss dialogue scripts)

Decodes LodString 16-bit character encoding, splits multi-page textboxes on
MULTIBOX (0xa3) and BUTTON (0xa2) control codes matching legend.game.Text,
extracts yellow speaker headers (HAS_NAME / textType == 4), and produces
multi-tier FNV-1a 64-bit hash keys matching the LoD Reborn Java voice mod.
"""

from __future__ import annotations

import collections
import hashlib
import re
import struct
from pathlib import Path
from typing import Any


# Exact 1-to-1 copy of legend.game.types.LodString.fromLodChar
LOD_CHAR_MAP: dict[int, str] = {
    0x00: " ", 0x01: ",", 0x02: ".", 0x03: "·", 0x04: ":", 0x05: "?", 0x06: "!",
    0x07: "_", 0x08: "/", 0x09: "'", 0x0A: '"', 0x0B: "(", 0x0C: ")", 0x0D: "-",
    0x0E: "`", 0x0F: "%", 0x10: "&", 0x11: "*", 0x12: "@", 0x13: "+", 0x14: "~",
    0x53: "[", 0x54: "]", 0x55: ";", 0x56: "□",
}
for _i in range(10):
    LOD_CHAR_MAP[0x15 + _i] = chr(ord("0") + _i)
for _i in range(26):
    LOD_CHAR_MAP[0x1F + _i] = chr(ord("A") + _i)
for _i in range(26):
    LOD_CHAR_MAP[0x39 + _i] = chr(ord("a") + _i)

# Exact copy of legend.game.Text.textboxTextType_80052ba8
TEXTBOX_TEXT_TYPE = [0, 1, 2, 3, 4, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2]

# Exact copy of legend.game.submap.RetailSubmap.cutToSubmap_800d610c
CUT_TO_SUBMAP: list[int] = [
    1, 1, 1, 1, 1, 2, 2, 2, 3, 3, 3, 3, 3, 4, 4, 4,
    4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4,
    4, 4, 4, 4, 4, 4, 5, 5, 5, 5, 5, 5, 5, 6, 6, 6,
    6, 6, 6, 6, 6, 6, 6, 1, 4, 3, 8, 7, 7, 7, 7, 7,
    7, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8,
    8, 8, 8, 8, 8, 8, 9, 9, 9, 9, 9, 9, 9, 9, 9, 10,
    10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 11, 11, 11, 11, 11, 11,
    10, 10, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12,
    12, 12, 13, 13, 13, 13, 13, 13, 13, 13, 13, 13, 14, 14, 14, 14,
    14, 14, 14, 14, 14, 14, 14, 14, 14, 15, 15, 15, 15, 15, 15, 15,
    15, 15, 15, 15, 15, 15, 15, 16, 16, 16, 16, 17, 17, 17, 17, 17,
    17, 17, 17, 17, 17, 17, 17, 17, 17, 17, 17, 18, 18, 18, 18, 18,
    18, 18, 18, 18, 18, 18, 18, 18, 18, 19, 19, 19, 19, 19, 19, 19,
    19, 19, 19, 19, 19, 19, 19, 19, 19, 19, 19, 19, 19, 20, 20, 20,
    20, 20, 20, 20, 20, 20, 20, 21, 21, 21, 19, 19, 20, 20, 20, 22,
    22, 22, 22, 22, 22, 22, 22, 22, 22, 22, 22, 23, 23, 23, 23, 23,
    23, 23, 23, 22, 20, 24, 24, 24, 24, 24, 24, 24, 24, 24, 24, 25,
    25, 25, 25, 25, 26, 26, 26, 26, 26, 26, 26, 26, 26, 26, 26, 27,
    27, 27, 27, 27, 27, 27, 27, 27, 27, 28, 28, 28, 28, 29, 29, 29,
    29, 29, 29, 29, 29, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30,
    30, 27, 27, 31, 31, 31, 31, 32, 32, 32, 32, 32, 32, 32, 32, 32,
    32, 32, 32, 33, 33, 33, 33, 33, 33, 33, 33, 34, 34, 34, 34, 34,
    34, 34, 34, 34, 34, 34, 34, 34, 34, 34, 34, 34, 28, 28, 28, 35,
    35, 35, 35, 35, 35, 35, 35, 35, 35, 35, 35, 36, 36, 37, 37, 37,
    37, 37, 37, 37, 37, 34, 37, 37, 37, 38, 38, 38, 38, 38, 38, 38,
    38, 38, 38, 38, 38, 38, 39, 39, 39, 39, 39, 39, 39, 40, 40, 40,
    40, 40, 40, 40, 40, 40, 40, 40, 40, 40, 40, 40, 40, 41, 41, 41,
    41, 42, 42, 42, 42, 42, 42, 42, 42, 43, 43, 43, 43, 43, 43, 43,
    43, 43, 43, 43, 43, 43, 43, 43, 43, 44, 44, 44, 44, 44, 44, 44,
    44, 45, 45, 45, 58, 58, 58, 58, 58, 58, 58, 58, 58, 46, 46, 46,
    46, 46, 46, 46, 46, 46, 46, 46, 46, 46, 46, 46, 46, 46, 46, 46,
    46, 46, 46, 46, 46, 46, 46, 46, 47, 58, 58, 58, 58, 58, 48, 48,
    49, 49, 49, 49, 49, 49, 49, 49, 49, 49, 49, 49, 49, 49, 49, 49,
    50, 50, 50, 50, 50, 50, 50, 50, 50, 50, 50, 51, 51, 51, 51, 51,
    51, 51, 51, 51, 51, 51, 51, 51, 51, 48, 48, 48, 48, 48, 48, 48,
    48, 56, 52, 53, 53, 53, 53, 53, 53, 54, 54, 54, 54, 54, 54, 54,
    54, 54, 54, 54, 54, 54, 54, 55, 55, 55, 55, 55, 55, 55, 55, 55,
    55, 55, 54, 53, 56, 56, 56, 56, 56, 56, 56, 56, 56, 56, 56, 56,
    56, 56, 56, 56, 56, 56, 56, 56, 56, 56, 56, 56, 56, 56, 56, 8,
    2, 2, 10, 10, 9, 53, 28, 8, 10, 10, 14, 14, 14, 14, 14, 14,
    4, 4, 4, 4, 4, 4, 14, 14, 49, 49, 58, 58, 58, 58, 58, 58,
    13, 10, 18, 18, 18, 53, 20, 20, 20, 20, 20, 20, 20, 20, 32, 32,
    58, 58, 10, 57, 57, 57, 28, 58, 58, 58, 58, 58, 58, 58, 58, 58,
    58, 58, 58, 58, 36, 36, 3, 3, 3, 5, 20, 56, 53, 53, 20, 57,
    57, 51, 51, 51, 51, 19, 32, 54, 54, 54, 54, 51, 13, 50, 50, 50,
    30, 51, 51, 36, 36, 3, 10, 56, 56, 56, 56, 56, 56, 56, 56, 56,
    56, 56, 56, 56, 5, 5, 3, 3, 19, 48, 48, 48, 48, 48, 48, 48,
    48, 48, 48, 48, 48, 48, 48, 48, 48, 48, 48, 48, 48, 48, 48, 48,
    48, 48, 48, 48, 48, 48, 48, 48, 48, 48, 48, 48, 48, 48, 48, 48,
    48, 48, 48, 48, 48, 48, 48, 0,
]

# Human-readable area names for submap IDs (for context in AI Casting Director)
SUBMAP_NAMES: dict[int, str] = {
    1: "Intro_Cutscenes",
    2: "Forest_Opening",
    3: "Seles",
    4: "Hellena_Prison",
    5: "Prairie",
    6: "Limestone_Cave",
    7: "Indels_Castle_Bale",
    8: "Bale",
    9: "Hoax",
    10: "Marshland",
    11: "Volcano_Villude",
    12: "Dragon_Nest",
    13: "Lohan",
    14: "Shrine_of_Shirley",
    15: "Kazas",
    16: "Black_Castle",
    17: "Fletz",
    18: "Twin_Castle_Fletz",
    19: "Barrens",
    20: "Donau",
    21: "Valley_of_Corrupted_Gravity",
    22: "Home_of_Gigantos",
    23: "Queen_Fury",
    24: "Phantom_Ship",
    25: "Lidiera",
    26: "Fueno",
    27: "Undersea_Cavern",
    28: "Prison_Island",
    29: "Furni",
    30: "Evergreen_Forest",
    31: "Wingly_Forest",
    32: "Deningrad",
    33: "Crystal_Palace",
    34: "Neet",
    35: "Forbidden_Land_Kadessa",
    36: "Mountain_of_Mortal_Dragon",
    37: "Kashua_Glacier",
    38: "Tower_of_Flanvel",
    39: "Snowfield",
    40: "Fort_Magrad",
    41: "Vellweb",
    42: "Death_Frontier",
    43: "Ulara",
    44: "Rouge",
    45: "Aglis",
    46: "Zenebatos",
    47: "Mayfil",
    48: "Divine_Tree",
    49: "Moon_That_Never_Sets",
    50: "Moon_Core",
    51: "Ending_Cutscenes",
    57: "Opening_Forest_Feyrbrand",
}

# Deterministic gender cues for generic NPC speaker headers
# ONLY strictly gendered words belong here; gender-neutral titles like
# "Villager", "Child", "Merchant", "Attendant" stay None so AI Director + context decide accurately.
FEMALE_SPEAKER_PATTERNS = re.compile(
    r"\b("
    r"woman|women|girl|lady|ladies|mother|mom|mama|wife|daughter|sister|sisters|"
    r"grandma|grandmother|granny|old\s+woman|young\s+woman|maiden|queen|princess|"
    r"maid|waitress|barmaid|nurse|nun|matron|mistress|sacred\s+sister|female|"
    r"witch|sorceress|goddess|empress|aunt|niece|bride|girlfriend|midwife|nanny|"
    r"pregnant"
    r")\b",
    re.IGNORECASE,
)

MALE_SPEAKER_PATTERNS = re.compile(
    r"\b("
    r"man|men|boy|gentleman|father|dad|papa|husband|son|brother|brothers|"
    r"grandpa|grandfather|old\s+man|young\s+man|king|prince|emperor|lord|sir|"
    r"knight|soldier|guard|warden|commander|captain|general|lieutenant|sergeant|"
    r"sentry|gatekeeper|gate\s+keeper|blacksmith|sailor|crewman|pirate|"
    r"bandit|gangster|priest|monk|bishop|mayor|master|male|uncle|nephew|groom|"
    r"boyfriend|butler|hermit|townsman"
    r")\b",
    re.IGNORECASE,
)

# Non-spoken UI / system / pickup / menu lines that should not be voiced
SKIP_TEXT_PATTERNS = [
    re.compile(r"^dummy_", re.IGNORECASE),
    re.compile(r"^debag\s+menu", re.IGNORECASE),
    re.compile(r"^all\s+event\s+clear\s+mode", re.IGNORECASE),
    re.compile(r"^\s*funds\s*[\d?]*\s*g\s*$", re.IGNORECASE),
    re.compile(r"^\s*\d+\s*g\s*$", re.IGNORECASE),
    re.compile(r"^(?:acquired|obtained|received|got|found)\s+.+", re.IGNORECASE),
    re.compile(r"^(?:dart|party|you)\s+(?:acquired|obtained|received|got|found)\b", re.IGNORECASE),
    re.compile(r"^(?:your\s+)?(?:inventory|goods|item\s+bag|equipment)\s+is\s+full", re.IGNORECASE),
    re.compile(r"^(?:cannot|can't)\s+carry\s+any\s+more", re.IGNORECASE),
    re.compile(r"^(?:hp|mp|sp)\s+(?:and\s+(?:mp|sp)\s+)?(?:was|were|is|are)?\s*(?:fully\s+)?restored", re.IGNORECASE),
    re.compile(r"^(?:save|load)\s+(?:game|data|file)", re.IGNORECASE),
    re.compile(r"^(?:yes|no|buy|sell|stay|rest|leave|exit|cancel|enter|don't enter|go back|continue|quit|done!?)\s*$", re.IGNORECASE),
    re.compile(r"^(?:please\s+)?insert\s+disc\s+\d", re.IGNORECASE),
    re.compile(r"^(?:weapon|item|armor|equipment|magic)\s+shop\s*$", re.IGNORECASE),
    re.compile(r"^[\s\.\!\?\-\~·□,;:0-9/]+$"),
]

# Choice-only lines (e.g. "Yes" / "No" / "Stay at the Inn" / "Don't Stay")
CHOICE_LINE_RE = re.compile(
    r"^(?:yes|no|stay|don't stay|rest|don't rest|buy|sell|leave|enter|don't enter|"
    r"open it|leave it|go ahead|wait|i'm ready|not yet|try again|give up|quit|"
    r"listen|don't listen|explain|skip|okay|never mind|talk|shop|inn)\b",
    re.IGNORECASE,
)


def fnv1a64(text: str) -> int:
    """Standard 64-bit FNV-1a hash over UTF-8 bytes (matches Java VoiceIndex.fnv1a64)."""
    h = 0xCBF29CE484222325
    for b in text.encode("utf-8"):
        h ^= b
        h = (h * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


def fnv1a64_hex(text: str) -> str:
    return f"{fnv1a64(text):016x}"


def normalize_text(text: str) -> str:
    """Normalize display text identically in Python extractor and Java runtime mod.

    - Strips control tags like <VAR:0>, <ACT>, etc.
    - Lowercases ASCII
    - Keeps alphanumeric characters separated by single spaces (drops punctuation/newlines)
    """
    s = re.sub(r"<[^>]+>", " ", text)
    s = s.replace("'", "").replace("’", "")
    out: list[str] = []
    prev_space = True
    for ch in s.lower():
        if ("a" <= ch <= "z") or ("0" <= ch <= "9"):
            out.append(ch)
            prev_space = False
        else:
            if not prev_space:
                out.append(" ")
                prev_space = True
    return "".join(out).strip()


def clean_spoken_text(text: str) -> str:
    """Clean a decoded dialogue page for natural TTS delivery."""
    s = re.sub(r"<VAR:\d+>", "", text)
    s = re.sub(r"<ACT>", "", s)
    s = re.sub(r"<[^>]+>", "", s)
    # Collapse line wraps inside a single dialogue page into natural spaces
    lines = [ln.strip() for ln in s.splitlines() if ln.strip()]
    joined = " ".join(lines)
    joined = re.sub(r"\s+([,.\?!:;])", r"\1", joined)
    joined = re.sub(r"\s{2,}", " ", joined).strip()
    return joined


SPEAKER_HEADER_RE = re.compile(r"^[A-Z][A-Za-z0-9'\-\.\s]{0,26}$")
NON_SPEAKER_FIRST_WORDS = {
    "the", "a", "an", "i", "we", "you", "they", "he", "she", "it", "this", "that",
    "these", "those", "here", "there", "where", "when", "what", "who", "why", "how",
    "if", "but", "and", "or", "so", "no", "yes", "not", "do", "don't", "did", "can",
    "can't", "will", "would", "could", "should", "must", "may", "might", "let", "let's",
    "please", "sorry", "thank", "thanks", "wait", "stop", "come", "go", "look", "listen",
    "watch", "be", "is", "are", "was", "were", "have", "has", "had", "my", "our", "your",
    "his", "her", "their", "its", "all", "some", "any", "every", "just", "only", "now",
    "then", "well", "oh", "ah", "hey", "hi", "hello", "goodbye", "bye", "hmm", "huh",
    "acquired", "obtained", "received", "found", "cannot", "inventory", "funds",
}


def looks_like_speaker_header(line: str, known_speakers: set[str] | None = None) -> bool:
    """Detect whether line 0 of a LodString is a speaker nameplate (yellow header in HAS_NAME boxes)."""
    s = line.strip()
    if not s or len(s) > 34:
        return False
    if any(ch in s for ch in ('"', '?', '!', ',', ';', ':', '(', ')', '/')):
        return False
    if s.endswith(".") and not re.match(r"^(?:Mr|Mrs|Ms|Dr|St|Capt|Gen|Lt|Sgt)\.", s):
        return False
    if known_speakers and normalize_text(s) in known_speakers:
        return True
    if not SPEAKER_HEADER_RE.match(s):
        return False
    words = s.split()
    if len(words) > 5:
        return False
    if words[0].lower() in NON_SPEAKER_FIRST_WORDS:
        return False
    # Speaker headers are Title Case (e.g. "Dart", "Old Man", "Sandora Soldier", "Shana's mother")
    minor_words = {"of", "the", "in", "at", "on", "to", "a", "an", "and", "for", "with", "mother", "father", "mom", "dad"}
    for idx, w in enumerate(words):
        if idx > 0 and w.lower() in minor_words:
            continue
        if not w[0].isupper():
            return False
    return True


def decode_lod_pages(
    ops: tuple[int, ...],
    word_idx: int,
    has_name: bool,
    known_speakers: set[str] | None = None,
) -> list[tuple[str, str]]:
    """Decode a LodString at ops[word_idx] into a list of (speaker, page_text) tuples.

    Matches legend.game.Text.processTextboxCharacter:
      - 0xa0ff / 0xffff -> END
      - 0xa1xx -> newline ('\\n')
      - 0xa2xx -> BUTTON (pause/page break; dirty box)
      - 0xa3xx -> MULTIBOX (clean box page break)
      - 0xa5..0xb2 -> speed/pause/colour/var/offset/sauto/element/arrow
      - 0xc0xx -> input action (inline ASCII bytes of length xx)
    """
    pages_raw: list[str] = []
    buf: list[str] = []

    idx = word_idx
    half = 0
    max_chars = 4096
    seen = 0

    while idx < len(ops) and seen < max_chars:
        w = ops[idx]
        c = (w & 0xFFFF) if half == 0 else ((w >> 16) & 0xFFFF)
        half ^= 1
        if half == 0:
            idx += 1
        seen += 1

        if c == 0xA0FF or c == 0xFFFF:
            break

        hi = c >> 8
        if hi == 0xA0:
            break
        elif hi == 0xA1:
            buf.append("\n")
        elif hi in (0xA2, 0xA3):
            pages_raw.append("".join(buf))
            buf.clear()
            if hi == 0xA3 and idx < len(ops):
                nw = ops[idx]
                nc = (nw & 0xFFFF) if half == 0 else ((nw >> 16) & 0xFFFF)
                if (nc >> 8) == 0xA1:
                    half ^= 1
                    if half == 0:
                        idx += 1
        elif hi == 0xA8:
            buf.append(f"<VAR:{c & 0xFF}>")
        elif hi == 0xC0:
            length = c & 0xFF
            skip_hw = (length + 1) // 2
            for _ in range(skip_hw):
                if idx >= len(ops):
                    break
                half ^= 1
                if half == 0:
                    idx += 1
            buf.append("<ACT>")
        elif hi in (0xA5, 0xA6, 0xA7, 0xAD, 0xAE, 0xB0, 0xB1, 0xB2):
            if hi == 0xB0 and idx < len(ops):
                nw = ops[idx]
                nc = (nw & 0xFFFF) if half == 0 else ((nw >> 16) & 0xFFFF)
                if (nc >> 8) == 0xA1:
                    half ^= 1
                    if half == 0:
                        idx += 1
        elif c in LOD_CHAR_MAP:
            buf.append(LOD_CHAR_MAP[c])
        else:
            # Unknown / Shift-JIS Japanese debug string -> skip cleanly
            return []

    if buf or not pages_raw:
        pages_raw.append("".join(buf))

    results: list[tuple[str, str]] = []
    sticky_speaker = ""

    for p_idx, raw_page in enumerate(pages_raw):
        raw_page = raw_page.strip("\n")
        if not raw_page.strip():
            continue
        speaker = ""
        body = raw_page
        lines_split = raw_page.split("\n", 1)
        first_line = lines_split[0].strip()

        if p_idx == 0:
            # In mixed submap string tables, named dialogue lines have the speaker header on line 0
            # while speech-bubble/narration entries in the same table omit line 0.
            if len(lines_split) == 2 and looks_like_speaker_header(first_line, known_speakers):
                speaker = first_line
                sticky_speaker = first_line
                body = lines_split[1]
            else:
                body = raw_page
        else:
            if len(lines_split) == 2 and looks_like_speaker_header(first_line, known_speakers):
                speaker = first_line
                sticky_speaker = first_line
                body = lines_split[1]
            else:
                speaker = sticky_speaker
                body = raw_page

        results.append((speaker, body))

    return results


def _read_inline_string_table(ops: tuple[int, ...], tbl_word: int) -> list[int]:
    """Read the string offset table at ops[tbl_word].

    Legend of Dragoon stores per-object string tables as an array of relative word
    offsets starting at tbl_word (each >= `first` — NOT always strictly increasing when
    dialogue entries were inserted or reordered!), immediately followed by a parallel
    metadata array (whose offsets are < `first`).
    """
    n_words = len(ops)
    if tbl_word < 0 or tbl_word >= n_words:
        return []
    first = ops[tbl_word]
    if first == 0 or first >= n_words - tbl_word:
        return []

    targets: list[int] = []
    max_entries = min(first, n_words - tbl_word, 2048)
    for k in range(max_entries):
        off = ops[tbl_word + k]
        # Parallel metadata array begins with an offset pointing into the table header (< first)
        if off < first or off >= n_words - tbl_word:
            break
        targets.append(tbl_word + off)
    return targets


def scan_script_file(path: Path, known_speakers: set[str] | None = None) -> list[dict[str, Any]]:
    """Scan a single LoD Reborn ScriptFile binary for all textbox CALL instructions."""
    raw = path.read_bytes()
    n_words = len(raw) // 4
    if n_words < 4:
        return []
    ops = struct.unpack(f"<{n_words}I", raw[: n_words * 4])

    # Collect referenced string tables & direct inline string pointers along with their textbox metadata
    table_flags: dict[int, set[int]] = collections.defaultdict(set)
    direct_refs: dict[int, tuple[int, int, int]] = {}  # str_word -> (op_offset, subfunc, text_type)
    table_order: list[tuple[int, int, int]] = []  # (op_offset, subfunc, tbl_word)
    seen_tables: set[int] = set()

    # Subfunc -> (packed_or_type_param_idx, string_param_idx, is_packed)
    TEXTBOX_SUBFUNCS = {
        194: (1, 2, False),  # Text::scriptSetTextboxContents(index, type, text)
        198: (2, 5, True),   # SMap::scriptAddSobjTextbox(index, sobjIdx, packedData, w, h, text)
        200: (1, 6, True),   # Text::scriptAddTextbox(index, packedData, x, y, w, h, text)
    }

    for i, w in enumerate(ops):
        if (w & 0xFF) != 56:  # OpType.CALL = 56
            continue
        pcount = (w >> 8) & 0xFF
        subfunc = (w >> 16) & 0xFFFF
        if subfunc not in TEXTBOX_SUBFUNCS:
            continue
        type_pidx, str_pidx, is_packed = TEXTBOX_SUBFUNCS[subfunc]
        if pcount <= str_pidx or pcount > 12:
            continue

        pos = i + 1
        params: list[tuple[str, int]] = []
        valid = True
        for _ in range(pcount):
            if pos >= n_words:
                valid = False
                break
            pw = ops[pos]
            ptype = pw >> 24
            pos += 1
            if ptype == 0x01:  # immediate next word
                if pos >= n_words:
                    valid = False
                    break
                params.append(("imm", ops[pos]))
                pos += 1
            elif ptype == 0x09:  # INLINE_1 direct string offset
                off = struct.unpack("<h", struct.pack("<H", pw & 0xFFFF))[0]
                params.append(("inl", i + off))
            elif ptype in (0x0A, 0x0B, 0x13, 0x14):  # INLINE_TABLE relative to commandStart
                off = struct.unpack("<h", struct.pack("<H", pw & 0xFFFF))[0]
                params.append(("tbl", i + off))
            elif ptype in (0x0C, 0x15, 0x16, 0x17, 0x24):
                if pos >= n_words:
                    valid = False
                    break
                params.append(("other", pw))
                pos += 1
            elif ptype == 0x21:  # inline string registry ID
                ln = (pw >> 16) & 0xFF
                params.append(("reg", pw))
                pos += (ln + 3) // 4
            elif ptype <= 0x24:
                params.append(("other", pw))
            else:
                valid = False
                break

        if not valid or len(params) <= str_pidx:
            continue

        text_type = 0
        if type_pidx < len(params) and params[type_pidx][0] == "imm":
            val = params[type_pidx][1]
            text_type = TEXTBOX_TEXT_TYPE[(val >> 8) & 0xF] if is_packed else val

        kind, target = params[str_pidx]
        if kind == "inl" and 0 <= target < n_words:
            prev = direct_refs.get(target)
            if prev is None or text_type == 4:
                direct_refs[target] = (i, subfunc, text_type)
        elif kind == "tbl" and 0 <= target < n_words:
            table_flags[target].add(text_type)
            if target not in seen_tables:
                seen_tables.add(target)
                table_order.append((i, subfunc, target))

    found: list[dict[str, Any]] = []
    seen_str_words: set[int] = set()

    # 1. Expand all referenced string tables (preserving exact in-file dialogue order)
    for op_off, subfunc, tbl_word in table_order:
        ttypes = table_flags[tbl_word]
        has_name_table = 4 in ttypes
        main_tt = 4 if has_name_table else (3 if 3 in ttypes else (1 if 1 in ttypes else 0))
        for str_word in _read_inline_string_table(ops, tbl_word):
            if str_word in seen_str_words:
                continue
            seen_str_words.add(str_word)
            pages = decode_lod_pages(ops, str_word, has_name=has_name_table, known_speakers=known_speakers)
            if not pages:
                continue
            found.append(
                {
                    "op_offset": op_off,
                    "str_offset": str_word,
                    "subfunc": subfunc,
                    "text_type": main_tt,
                    "has_name": any(bool(spk) for spk, _ in pages),
                    "pages": pages,
                }
            )

    # 2. Direct inline strings (0x09)
    for str_word, (op_off, subfunc, tt) in sorted(direct_refs.items()):
        if str_word in seen_str_words:
            continue
        seen_str_words.add(str_word)
        pages = decode_lod_pages(ops, str_word, has_name=(tt == 4), known_speakers=known_speakers)
        if not pages:
            continue
        found.append(
            {
                "op_offset": op_off,
                "str_offset": str_word,
                "subfunc": subfunc,
                "text_type": tt,
                "has_name": any(bool(spk) for spk, _ in pages),
                "pages": pages,
            }
        )

    return found


def build_alias_lookup(cast_cfg: dict[str, Any]) -> tuple[dict[str, str], dict[str, str]]:
    """Build exact speaker-label lookup tables: (locked_named_map, npc_alias_map)."""
    locked: dict[str, str] = {}
    npc_aliases: dict[str, str] = {}
    for cid, spec in cast_cfg.items():
        role = spec.get("role", "npc")
        names = [spec.get("display_name", "")] + list(spec.get("aliases") or [])
        for name in names:
            k = normalize_text(name)
            if not k:
                continue
            if role in ("main", "named_npc"):
                locked.setdefault(k, cid)
            else:
                npc_aliases.setdefault(k, cid)
    return locked, npc_aliases


def infer_gender_hint(speaker_label: str) -> str | None:
    """Return 'FEMALE', 'MALE', or None for a generic NPC speaker header."""
    if not speaker_label:
        return None
    # Check female first because 'woman' contains 'man' as substring (word boundaries handle it too)
    if FEMALE_SPEAKER_PATTERNS.search(speaker_label):
        return "FEMALE"
    if MALE_SPEAKER_PATTERNS.search(speaker_label):
        return "MALE"
    return None


def deterministic_gendered_npc_cast(speaker_label: str, hint_gender: str | None, sobj_idx: int) -> str:
    """Pick a deterministic gender-matched NPC voice archetype using whole-word regex matching."""
    low = speaker_label.lower().strip()
    if hint_gender == "FEMALE":
        if re.search(r"\b(?:girl|little\s+girl)\b", low):
            return "npc_f_girl"
        if re.search(r"\b(?:old|grandma|grandmother|granny|elder)\b", low):
            return "npc_f_elder_1" if (sobj_idx % 2 == 0) else "npc_f_elder_2"
        if re.search(r"\bwingly\b", low):
            return "npc_f_wingly"
        if re.search(r"\b(?:queen|princess|lady|noble|sacred|sister|nun)\b", low):
            return "npc_f_noble"
        if re.search(r"\b(?:guard|knight|soldier|amazon)\b", low):
            return "npc_f_soldier"
        if re.search(r"\b(?:shop|inn|clerk|nurse|maid|attendant|clinic|midwife)\b", low):
            return "npc_f_merchant"
        pool = ("npc_f_villager_1", "npc_f_villager_2", "npc_f_villager_3")
        return pool[sobj_idx % len(pool)]

    if hint_gender == "MALE":
        if re.search(r"\b(?:boy|little\s+boy)\b", low):
            return "npc_m_boy"
        if re.search(r"\b(?:old|grandpa|grandfather|elder|chief|mayor|hermit)\b", low):
            return "npc_m_elder_1" if (sobj_idx % 2 == 0) else "npc_m_elder_2"
        if re.search(r"\bwingly\b", low):
            return "npc_m_wingly"
        if re.search(r"\b(?:knight|royal\s+guard|gatekeeper|gate\s+keeper)\b", low):
            return "npc_m_knight_1"
        if re.search(r"\b(?:soldier|guard|warden|sentry|commander)\b", low):
            return "npc_m_soldier_2"
        if re.search(r"\b(?:merchant|shop|inn|peddler|master)\b", low):
            return "npc_m_merchant"
        if re.search(r"\b(?:king|prince|emperor|noble|lord|minister|scholar|doctor|priest|monk|bishop)\b", low):
            return "npc_m_noble"
        if re.search(r"\b(?:sailor|crew|crewman|pirate|bandit|gangster|thief|hunter)\b", low):
            return "npc_m_sailor"
        pool = ("npc_m_villager_1", "npc_m_villager_2", "npc_m_villager_3")
        return pool[sobj_idx % len(pool)]

    return "unassigned"


def should_skip_line(speaker: str, text: str, raw_body: str, is_selection: bool) -> tuple[bool, str]:
    """Return (skip, reason) for non-spoken UI/system prompts."""
    if not text or len(text) < 2:
        return True, "empty"
    if not re.search(r"[A-Za-z]", text):
        return True, "no_letters"
    if "<ACT>" in raw_body and not speaker:
        return True, "button_tutorial_prompt"
    if "<VAR:" in raw_body and not speaker:
        return True, "dynamic_var_notice"
    for pat in SKIP_TEXT_PATTERNS:
        if pat.match(text):
            return True, "system_ui"
    if is_selection and not speaker:
        # Pure choice menu box (e.g., "Stay\nDon't stay")
        raw_lines = [ln.strip() for ln in raw_body.splitlines() if ln.strip()]
        if raw_lines and all(len(ln) <= 28 and CHOICE_LINE_RE.match(ln) for ln in raw_lines):
            return True, "choice_menu"
    return False, ""


def iter_newroot_submap_scripts(
    severed_chains_dir: Path,
    submap_ids: set[int] | None = None,
    drgn_discs: set[int] | None = None,
) -> list[dict[str, Any]]:
    """Enumerate unique (disc, script_dir, cut, submap_id) entries from NEWROOT.RDT."""
    newroot_path = severed_chains_dir / "files" / "SUBMAP" / "NEWROOT.RDT"
    if not newroot_path.is_file():
        raise FileNotFoundError(f"Missing LoD Reborn NEWROOT.RDT: {newroot_path}")
    data = newroot_path.read_bytes()

    entries: list[dict[str, Any]] = []
    seen_dirs: set[tuple[int, int]] = set()

    max_cuts = min(len(CUT_TO_SUBMAP), len(data) // 8)
    for cut in range(1, max_cuts):  # cut 0 is the unused retail DEBAG MENU debug room
        submap_id = CUT_TO_SUBMAP[cut]
        if submap_id <= 0:
            continue
        if submap_ids is not None and submap_id not in submap_ids:
            continue

        early, late = struct.unpack_from("<HH", data, cut * 8)
        candidates = []
        for variant, packed in (("early", early), ("late", late)):
            if packed == 0:
                continue
            d_idx = packed >> 13  # 0..3 -> DRGN21..DRGN24
            if d_idx > 3:
                continue
            disc = d_idx + 1
            if drgn_discs is not None and disc not in drgn_discs:
                continue
            file_index = (packed & 0x1FFF) * 3 + 4
            script_dir_num = file_index + 2
            candidates.append((disc, script_dir_num, variant))

        for disc, script_dir_num, variant in candidates:
            key = (disc, script_dir_num)
            if key in seen_dirs:
                continue
            script_dir = severed_chains_dir / "files" / "SECT" / f"DRGN2{disc}.BIN" / str(script_dir_num)
            if not script_dir.is_dir():
                continue
            seen_dirs.add(key)
            entries.append(
                {
                    "cut": cut,
                    "submap_id": submap_id,
                    "submap_name": SUBMAP_NAMES.get(submap_id, f"Submap_{submap_id:02d}"),
                    "disc": disc,
                    "script_dir_num": script_dir_num,
                    "variant": variant,
                    "script_dir": script_dir,
                }
            )

    return entries


def extract_manifest(
    severed_chains_dir: str | Path,
    cast_cfg: dict[str, Any],
    slice_name: str = "opening_slice",
    submap_ids: list[int] | None = None,
    drgn_discs: list[int] | None = None,
    include_battle: bool = True,
) -> dict[str, Any]:
    """Extract all dialogue lines for the requested slice into a structured JSON manifest."""
    sc_dir = Path(severed_chains_dir)
    locked_map, npc_alias_map = build_alias_lookup(cast_cfg)
    known_speakers = set(locked_map.keys()) | set(npc_alias_map.keys())

    submap_filter = set(submap_ids) if submap_ids is not None else None
    disc_filter = set(drgn_discs) if drgn_discs is not None else None

    script_dirs = iter_newroot_submap_scripts(
        sc_dir,
        submap_ids=submap_filter,
        drgn_discs=disc_filter,
    )

    lines: list[dict[str, Any]] = []
    canonical_dedup: dict[tuple[str, str], tuple[str, str]] = {}
    seen_cut_page: set[tuple[str, int, str, str]] = set()

    def _add_block(
        map_key: str,
        submap_id: int,
        area_name: str,
        disc: int,
        cut: int,
        sobj_idx: int,
        block: dict[str, Any],
        page_counter: list[int],
    ) -> None:
        is_selection = block["text_type"] == 3
        for sub_pidx, (speaker_raw, body_raw) in enumerate(block["pages"]):
            speaker = speaker_raw.strip()
            spoken = clean_spoken_text(body_raw)
            spk_norm = normalize_text(speaker)
            full_norm = normalize_text(body_raw)

            # Deduplicate identical lines copied across disc variants of the same cut
            cut_sig = (map_key, sobj_idx, spk_norm, full_norm)
            if full_norm and cut_sig in seen_cut_page:
                continue
            if full_norm:
                seen_cut_page.add(cut_sig)

            page_idx = page_counter[0]
            page_counter[0] += 1

            first_line_raw = next((ln.strip() for ln in body_raw.splitlines() if ln.strip()), "")
            first_norm = normalize_text(first_line_raw)

            # Battle scripts (DRGN1.BIN) contain monster skill popups ("Attack 1", "Stunned");
            # keep only named character/boss speech in BATTLE.
            if map_key == "BATTLE" and not speaker:
                skip = True
                skip_reason = "battle_action_popup"
            else:
                skip, skip_reason = should_skip_line(speaker, spoken, body_raw, is_selection)

            # Resolve speaker & gender
            cast_id = "unassigned"
            needs_director = True
            gender_hint: str | None = None

            if spk_norm and spk_norm in locked_map:
                cast_id = locked_map[spk_norm]
                needs_director = False
                gender_hint = cast_cfg[cast_id]["gender"]
            elif speaker:
                gender_hint = infer_gender_hint(speaker)
                if gender_hint:
                    cast_id = deterministic_gendered_npc_cast(speaker, gender_hint, sobj_idx)
                    # Keep needs_director=True so Gemini Director refines situational style & distinct voices within same gender
                    needs_director = True
                elif spk_norm in npc_alias_map:
                    cast_id = npc_alias_map[spk_norm]
                    gender_hint = cast_cfg[cast_id]["gender"]
                    needs_director = True
            else:
                # Unnamed narration or unlabelled dialogue box
                cast_id = "unassigned"
                needs_director = True

            line_id = f"{map_key}_o{sobj_idx:02d}_p{page_idx:04d}"

            # Deduplicate identical (cast_id, normalized_text) clips across duplicate cuts/variants
            dedup_key = (cast_id if not needs_director else f"{map_key}:{cast_id}:{spk_norm}", full_norm)
            if not skip and full_norm and dedup_key in canonical_dedup:
                canonical_id, rel_mp3 = canonical_dedup[dedup_key]
            else:
                h8 = hashlib.sha1(f"{line_id}|{spk_norm}|{full_norm}".encode("utf-8")).hexdigest()[:8]
                canonical_id = f"{map_key}_{page_idx:04d}_{h8}"
                rel_mp3 = f"{map_key}/{canonical_id}.mp3"
                if not skip and full_norm:
                    canonical_dedup[dedup_key] = (canonical_id, rel_mp3)

            default_style = (
                cast_cfg[cast_id]["default_style"]
                if cast_id in cast_cfg
                else "earnest high-fantasy JRPG dialogue"
            )

            lines.append(
                {
                    "id": line_id,
                    "canonical_id": canonical_id,
                    "map": map_key,
                    "submap_id": submap_id,
                    "area_name": area_name,
                    "disc": disc,
                    "cut": cut,
                    "sobj_idx": sobj_idx,
                    "page_idx": page_idx,
                    "sub_page": sub_pidx,
                    "has_name": block["has_name"],
                    "is_choice": is_selection,
                    "speaker_label": speaker,
                    "speaker_norm": spk_norm,
                    "gender_hint": gender_hint,
                    "cast_id": cast_id,
                    "needs_director": needs_director,
                    "style": default_style,
                    "text": spoken,
                    "full_norm": full_norm,
                    "first_norm": first_norm,
                    "rel_mp3": rel_mp3,
                    "skip": skip,
                    "skip_reason": skip_reason,
                }
            )

    # 1. Submap scripts (DRGN21..24)
    for sd in script_dirs:
        submap_id = sd["submap_id"]
        area_name = sd["submap_name"]
        map_key = f"SM{submap_id:02d}_C{sd['cut']:03d}"
        page_counter = [0]

        script_files = sorted(
            [p for p in sd["script_dir"].iterdir() if p.is_file() and p.name.isdigit()],
            key=lambda p: int(p.name),
        )
        # RetailSubmap.prepareSobjs: 0 = controller, 1..N-2 = submap objects, last file = metadata/empty
        for sf in script_files:
            sobj_idx = int(sf.name)
            blocks = scan_script_file(sf, known_speakers=known_speakers)
            for block in blocks:
                _add_block(
                    map_key=map_key,
                    submap_id=submap_id,
                    area_name=area_name,
                    disc=sd["disc"],
                    cut=sd["cut"],
                    sobj_idx=sobj_idx,
                    block=block,
                    page_counter=page_counter,
                )

    # 2. Battle story dialogue scripts (DRGN1.BIN)
    if include_battle:
        drgn1_dir = sc_dir / "files" / "SECT" / "DRGN1.BIN"
        if drgn1_dir.is_dir():
            battle_files = sorted(
                [p for p in drgn1_dir.iterdir() if p.is_file() and p.name.isdigit()],
                key=lambda p: int(p.name),
            )
            page_counter = [0]
            for bf in battle_files:
                b_idx = int(bf.name)
                blocks = scan_script_file(bf, known_speakers=known_speakers)
                for block in blocks:
                    _add_block(
                        map_key="BATTLE",
                        submap_id=0,
                        area_name="Battle_Dialogue",
                        disc=1,
                        cut=b_idx,
                        sobj_idx=b_idx,
                        block=block,
                        page_counter=page_counter,
                    )

    # Build summary stats
    by_cast: collections.Counter[str] = collections.Counter()
    by_gender: collections.Counter[str] = collections.Counter()
    speakers_seen: collections.Counter[str] = collections.Counter()
    active_n = 0
    unique_clips: set[str] = set()
    for e in lines:
        if not e["skip"]:
            active_n += 1
            by_cast[e["cast_id"]] += 1
            if e["cast_id"] in cast_cfg:
                by_gender[cast_cfg[e["cast_id"]]["gender"]] += 1
            elif e.get("gender_hint"):
                by_gender[e["gender_hint"]] += 1
            else:
                by_gender["UNASSIGNED"] += 1
            if e["speaker_label"]:
                speakers_seen[e["speaker_label"]] += 1
            unique_clips.add(e["canonical_id"])

    return {
        "game": "The Legend of Dragoon (LoD Reborn)",
        "slice": slice_name,
        "summary": {
            "total_pages": len(lines),
            "active_lines": active_n,
            "unique_clips": len(unique_clips),
            "skipped_lines": len(lines) - active_n,
            "by_gender": dict(by_gender),
            "by_cast": dict(by_cast.most_common()),
            "top_speakers": dict(speakers_seen.most_common(60)),
        },
        "lines": lines,
    }


if __name__ == "__main__":
    import json

    root = Path(__file__).resolve().parent.parent
    cast_cfg = json.loads((root / "config" / "cast.json").read_text(encoding="utf-8"))
    pack_cfg = json.loads((root / "config" / "pack.json").read_text(encoding="utf-8"))
    manifest = extract_manifest(
        severed_chains_dir=pack_cfg["severed_chains_dir"],
        cast_cfg=cast_cfg,
        slice_name="opening_slice",
        submap_ids=pack_cfg["slices"]["opening_slice"]["submap_ids"],
        include_battle=False,
    )
    print(json.dumps(manifest["summary"], indent=2))
    print("\n--- SAMPLE OPENING LINES ---")
    shown = 0
    for ln in manifest["lines"]:
        if ln["skip"]:
            continue
        print(f"[{ln['map']} | {ln['area_name']}] {ln['speaker_label'] or '(none)'} -> {ln['cast_id']} ({ln['gender_hint']}): {ln['text']!r}")
        shown += 1
        if shown >= 25:
            break
