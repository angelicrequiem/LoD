"""Builds config/cast.json from config/main_characters.json + named LoD NPCs + gendered NPC archetype pools."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAIN_DICT = json.loads((ROOT / "config" / "main_characters.json").read_text(encoding="utf-8"))


def _entry(
    display_name: str,
    role: str,
    gender: str,
    language_code: str,
    prompt: str,
    prebuilt_voice: str,
    default_style: str,
    aliases: list[str] | None = None,
    dictionary_meta: dict | None = None,
) -> dict:
    d = {
        "display_name": display_name,
        "role": role,
        "gender": gender.upper(),
        "prebuilt_voice": prebuilt_voice,
        "default_style": default_style,
        "aliases": aliases or [],
        "design": {
            "gender": gender.upper(),
            "language_code": language_code,
            "prompt": prompt,
        },
    }
    if dictionary_meta:
        d["dictionary"] = dictionary_meta
    return d


def build_cast() -> dict[str, dict]:
    pc = MAIN_DICT["voice_casting"]["playable_characters"]
    kv = MAIN_DICT["voice_casting"]["key_npcs_and_villains"]

    cast: dict[str, dict] = {}

    # ---- 9 Playable Characters (verbatim from config/main_characters.json) ----
    cast["dart"] = _entry(
        "Dart Feld",
        "main",
        "MALE",
        "en-US",
        pc["Dart Feld"]["voice_direction_prompt"],
        "Fenrir",
        "earnest, determined, grounded heroic swordsman",
        aliases=["Dart", "Dart Feld"],
        dictionary_meta=pc["Dart Feld"],
    )
    cast["shana"] = _entry(
        "Shana",
        "main",
        "FEMALE",
        "en-US",
        pc["Shana"]["voice_direction_prompt"],
        "Leda",
        "warm, gentle, earnest, quietly devoted",
        aliases=["Shana"],
        dictionary_meta=pc["Shana"],
    )
    cast["lavitz"] = _entry(
        "Lavitz Slambert",
        "main",
        "MALE",
        "en-GB",
        pc["Lavitz Slambert"]["voice_direction_prompt"],
        "Orus",
        "chivalrous, warm, noble, reassuring brotherhood",
        aliases=["Lavitz", "Lavitz Slambert"],
        dictionary_meta=pc["Lavitz Slambert"],
    )
    cast["rose"] = _entry(
        "Rose",
        "main",
        "FEMALE",
        "en-GB",
        pc["Rose"]["voice_direction_prompt"],
        "Erinome",
        "cool, stoic, economical, ancient weariness",
        aliases=["Rose", "Black Monster"],
        dictionary_meta=pc["Rose"],
    )
    cast["haschel"] = _entry(
        "Haschel",
        "main",
        "MALE",
        "en-US",
        pc["Haschel"]["voice_direction_prompt"],
        "Gacrux",
        "boisterous, jovial, gravelly martial arts master",
        aliases=["Haschel", "Old Man Haschel"],
        dictionary_meta=pc["Haschel"],
    )
    cast["albert"] = _entry(
        "Albert",
        "main",
        "MALE",
        "en-GB",
        pc["Albert"]["voice_direction_prompt"],
        "Algenib",
        "regal, poised, articulate, courteous scholar-king",
        aliases=["Albert", "King Albert"],
        dictionary_meta=pc["Albert"],
    )
    cast["meru"] = _entry(
        "Meru",
        "main",
        "FEMALE",
        "en-US",
        pc["Meru"]["voice_direction_prompt"],
        "Zephyr",
        "bright, bubbly, cheeky, bouncy enthusiasm",
        aliases=["Meru"],
        dictionary_meta=pc["Meru"],
    )
    cast["kongol"] = _entry(
        "Kongol",
        "main",
        "MALE",
        "en-US",
        pc["Kongol"]["voice_direction_prompt"],
        "Charon",
        "deep, slow, rumbling, blunt honorable giant",
        aliases=["Kongol"],
        dictionary_meta=pc["Kongol"],
    )
    cast["miranda"] = _entry(
        "Miranda",
        "main",
        "FEMALE",
        "en-US",
        pc["Miranda"]["voice_direction_prompt"],
        "Kore",
        "crisp, fierce, brisk, commanding authority",
        aliases=["Miranda", "First Sacred Sister Miranda"],
        dictionary_meta=pc["Miranda"],
    )

    # ---- 5 Key NPCs & Villains (verbatim from config/main_characters.json) ----
    cast["lloyd"] = _entry(
        "Lloyd",
        "main",
        "MALE",
        "en-GB",
        kv["Lloyd"]["voice_direction_prompt"],
        "Rasalgethi",
        "silky, detached, eerily calm, coldly polite",
        aliases=["Lloyd", "Silver Haired Man", "Man in Hood", "Hooded Man"],
        dictionary_meta=kv["Lloyd"],
    )
    cast["zieg"] = _entry(
        "Zieg Feld (Emperor Diaz)",
        "main",
        "MALE",
        "en-US",
        kv["Zieg Feld (Emperor Diaz)"]["voice_direction_prompt"],
        "Enceladus",
        "deep, stately, authoritative ancient warrior",
        aliases=["Zieg", "Zieg Feld", "Emperor Diaz", "Diaz"],
        dictionary_meta=kv["Zieg Feld (Emperor Diaz)"],
    )
    cast["melbu_frahma"] = _entry(
        "Melbu Frahma",
        "main",
        "MALE",
        "en-GB",
        kv["Melbu Frahma"]["voice_direction_prompt"],
        "Orus",
        "imperious, ceremonial, dripping aristocratic contempt",
        aliases=["Melbu", "Melbu Frahma", "Frahma"],
        dictionary_meta=kv["Melbu Frahma"],
    )
    cast["emperor_doel"] = _entry(
        "Emperor Doel",
        "main",
        "MALE",
        "en-GB",
        kv["Emperor Doel"]["voice_direction_prompt"],
        "Charon",
        "stern, slow, iron-willed martial authority",
        aliases=["Doel", "Emperor Doel", "Imperial Majesty Doel"],
        dictionary_meta=kv["Emperor Doel"],
    )
    cast["lenus"] = _entry(
        "Lenus",
        "main",
        "FEMALE",
        "en-US",
        kv["Lenus"]["voice_direction_prompt"],
        "Despina",
        "sly, taunting, playful arrogance with venomous edge",
        aliases=["Lenus"],
        dictionary_meta=kv["Lenus"],
    )

    # ---- Named Story NPCs & Bosses (each with a unique voice & exact gender) ----
    named_specs = [
        # Disc 1 - Serdio
        (
            "fruegel", "Warden Fruegel", "MALE", "en-US",
            "A brutal, sadistic middle-aged prison warden in his forties with a rough, sneering, booming bass-baritone and cruel, bullying cadence.",
            "Gacrux", "brutal, sneering, booming, sadistic",
            ["Fruegel", "Warden Fruegel"],
        ),
        (
            "greham", "Greham", "MALE", "en-GB",
            "A bitter, treacherous veteran Dragoon knight in his late thirties with a raspy, brooding baritone and cold, resentful British-inflected cadence.",
            "Umbriel", "bitter, raspy, brooding, treacherous",
            ["Greham"],
        ),
        (
            "minister_noish", "Minister Noish", "MALE", "en-GB",
            "A wise, gentle, dignified elderly royal minister in his sixties with a warm, measured Received Pronunciation baritone and scholarly poise.",
            "Iapetus", "wise, gentle, scholarly, dignified",
            ["Noish", "Minister Noish"],
        ),
        (
            "commander", "Commander", "MALE", "en-US",
            "A harsh, arrogant Sandora field commander in his thirties with a loud, barking military baritone and impatient, ruthless delivery.",
            "Fenrir", "harsh, barking, arrogant military",
            ["Commander", "Sandora Commander"],
        ),
        (
            "tasman", "Master Tasman", "MALE", "en-US",
            "A stern, hearty veteran swordsmanship instructor in his fifties with a gruff, weathered baritone and encouraging drill-master cadence.",
            "Gacrux", "gruff, hearty, seasoned mentor",
            ["Tasman", "Master Tasman"],
        ),
        (
            "plos", "Plos", "MALE", "en-US",
            "A brave, hot-headed young Seles village defender in his early twenties with an earnest, urgent General American tenor.",
            "Puck", "earnest, urgent, brave young villager",
            ["Plos"],
        ),
        (
            "martel", "Martel", "FEMALE", "en-US",
            "A devoted, warm-hearted traveling mother in her thirties with a gentle, wistful mezzo-soprano filled with quiet hope and gratitude.",
            "Vindemiatrix", "gentle, wistful, warm, devoted",
            ["Martel"],
        ),
        (
            "mrs_slambert", "Mrs. Slambert", "FEMALE", "en-GB",
            "A gracious, tender-hearted noble mother in her fifties with a soft, dignified British alto filled with maternal warmth and quiet grief.",
            "Sulafat", "gracious, tender, maternal, dignified",
            ["Mrs. Slambert", "Lavitz's Mother", "Lavitz's mother"],
        ),
        (
            "drake", "Drake the Bandit", "MALE", "en-US",
            "A swaggering, rough-edged mountain bandit leader in his thirties with a gravelly, cocky American baritone and mocking laugh.",
            "Fenrir", "swaggering, gravelly, cocky bandit",
            ["Drake", "Drake the Bandit"],
        ),
        (
            "shirley", "Shirley", "FEMALE", "en-GB",
            "An ancient, serene, ethereal White Silver Dragoon spirit with a luminous, compassionate soprano and echoing, timeless grace.",
            "Autonoe", "serene, luminous, ethereal, compassionate",
            ["Shirley"],
        ),
        (
            "dabas", "Dabas", "MALE", "en-US",
            "An enthusiastic, eccentric, fast-talking traveling treasure merchant in his forties with a lively, booming baritone and gleeful curiosity.",
            "Enceladus", "enthusiastic, eccentric, lively merchant",
            ["Dabas"],
        ),
        (
            "claire", "Claire", "FEMALE", "en-US",
            "A spirited, strong-willed young martial artist woman in her early twenties with a clear, warm, determined mezzo-soprano.",
            "Callirrhoe", "spirited, warm, determined",
            ["Claire"],
        ),
        # Disc 2 - Tiberoa
        (
            "king_zior", "King Zior", "MALE", "en-GB",
            "A jovial, benevolent, stately king in his fifties with a rich, warm, booming British baritone and affectionate fatherly cadence.",
            "Orus", "jovial, stately, warm royal father",
            ["Zior", "King Zior"],
        ),
        (
            "princess_lisa", "Princess Lisa", "FEMALE", "en-GB",
            "A gentle, observant, compassionate young royal princess in her late teens with a clear, refined British soprano.",
            "Leda", "gentle, poised, compassionate princess",
            ["Lisa", "Princess Lisa"],
        ),
        (
            "princess_emille", "Princess Emille", "FEMALE", "en-GB",
            "A spirited, proud, warm-hearted royal princess in her early twenties with an expressive, cultured British mezzo-soprano.",
            "Aoede", "spirited, proud, expressive royal",
            ["Emille", "Princess Emille"],
        ),
        (
            "fester", "Fester", "MALE", "en-GB",
            "An earnest, nerdy, soft-spoken royal astronomer in his twenties with a polite, slightly bashful British tenor and scholarly enthusiasm.",
            "Iapetus", "earnest, polite, scholarly astronomer",
            ["Fester"],
        ),
        (
            "kaffi", "Kaffi", "FEMALE", "en-US",
            "A bubbly, sweet, attentive young castle maid in her late teens with a bright, cheerful soprano.",
            "Zephyr", "bubbly, sweet, cheerful",
            ["Kaffi"],
        ),
        (
            "lynn", "Lynn", "MALE", "en-US",
            "A proud, stubborn, fiercely loyal young swordsman in his twenties with an earnest, intense General American tenor.",
            "Fenrir", "proud, stubborn, intense young swordsman",
            ["Lynn"],
        ),
        (
            "kate", "Kate", "FEMALE", "en-US",
            "A gentle, steadfast, deeply devoted young townswoman in her twenties with a warm, tender mezzo-soprano.",
            "Callirrhoe", "gentle, devoted, warm, earnest",
            ["Kate"],
        ),
        (
            "gehrich", "Gehrich", "MALE", "en-US",
            "A ruthless, arrogant, battle-hardened martial arts outlaw in his forties with a harsh, growling bass-baritone.",
            "Gacrux", "ruthless, arrogant, growling outlaw",
            ["Gehrich"],
        ),
        (
            "mappi", "Mappi", "MALE", "en-US",
            "A twitchy, cackling, cowardly thief and assassin in his twenties with a nasal, high-pitched, scheming tenor.",
            "Zubenelgenubi", "twitchy, sneering, nasal, scheming",
            ["Mappi"],
        ),
        (
            "nello", "Nello", "MALE", "en-US",
            "A passionate, stubborn young desert botanist in his twenties with a bright, idealistic American tenor.",
            "Puck", "passionate, idealistic, stubborn",
            ["Nello"],
        ),
        (
            "libria", "Libria", "FEMALE", "en-GB",
            "A graceful, devoted royal palace attendant in her thirties with a composed, warm British mezzo-soprano.",
            "Vindemiatrix", "graceful, composed, warm",
            ["Libria"],
        ),
        (
            "kayla", "Kayla", "FEMALE", "en-US",
            "A lively, sharp-tongued young tavern girl in her early twenties with an energetic, friendly American mezzo-soprano.",
            "Kore", "lively, friendly, sharp-tongued",
            ["Kayla"],
        ),
        (
            "phantom_captain", "Captain (Queen Fury / Phantom Ship)", "MALE", "en-GB",
            "A weathered, booming, seasoned ship captain in his fifties with a resonant maritime British baritone, capable of both hearty command and ghostly sorrow.",
            "Charon", "weathered, booming, maritime authority",
            ["Captain", "Ghost Captain"],
        ),
        # Disc 3 - Mille Seseau & Wingly
        (
            "queen_theresa", "Queen Theresa", "FEMALE", "en-GB",
            "A serene, regal, sorrowful queen in her forties with a rich, commanding, dignified British contralto.",
            "Sulafat", "regal, serene, dignified, sorrowful",
            ["Theresa", "Queen Theresa"],
        ),
        (
            "wink", "Wink", "FEMALE", "en-US",
            "A gentle, earnest, brave young Sacred Sister in her early twenties with a soft, compassionate soprano.",
            "Leda", "gentle, earnest, compassionate",
            ["Wink", "Third Sacred Sister Wink"],
        ),
        (
            "luanna", "Luanna", "FEMALE", "en-GB",
            "A calm, mystical, blind Sacred Sister in her thirties with a warm, soothing, prophetic alto.",
            "Autonoe", "calm, soothing, mystical, prophetic",
            ["Luanna", "Second Sacred Sister Luanna"],
        ),
        (
            "setie", "Setie", "FEMALE", "en-US",
            "A dutiful, poised Sacred Sister in her twenties with a clear, steady mezzo-soprano.",
            "Callirrhoe", "dutiful, poised, steady",
            ["Setie", "Fourth Sacred Sister Setie"],
        ),
        (
            "bardel", "Younger Bardel", "MALE", "en-GB",
            "A cold, proud, traditionalist young Wingly leader in his twenties with a sharp, aristocratic British tenor-baritone.",
            "Algenib", "cold, proud, haughty Wingly",
            ["Bardel", "Younger Bardel"],
        ),
        (
            "elder_bardel", "Elder Bardel", "MALE", "en-GB",
            "A stern, pompous senior Wingly traditionalist in his forties with a resonant, disdainful aristocratic British baritone.",
            "Orus", "stern, pompous, disdainful Wingly",
            ["Elder Bardel"],
        ),
        (
            "savan", "Savan", "MALE", "en-GB",
            "An ancient, eccentric, endlessly curious Wingly researcher in his sixties with a crisp, animated, scholarly British tenor.",
            "Zubenelgenubi", "eccentric, animated, scholarly sage",
            ["Savan", "Savant"],
        ),
        (
            "puler", "Puler", "MALE", "en-US",
            "A lively, talkative fantasy city host and local guide in his thirties with a cheerful, quick-paced General American tenor.",
            "Puck", "lively, talkative, cheerful",
            ["Puler"],
        ),
        (
            "pete", "Pete", "MALE", "en-US",
            "A friendly, sturdy young townsman and local regular in his twenties with a candid, grounded General American baritone.",
            "Iapetus", "friendly, candid, grounded",
            ["Pete"],
        ),
        (
            "sanator", "Sanator", "MALE", "en-GB",
            "A dignified, formal fantasy town councilor and civic leader in his fifties with a resonant British baritone.",
            "Charon", "dignified, formal, civic authority",
            ["Sanator"],
        ),
        (
            "librarian_ute", "Librarian Ute", "FEMALE", "en-GB",
            "A knowledgeable, soft-spoken, precise Crystal Palace scholar and librarian in her thirties with a clear, articulate British mezzo-soprano.",
            "Vindemiatrix", "knowledgeable, precise, scholarly",
            ["Librarian Ute", "Ute"],
        ),
        (
            "kaiser", "Kaiser", "MALE", "en-US",
            "A proud, seasoned veteran swordsman and tournament competitor in his thirties with a firm, bold General American baritone.",
            "Fenrir", "proud, bold, veteran fighter",
            ["Kaiser"],
        ),
        (
            "isha", "Isha", "FEMALE", "en-US",
            "A young adult female voice actor performing a brave, earnest little Seles village sister with a bright, delicate, tearful youthful soprano.",
            "Zephyr", "brave, earnest, tearful young sister",
            ["Isha"],
        ),
        (
            "lowe", "Lowe", "MALE", "en-US",
            "A young adult voice actor performing a scared, energetic little Seles village brother with a bright, sincere youthful American voice.",
            "Puck", "scared, energetic, sincere young brother",
            ["Lowe"],
        ),
        (
            "lulu", "Lulu", "FEMALE", "en-US",
            "A young adult female voice actor performing a sweet, bright, affectionate young girl with a cheerful soprano.",
            "Zephyr", "sweet, bright, affectionate youth",
            ["Lulu", "Lil"],
        ),
        (
            "knight_harris", "Resident Knight Harris", "MALE", "en-GB",
            "A loyal, sturdy Basil knight stationed on frontier duty in his thirties with a warm, upright British-inflected baritone.",
            "Orus", "loyal, upright, steady knight",
            ["Resident Knight Harris", "Harris"],
        ),
        (
            "father_faza", "Father Faza", "MALE", "en-GB",
            "A gentle, solemn village father and clergyman in his fifties with a warm, comforting British baritone.",
            "Charon", "gentle, solemn, comforting",
            ["Father Faza", "Faza"],
        ),
        (
            "teo", "Teo", "MALE", "en-US",
            "A young adult voice actor performing an energetic, curious Furni town boy with a bright, spirited American voice.",
            "Puck", "energetic, curious, spirited youth",
            ["Teo"],
        ),
        (
            "caron", "Caron", "FEMALE", "en-GB",
            "A poised, compassionate Wingly woman in her thirties with a clear, serene British mezzo-soprano.",
            "Leda", "poised, serene, compassionate",
            ["Caron"],
        ),
        (
            "midwife_gilda", "Midwife Gilda", "FEMALE", "en-US",
            "A brisk, warm-hearted, experienced village midwife in her fifties with a sturdy, reassuring American alto.",
            "Sulafat", "brisk, warm, reassuring",
            ["Midwife Gilda", "Gilda"],
        ),
        (
            "ghost_nanny", "Ghost Nanny", "FEMALE", "en-GB",
            "A wistful, gentle, haunting spectral caretaker woman in her forties with a soft, echoing British alto.",
            "Autonoe", "wistful, haunting, gentle ghost",
            ["Ghost Nanny"],
        ),
        (
            "bishop_dille", "Bishop Dille", "MALE", "en-GB",
            "A solemn, stately elderly bishop in his sixties with a deep, ceremonial British baritone.",
            "Charon", "solemn, ceremonial, stately",
            ["Bishop Dille", "Dille"],
        ),
        (
            "indora", "Indora", "MALE", "en-US",
            "A mighty, ancient Giganto chieftain with a deep, rumbling, proud bass voice.",
            "Charon", "mighty, proud, deep ancient giant",
            ["Indora"],
        ),
        (
            "ginger", "Ginger", "FEMALE", "en-US",
            "A cheerful, spirited young townswoman in her twenties with a bright, friendly American soprano.",
            "Callirrhoe", "cheerful, spirited, friendly",
            ["Ginger"],
        ),
        (
            "miata", "Miata", "FEMALE", "en-US",
            "A gentle, earnest young woman in her twenties with a soft, warm General American soprano.",
            "Leda", "gentle, warm, earnest",
            ["Miata"],
        ),
        (
            "buckle", "Buckle", "MALE", "en-US",
            "A gruff, tough-talking mercenary and town brawler in his thirties with a rough American baritone.",
            "Gacrux", "gruff, tough, rough-edged",
            ["Buckle"],
        ),
        (
            "ruff", "Ruff", "MALE", "en-US",
            "A brash, cocky street tough and ruffian in his twenties with a raspy, swaggering American tenor-baritone.",
            "Fenrir", "brash, cocky, raspy",
            ["Ruff"],
        ),
        (
            "spino", "Spino", "MALE", "en-US",
            "A quirky, excitable local character in his thirties with a lively, animated American tenor.",
            "Puck", "quirky, excitable, animated",
            ["Spino"],
        ),
        (
            "bulgus", "Bulgus", "MALE", "en-US",
            "A loud, hefty, blustering townsman in his forties with a booming, gruff bass-baritone.",
            "Gacrux", "loud, blustering, booming",
            ["Bulgus"],
        ),
        (
            "drippy", "Drippy", "MALE", "en-US",
            "A nervous, timid, whiny townsman in his twenties with a reedy, hesitant tenor.",
            "Zubenelgenubi", "nervous, timid, hesitant",
            ["Drippy"],
        ),
        (
            "dran", "Dran", "MALE", "en-US",
            "A sturdy, reliable townsman in his thirties with a clear, steady General American baritone.",
            "Umbriel", "sturdy, steady, straightforward",
            ["Dran"],
        ),
        (
            "magi_researcher", "Magi the Magic Researcher", "MALE", "en-GB",
            "An enthusiastic, slightly eccentric royal magic researcher in his forties with a crisp, articulate British tenor.",
            "Algenib", "enthusiastic, eccentric scholar",
            ["Magi the Magic Researcher", "Magi"],
        ),
        (
            "guaraha", "Guaraha", "MALE", "en-US",
            "A quiet, earnest, conflicted young Wingly in his twenties with a gentle, melodic tenor.",
            "Iapetus", "quiet, earnest, gentle, conflicted",
            ["Guaraha"],
        ),
        (
            "blano", "Ancestor Blano", "MALE", "en-GB",
            "An ancient, solemn Wingly elder in his seventies with a deep, resonant, echoing aristocratic baritone.",
            "Charon", "ancient, solemn, resonant elder",
            ["Blano", "Ancestor Blano"],
        ),
        (
            "charle_frahma", "Charle Frahma", "FEMALE", "en-GB",
            "An ageless, brilliant, tragic Wingly matriarch and sister of Melbu Frahma with a clear, crystalline, deeply composed British contralto.",
            "Erinome", "ageless, crystalline, wise, tragic authority",
            ["Charle", "Charle Frahma"],
        ),
        (
            "faust", "Magician Faust", "MALE", "en-GB",
            "An ancient, terrifyingly powerful Wingly archmage with a cold, booming, theatrical British bass-baritone dripping with arcane malice.",
            "Orus", "ancient, booming, cold arcane menace",
            ["Faust", "Magician Faust"],
        ),
        (
            "utep", "Utep", "MALE", "en-US",
            "A jovial, eccentric elderly mountain hermit and caretaker in his sixties with a warm, slightly raspy baritone.",
            "Gacrux", "jovial, warm, eccentric elder",
            ["Utep"],
        ),
        (
            "popo", "Popo", "MALE", "en-US",
            "A young adult voice actor performing a brave, lively young village boy with a bright, eager American voice.",
            "Puck", "brave, lively, eager youth",
            ["Popo"],
        ),
        # Disc 4 - Ancient Dragoons & Endgame
        (
            "belzac", "Belzac", "MALE", "en-US",
            "A towering, heroic ancient Golden Dragoon giant with a deep, booming, noble bass voice full of fierce protective warmth.",
            "Charon", "booming, noble, fierce protective giant",
            ["Belzac"],
        ),
        (
            "kanzas", "Kanzas", "MALE", "en-US",
            "A fierce, battle-hungry ancient Violet Dragoon warrior with an intense, gravelly, thunderous baritone.",
            "Fenrir", "fierce, intense, gravelly warrior",
            ["Kanzas"],
        ),
        (
            "damia", "Damia", "FEMALE", "en-US",
            "A youthful, gentle, shy ancient Blue Sea Dragoon half-mermaid with a soft, crystalline, melancholic soprano.",
            "Autonoe", "youthful, crystalline, gentle, wistful",
            ["Damia"],
        ),
        (
            "syuveil", "Syuveil", "MALE", "en-GB",
            "A cool, philosophical, dignified ancient Jade Dragoon warrior with a smooth, scholarly British baritone.",
            "Algenib", "cool, philosophical, dignified",
            ["Syuveil"],
        ),
        (
            "coolon", "Coolon", "MALE", "en-GB",
            "A majestic, ancient winged guardian creature with a deep, serene, resonant baritone.",
            "Enceladus", "majestic, ancient, serene, resonant",
            ["Coolon"],
        ),
        (
            "narrator", "Narrator", "MALE", "en-GB",
            "A classic epic fantasy JRPG narrator in his forties with a warm, resonant, literary Mid-Atlantic baritone and understated gravitas.",
            "Iapetus", "epic fantasy narration, warm, measured",
            ["Narrator", "Voice", "System"],
        ),
    ]

    for cid, dname, gender, lang, prompt, prebuilt, style, aliases in named_specs:
        cast[cid] = _entry(dname, "named_npc", gender, lang, prompt, prebuilt, style, aliases)

    # ---- Gendered NPC Archetype Pools (12 Male + 10 Female distinct voices) ----
    # Every unnamed or generic NPC is cast strictly by gender + age + role.
    npc_specs = [
        # Male NPC pool (12 distinct voices)
        (
            "npc_m_villager_1", "Townsman (Warm)", "MALE", "en-US",
            "A friendly, down-to-earth fantasy village man in his thirties with a warm, grounded General American baritone.",
            "Iapetus", "friendly, grounded, conversational",
            ["Townsman", "Man", "Farmer", "Husband", "Father"],
        ),
        (
            "npc_m_villager_2", "Young Townsman (Lively)", "MALE", "en-US",
            "An energetic, curious young fantasy townsman in his early twenties with a bright, clear General American tenor.",
            "Puck", "energetic, curious, lively",
            ["Young Man", "Youth", "Son"],
        ),
        (
            "npc_m_villager_3", "Working Man (Gruff)", "MALE", "en-US",
            "A weathered, blunt fantasy blacksmith or laborer in his forties with a rough, gravelly American baritone.",
            "Gacrux", "gruff, blunt, weathered",
            ["Blacksmith", "Miner", "Worker", "Laborer", "Bartender"],
        ),
        (
            "npc_m_boy", "Village Boy", "MALE", "en-US",
            "A young adult voice actor performing an enthusiastic, bright-eyed fantasy village boy with a lively, youthful cadence.",
            "Puck", "eager, youthful, bright-eyed",
            ["Boy", "Little Boy", "Kid"],
        ),
        (
            "npc_m_elder_1", "Village Elder (Wise)", "MALE", "en-GB",
            "A gentle, weathered elderly fantasy storyteller in his seventies with a warm, raspy British-inflected baritone.",
            "Charon", "wise, weathered, storytelling",
            ["Old Man", "Elder", "Grandpa", "Grandfather", "Chief", "Mayor"],
        ),
        (
            "npc_m_elder_2", "Old Man (Cantankerous)", "MALE", "en-US",
            "A cranky, colorful elderly fantasy townsman in his late sixties with a dry, gravelly, outspoken American tenor-baritone.",
            "Zubenelgenubi", "cranky, gravelly, outspoken elder",
            ["Grumpy Old Man", "Hermit"],
        ),
        (
            "npc_m_knight_1", "Basil Knight / Guard", "MALE", "en-GB",
            "A disciplined, honorable royal knight in his thirties with a firm, upright British-inflected baritone.",
            "Orus", "honorable, firm, disciplined knight",
            ["Knight", "Basil Knight", "Royal Guard", "Gatekeeper"],
        ),
        (
            "npc_m_soldier_2", "Imperial Soldier / Warden", "MALE", "en-US",
            "A stern, gruff fantasy foot soldier and prison guard in his thirties with a clipped, barking American baritone.",
            "Fenrir", "stern, clipped, military guard",
            ["Soldier", "Guard", "Sandora Soldier", "Warden", "Sentry", "Prisoner"],
        ),
        (
            "npc_m_merchant", "Merchant / Innkeeper (Male)", "MALE", "en-US",
            "A hearty, welcoming fantasy shopkeeper and innkeeper in his forties with a jovial, persuasive American baritone.",
            "Enceladus", "hearty, welcoming, jovial merchant",
            ["Merchant", "Shopkeeper", "Innkeeper", "Weapon Shop", "Item Shop", "Peddler", "Master"],
        ),
        (
            "npc_m_noble", "Nobleman / Scholar", "MALE", "en-GB",
            "A cultured, articulate fantasy nobleman and court official in his forties with a crisp Received Pronunciation tenor-baritone.",
            "Algenib", "cultured, formal, articulate noble",
            ["Noble", "Nobleman", "Scholar", "Minister", "Doctor", "Priest", "Monk", "Official"],
        ),
        (
            "npc_m_sailor", "Sailor / Bandit", "MALE", "en-US",
            "A rugged, boisterous fantasy sailor and adventurer in his thirties with a rough, hearty, weathered baritone.",
            "Umbriel", "rugged, hearty, rough-edged",
            ["Sailor", "Crew", "Crewman", "Pirate", "Bandit", "Thief", "Hunter"],
        ),
        (
            "npc_m_wingly", "Wingly Man", "MALE", "en-GB",
            "A poised, aloof, ethereal male Wingly in his late twenties with a smooth, crisp, refined British tenor.",
            "Rasalgethi", "poised, aloof, ethereal Wingly",
            ["Wingly", "Wingly Man", "Male Wingly"],
        ),

        # Female NPC pool (10 distinct voices)
        (
            "npc_f_villager_1", "Townswoman (Warm)", "FEMALE", "en-US",
            "A kind, grounded fantasy village woman in her thirties with a warm, clear General American mezzo-soprano.",
            "Vindemiatrix", "kind, warm, conversational",
            ["Woman", "Townswoman", "Wife", "Mother", "Housewife"],
        ),
        (
            "npc_f_villager_2", "Young Woman (Spirited)", "FEMALE", "en-US",
            "A bright, expressive young fantasy townswoman in her early twenties with a lively, friendly General American soprano.",
            "Callirrhoe", "bright, lively, expressive",
            ["Young Woman", "Maiden", "Daughter", "Sister"],
        ),
        (
            "npc_f_villager_3", "Working Woman (Earthy)", "FEMALE", "en-US",
            "A candid, sturdy fantasy tavern keeper or village worker in her forties with a warm, earthy American alto.",
            "Kore", "candid, sturdy, earthy",
            ["Waitress", "Barmaid", "Cook"],
        ),
        (
            "npc_f_girl", "Village Girl", "FEMALE", "en-US",
            "A young adult female voice actor performing a cheerful, curious fantasy village girl with a bright, sweet soprano.",
            "Zephyr", "cheerful, curious, bright youth",
            ["Girl", "Little Girl"],
        ),
        (
            "npc_f_elder_1", "Elder Woman (Kind)", "FEMALE", "en-GB",
            "A warm, gentle elderly fantasy grandmother in her seventies with a soft, weathered British alto and comforting cadence.",
            "Sulafat", "warm, gentle, comforting elder",
            ["Old Woman", "Grandma", "Grandmother", "Elder Woman"],
        ),
        (
            "npc_f_elder_2", "Elder Woman (Sharp)", "FEMALE", "en-GB",
            "A stern, sharp-tongued elderly fantasy matriarch in her sixties with a dry, crisp British contralto.",
            "Erinome", "stern, sharp, no-nonsense elder",
            ["Strict Woman", "Matron"],
        ),
        (
            "npc_f_merchant", "Shopkeeper / Innkeeper (Female)", "FEMALE", "en-US",
            "A cheerful, welcoming fantasy female shopkeeper, clinic nurse, or innkeeper in her thirties with a pleasant, lively mezzo-soprano.",
            "Aoede", "cheerful, welcoming, polite",
            ["Clerk", "Nurse", "Clinic", "Innkeeper Woman", "Maid", "Attendant"],
        ),
        (
            "npc_f_noble", "Noblewoman / Sacred Sister", "FEMALE", "en-GB",
            "A graceful, dignified fantasy court lady and Sacred Sister in her twenties with a poised Received Pronunciation soprano.",
            "Leda", "graceful, poised, dignified",
            ["Lady", "Noblewoman", "Sacred Sister", "Princess", "Queen", "Nun"],
        ),
        (
            "npc_f_soldier", "Female Guard / Warrior", "FEMALE", "en-US",
            "A confident, disciplined fantasy female guard or warrior in her twenties with a crisp, assertive mezzo-soprano.",
            "Despina", "confident, crisp, assertive",
            ["Female Guard", "Female Knight", "Amazon"],
        ),
        (
            "npc_f_wingly", "Wingly Woman", "FEMALE", "en-GB",
            "An ethereal, serene, crystalline female Wingly in her twenties with a delicate, poised British soprano.",
            "Autonoe", "ethereal, serene, poised Wingly",
            ["Wingly Woman", "Female Wingly"],
        ),
    ]

    for cid, dname, gender, lang, prompt, prebuilt, style, aliases in npc_specs:
        cast[cid] = _entry(dname, "npc", gender, lang, prompt, prebuilt, style, aliases)

    return cast


if __name__ == "__main__":
    cast = build_cast()
    out = ROOT / "config" / "cast.json"
    out.write_text(json.dumps(cast, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    males = sum(1 for v in cast.values() if v["gender"] == "MALE")
    females = sum(1 for v in cast.values() if v["gender"] == "FEMALE")
    print(f"Wrote {len(cast)} voices to {out} ({males} male, {females} female)")
