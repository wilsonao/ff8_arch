"""Item definitions for the Final Fantasy VIII apworld."""

from dataclasses import dataclass

from BaseClasses import Item, ItemClassification

from .abilities import (COMMAND_ABILITY_IDS, GF_ABILITY_NAMES,
                        JUNCTION_LOCK_GROUPS, SIGNATURE_ORDER)
from .regions import STORY_KEY_AREAS, story_key_name
from .warp import WARP_DESTINATIONS, warp_item_name

BASE_ID = 8_800_000

GAME_NAME = "Final Fantasy VIII"


class FF8Item(Item):
    game = GAME_NAME


# Junctionable GFs, in savemap record order (Quezacotl record at FF8_EN.exe+0x18FDCB9, stride 0x44).
# The list order doubles as the client's GF index.
GF_ORDER = [
    "Quezacotl", "Shiva", "Ifrit", "Siren",
    "Brothers", "Diablos", "Carbuncle", "Leviathan",
    "Pandemona", "Cerberus", "Alexander", "Doomtrain",
    "Bahamut", "Cactuar", "Tonberry", "Eden",
]


@dataclass(frozen=True)
class ItemData:
    name: str
    id_offset: int
    classification: ItemClassification
    # Client-side grant payload: ("gf", gf_index) | ("item", game_item_id, qty)
    #                          | ("gil", amount) | ("magic", spell_id, qty)
    #                          | ("bit", module_offset, mask)  [savemap flag]
    #                          | ("char", char_index)  [junction-lock lift]
    #                          | ("ability", gf_index, ability_id)  [F1 lock lift]
    #                          | ("junction", primary_ability_id)  [stat-J lock lift]
    #                          | ("command", ability_id)  [command lock lift]
    #                          | ("prog_magic", family_name)  [progressive stage]
    #                          | ("stock", spell_id, base_qty)  [rolled amount]
    #                          | ("vehicle", "ragnarok")        [world-map travel]
    #                          | ("warp", dest_key)  [fast-travel unlock]
    #                          | ("key", area)  [story key: door + warp]
    #                          | ("trap_gil", amount) | ("trap_hp", hp_left)
    #                          | ("trap_magic", qty) | ("trap_music",)  [traps, one-shot]
    grant: tuple


ITEM_TABLE: list[ItemData] = []

# --- GFs: offsets 0..15 ---
for _i, _gf in enumerate(GF_ORDER):
    ITEM_TABLE.append(ItemData(f"GF {_gf}", _i, ItemClassification.progression, ("gf", _i)))

# --- Key items: offsets 100+ ---
# In-game item IDs confirmed from ff8-speedruns/ff8-memory reference/itemId.md.
MAGICAL_LAMP_GAME_ID = 168
SOLOMON_RING_GAME_ID = 167

ITEM_TABLE += [
    ItemData("Magical Lamp", 100, ItemClassification.progression, ("item", MAGICAL_LAMP_GAME_ID, 1)),
    ItemData("Solomon Ring", 101, ItemClassification.progression, ("item", SOLOMON_RING_GAME_ID, 1)),
]

# --- Filler: offsets 200+ ---
# Game item IDs from reference/itemId.md, spell IDs from reference/magicId.md.
# "magic" grants write straight into Squall's 32 magic slots (savemap char record 0)
# — junction fuel without the draw grind. Weights are relative pull odds.
_F, _U = ItemClassification.filler, ItemClassification.useful
_FILLER_SPECS: list[tuple[str, int, ItemClassification, tuple, int]] = [
    ("500 Gil",           200, _F, ("gil", 500), 6),
    ("2000 Gil",          201, _F, ("gil", 2000), 4),
    ("10000 Gil",         202, _U, ("gil", 10000), 2),
    ("Potion Pack",       203, _F, ("item", 1, 8), 4),
    ("Phoenix Down Pack", 204, _F, ("item", 7, 3), 4),
    ("Remedy Pack",       205, _F, ("item", 16, 3), 3),
    ("Elixir",            206, _U, ("item", 9, 1), 2),
    ("Hi-Potion Pack",    207, _F, ("item", 3, 6), 4),
    ("Mega-Potion Pack",  208, _U, ("item", 6, 4), 2),
    ("Mega Phoenix",      209, _U, ("item", 8, 1), 2),
    ("X-Potion Pack",     210, _F, ("item", 5, 2), 3),
    ("Tent Pack",         211, _F, ("item", 33, 3), 3),
    ("Cottage",           212, _F, ("item", 35, 1), 2),
    # Weapon-remodel parts in useful amounts (Lion Heart takes 4 Dragon Fangs
    # and 12 Pulse Ammo = 2 Energy Crystals); single copies were not worth a
    # check (Discord 2026-11).
    ("Energy Crystal Pack", 213, _U, ("item", 68, 2), 1),
    ("Dragon Fang Pack",  214, _F, ("item", 126, 4), 2),
    # Doomtrain's summoning needs 6 each of these three next to the Solomon
    # Ring; two packs of a kind cover it.
    ("Remedy+ Pack",      215, _F, ("item", 17, 3), 1),
    ("Steel Pipe Pack",   216, _F, ("item", 66, 3), 1),
    ("Malboro Tentacle Pack", 217, _F, ("item", 136, 3), 1),
    # Magic stocks (spell id, count)
    ("Cura x10",          220, _F, ("magic", 22, 10), 4),
    ("Curaga x10",        221, _U, ("magic", 23, 10), 2),
    ("Protect x10",       222, _F, ("magic", 29, 10), 3),
    ("Shell x10",         223, _F, ("magic", 30, 10), 3),
    ("Haste x10",         224, _U, ("magic", 35, 10), 2),
    ("Regen x10",         225, _F, ("magic", 26, 10), 3),
    ("Full-life x5",      226, _U, ("magic", 25, 5), 2),
    ("Aura x5",           227, _U, ("magic", 32, 5), 2),
    ("Meltdown x5",       228, _U, ("magic", 49, 5), 2),
    ("Triple x5",         229, _U, ("magic", 34, 5), 2),
    ("Ultima x3",         230, _U, ("magic", 19, 3), 1),
]

# --- Checks-only magic roster: offsets 231+ ---
# Pulled as filler only when magic_mode is checks_only (vanilla-mode weight 0
# keeps the vanilla distribution unchanged), where granted caps are the whole
# junction economy and need elemental/status coverage. Spell ids follow the
# kernel magic order; every segment is pinned by ids already in use above:
# the 1-9 elemental trios lead into Water 10 / Bio 12 before the confirmed
# Holy 14..Ultima 19 run (locations.py marquee draws); Cure 21 precedes
# confirmed Cura 22; Life 24 sits between Curaga 23 and Full-life 25; Esuna
# 27 between Regen 26 and Protect 29; the status block runs Slow 36 ..
# Death 43, Drain 44, Pain 45, Berserk 46, Float 47, Zombie 48 up to
# Meltdown 49. Every id here is checked against the vanilla kernel magic
# names (text.MAGIC_NAMES) by test_items_match_kernel_names: "Death x5"
# once granted 45 (Pain) and "Pain x5" 47 (Float), reported 2026-09-29.
_CHECKS_ONLY_MAGIC_SPECS: list[tuple[str, int, ItemClassification, tuple, int]] = [
    ("Cure x20",      231, _F, ("magic", 21, 20), 3),
    ("Fira x15",      232, _F, ("magic", 2, 15), 3),
    ("Blizzara x15",  233, _F, ("magic", 5, 15), 3),
    ("Thundara x15",  234, _F, ("magic", 8, 15), 3),
    ("Water x15",     235, _F, ("magic", 10, 15), 3),
    ("Bio x10",       236, _F, ("magic", 12, 10), 2),
    ("Life x10",      237, _F, ("magic", 24, 10), 3),
    ("Esuna x10",     238, _F, ("magic", 27, 10), 2),
    ("Slow x10",      239, _F, ("magic", 36, 10), 2),
    ("Blind x10",     240, _F, ("magic", 38, 10), 2),
    ("Sleep x10",     241, _F, ("magic", 40, 10), 2),
    ("Firaga x10",    242, _U, ("magic", 3, 10), 2),
    ("Blizzaga x10",  243, _U, ("magic", 6, 10), 2),
    ("Thundaga x10",  244, _U, ("magic", 9, 10), 2),
    ("Stop x10",      245, _U, ("magic", 37, 10), 2),
    ("Holy x5",       246, _U, ("magic", 14, 5), 2),
    ("Flare x5",      247, _U, ("magic", 15, 5), 2),
    ("Quake x5",      248, _U, ("magic", 17, 5), 2),
    ("Tornado x5",    249, _U, ("magic", 18, 5), 2),
    ("Meteor x3",     250, _U, ("magic", 16, 3), 1),
    ("Death x5",      251, _U, ("magic", 43, 5), 1),
    ("Pain x5",       252, _U, ("magic", 45, 5), 1),
]

# --- Spell stocks: offsets 900 + spell id (magic economy, 2026-10-23) ---
# Checks-only magic arrived far too slowly with x5-x20 items (Discord,
# 2026-10-16, and the maintainer's own run). Each "<Spell> Stock" carries an
# amount the generator rolls per copy (fill_slot_data "magic_quantities",
# keyed by where the copy sits) so the seed's magic adds up to the
# magic_abundance share of what the whole party can hold; a copy with no
# roll (start inventory, !getitem) gives STOCK_BASE_QTY. Every spell but
# Apocalypse, so ST-Def/Elem junctions and Scan finally have a source.
# Tier = when tiered_magic places it (0 early, 1 mid, 2 late).
STOCK_SPELLS: dict[str, tuple[int, int]] = {
    "Fire": (1, 0), "Fira": (2, 0), "Firaga": (3, 1),
    "Blizzard": (4, 0), "Blizzara": (5, 0), "Blizzaga": (6, 1),
    "Thunder": (7, 0), "Thundara": (8, 0), "Thundaga": (9, 1),
    "Water": (10, 0), "Aero": (11, 0), "Bio": (12, 0), "Demi": (13, 0),
    "Holy": (14, 2), "Flare": (15, 2), "Meteor": (16, 2), "Quake": (17, 2),
    "Tornado": (18, 2), "Ultima": (19, 2),
    "Cure": (21, 0), "Cura": (22, 0), "Curaga": (23, 1),
    "Life": (24, 0), "Full-life": (25, 2),
    "Regen": (26, 0), "Esuna": (27, 0), "Dispel": (28, 0), "Protect": (29, 0),
    "Shell": (30, 0), "Reflect": (31, 1), "Aura": (32, 2), "Double": (33, 1),
    "Triple": (34, 2), "Haste": (35, 1), "Slow": (36, 0), "Stop": (37, 1),
    "Blind": (38, 0), "Confuse": (39, 0), "Sleep": (40, 0), "Silence": (41, 0),
    "Break": (42, 1), "Death": (43, 1), "Drain": (44, 0), "Pain": (45, 1),
    "Berserk": (46, 0), "Float": (47, 0), "Zombie": (48, 0), "Meltdown": (49, 2),
    "Scan": (50, 0), "Full-cure": (51, 2), "Wall": (52, 2), "Rapture": (53, 2),
    "Percent": (54, 2), "Catastrophe": (55, 2), "The End": (56, 2),
}
STOCK_BASE_QTY = 30
# What the whole party can hold: six permanent characters x 32 magic slots x
# 100. magic_abundance is a percentage of this, spread over a full game.
MAGIC_PARTY_CAPACITY = 6 * 32 * 100
# One rolled copy, after jitter. The top is one full stack: at 255 a single
# check filled a spell for two and a half characters, and whole parties were
# maxed by mid-game (Discord 2026-11).
MAGIC_QTY_MIN, MAGIC_QTY_MAX = 5, 100
# Only the endgame tier is useful: the short edea world's one-window (filler
# only) locations ran out of filler with tier 1 useful too.
STOCK_TABLE = [
    ItemData(f"{spell} Stock", 900 + sid, _U if tier == 2 else _F,
             ("stock", sid, STOCK_BASE_QTY))
    for spell, (sid, tier) in STOCK_SPELLS.items()
]
# checks_only pull odds per tier, split evenly over the tier's spells: magic
# is ~70% of filler pulls (early spells most often, endgame least) and gil
# and consumables keep the rest.
STOCK_TIER_WEIGHT = {0: 46.0, 1: 31.0, 2: 26.0}


def _stock_weights(names: dict[str, tuple[int, int]]) -> dict[str, float]:
    per_tier = {t: sum(1 for _s, tt in names.values() if tt == t) for t in STOCK_TIER_WEIGHT}
    return {f"{spell} Stock": STOCK_TIER_WEIGHT[tier] / per_tier[tier]
            for spell, (_sid, tier) in names.items()}


FILLER_TABLE = ([ItemData(n, o, c, g) for n, o, c, g, _w in _FILLER_SPECS]
                + [ItemData(n, o, c, g) for n, o, c, g, _w in _CHECKS_ONLY_MAGIC_SPECS]
                + STOCK_TABLE)
FILLER_WEIGHTS: dict[str, float] = (
    {n: w for n, _o, _c, _g, w in _FILLER_SPECS}
    | {n: 0 for n, _o, _c, _g, _w in _CHECKS_ONLY_MAGIC_SPECS}
    | {d.name: 0 for d in STOCK_TABLE})
# checks_only pull odds: gil and consumables at spec weight, the fixed-size
# magic items (x5-x20, kept for seeds generated before the stocks) out, and
# the stocks at STOCK_TIER_WEIGHT.
FILLER_WEIGHTS_CHECKS_ONLY: dict[str, float] = (
    {n: (0 if g[0] == "magic" else w) for n, _o, _c, g, w in _FILLER_SPECS}
    | {n: 0 for n, _o, _c, _g, _w in _CHECKS_ONLY_MAGIC_SPECS}
    | _stock_weights(STOCK_SPELLS))
ITEM_TABLE += FILLER_TABLE

# --- Magic pacing tiers (tiered_magic option) ---
# 0 = early junction fuel, 1 = mid-game, 2 = endgame junction power. After
# fill, post_fill re-sorts this world's magic among the multiworld locations
# it landed on so lower tiers sit in earlier spheres — wherever in the
# multiworld those are. Ranked by junction value and what the spell enables
# (Aura/Triple/Meltdown are tier 2 for what they unlock, not their J-stats).
# Must cover every "magic" grant.
MAGIC_TIERS: dict[str, int] = {
    "Cure x20": 0, "Fira x15": 0, "Blizzara x15": 0, "Thundara x15": 0,
    "Water x15": 0, "Bio x10": 0, "Life x10": 0, "Esuna x10": 0,
    "Slow x10": 0, "Blind x10": 0, "Sleep x10": 0,
    "Cura x10": 0, "Protect x10": 0, "Shell x10": 0, "Regen x10": 0,

    "Firaga x10": 1, "Blizzaga x10": 1, "Thundaga x10": 1, "Stop x10": 1,
    "Curaga x10": 1, "Haste x10": 1, "Death x5": 1, "Pain x5": 1,

    "Holy x5": 2, "Flare x5": 2, "Quake x5": 2, "Tornado x5": 2,
    "Meteor x3": 2, "Ultima x3": 2, "Full-life x5": 2, "Aura x5": 2,
    "Meltdown x5": 2, "Triple x5": 2,
} | {d.name: STOCK_SPELLS[d.name.removesuffix(" Stock")][1] for d in STOCK_TABLE}

# Precollected under checks_only so junctioning isn't starved before the
# first magic checks arrive (early enemy/point draws all yield nothing).
# The starter_magic option scales it: none = nothing precollected, basic =
# this kit, generous = this kit + the healing/defensive staples below.
STARTER_MAGIC = ["Cure x20", "Fira x15", "Blizzara x15", "Thundara x15",
                 "Sleep x10"]
STARTER_MAGIC_GENEROUS_EXTRA = ["Cura x10", "Life x10", "Protect x10",
                                "Shell x10"]

# --- Progressive magic (progressive_magic option, checks_only only): 260+ ---
# Five spell families become count-based progressive items: the Nth copy
# received unlocks the Nth stage (raising that stage spell's cap exactly like
# a flat magic item). The base tiers (Fire/Blizzard/Thunder, kernel ids 1/4/7)
# only exist through these chains — the flat roster starts at the -ra tier.
# Copies are seeded into the pool at fixed counts (not filler weights), and
# the subsumed flat items drop out of the filler roster so magic density is
# preserved. Excluded from the tiered_magic post_fill re-sort by construction:
# identical names self-pace (the 3rd Fire can't precede the first two) and
# they never appear in MAGIC_TIERS.
PROGRESSIVE_MAGIC_STAGES: dict[str, tuple[tuple[int, int], ...]] = {
    "Progressive Fire": ((1, 20), (2, 15), (3, 10)),
    "Progressive Blizzard": ((4, 20), (5, 15), (6, 10)),
    "Progressive Thunder": ((7, 20), (8, 15), (9, 10)),
    "Progressive Cure": ((21, 20), (22, 10), (23, 10)),
    "Progressive Life": ((24, 10), (25, 5)),
}
PROGRESSIVE_MAGIC_COUNTS: dict[str, int] = {
    name: len(stages) for name, stages in PROGRESSIVE_MAGIC_STAGES.items()
}
# Fixed-size flat items the progressive chains replace (never pulled as
# filler while the option is on). The families' rolled "<Spell> Stock" items
# are NOT subsumed since 2026-12: see FILLER_WEIGHTS_PROGRESSIVE.
PROGRESSIVE_SPELL_IDS = {sid for stages in PROGRESSIVE_MAGIC_STAGES.values()
                         for sid, _qty in stages}
PROGRESSIVE_SUBSUMED = {
    "Cure x20", "Fira x15", "Blizzara x15", "Thundara x15",
    "Cura x10", "Curaga x10", "Firaga x10", "Blizzaga x10", "Thundaga x10",
    "Life x10", "Full-life x5",
}
PROGRESSIVE_TABLE = [
    ItemData(name, 260 + i, ItemClassification.useful, ("prog_magic", name))
    for i, name in enumerate(PROGRESSIVE_MAGIC_STAGES)
]
ITEM_TABLE += PROGRESSIVE_TABLE
# Under progressive magic the family spells' own stocks stay in the filler
# roster (until 2026-12 they dropped out, and a family's whole supply was its
# three chain copies: far too little Fire/Cure to junction, Discord 2026-11).
# A family stock never jumps the chain: the client gives the highest stage
# unlocked when it arrives (client.magic_grants). The fixed-size flat items in
# PROGRESSIVE_SUBSUMED carry no checks_only weight to begin with.
FILLER_WEIGHTS_PROGRESSIVE: dict[str, float] = dict(FILLER_WEIGHTS_CHECKS_ONLY)
STARTER_MAGIC_PROGRESSIVE = ["Progressive Fire", "Progressive Blizzard",
                             "Progressive Thunder", "Progressive Cure",
                             "Sleep x10"]
STARTER_MAGIC_PROGRESSIVE_GENEROUS_EXTRA = ["Progressive Cure",
                                            "Progressive Life",
                                            "Protect x10", "Shell x10"]


def starter_magic_kit(tier: int, progressive: bool) -> list[str]:
    """Item names precollected under checks_only magic. tier: 0 none / 1 basic
    / 2 generous (options.StarterMagic values)."""
    if tier == 0:
        return []
    if progressive:
        kit = list(STARTER_MAGIC_PROGRESSIVE)
        extra = STARTER_MAGIC_PROGRESSIVE_GENEROUS_EXTRA
    else:
        kit = list(STARTER_MAGIC)
        extra = STARTER_MAGIC_GENEROUS_EXTRA
    return kit + extra if tier >= 2 else kit

# --- Cameo GFs: offsets 300+ ---
# Non-junctionable summons stored as bits of the MISC2 dream byte (+0x18FE97A,
# Hyne-derived, VERIFY): bit1 Odin, bit2 Phoenix, bit3 Gilgamesh. Granting is
# additive — vanilla acquisition is not intercepted, its check is battle/edge
# based instead. Useful class: they are damage cameos, not junction power.
DREAM_FLAGS_OFFSET = 0x18FE97A
ITEM_TABLE += [
    ItemData("GF Odin", 300, ItemClassification.useful, ("bit", DREAM_FLAGS_OFFSET, 0x02)),
    ItemData("GF Phoenix", 301, ItemClassification.useful, ("bit", DREAM_FLAGS_OFFSET, 0x04)),
    ItemData("GF Gilgamesh", 302, ItemClassification.useful, ("bit", DREAM_FLAGS_OFFSET, 0x08)),
]

# --- Vehicles: offsets 310+ (vehicle_unlocks option, EXPERIMENTAL) ---
# Early world-map travel, the classic AP openness lever. On receipt the client
# runs a moment-window (client.update_moment_window): it fakes the story moment
# up to the vehicle's spawn threshold while on the world map and parks the
# vehicle beside the player, restoring the true moment before any save or story
# reader sees it. Boarding proven live 2026-09-08. Useful, not progression:
# logic stays on the vanilla story chain (an early vehicle never hides a check).
# Only the Ragnarok: a mobile Balamb Garden replaces the static Garden on the
# world map, which locked an early-Garden player out of their home base (live,
# 2026-09-09). Offset 310 stays reserved.
VEHICLE_TABLE = [
    ItemData("Ragnarok", 311, ItemClassification.useful,
             ("vehicle", "ragnarok")),
]
ITEM_TABLE += VEHICLE_TABLE

# --- Fast-travel warp destinations: offsets 320+ (fast_travel option) ---
# One "Warp: <place>" item per destination. Grant is client state: receiving
# it enables the client's /ff8warp command for that place (which writes the
# destination's world coords, teleporting the player on the world map). Useful,
# not progression: logic does not yet route through warps, so an early
# destination never hides another world's progression.
WARP_TABLE = [
    ItemData(warp_item_name(_d), 320 + _i, ItemClassification.useful,
             ("warp", _d.key))
    for _i, _d in enumerate(WARP_DESTINATIONS)
]
ITEM_TABLE += WARP_TABLE

# --- Story keys: offsets 800+ (story_keys option) ---
# One "Key: <area>" per world-map entrance (regions.STORY_KEY_AREAS). Grant is
# client state: the client keeps the area's door shut in the resident
# entrance script until the key arrives, and the key doubles as the area's
# /ff8warp destination. Progression: area checks need the key in logic and,
# under story_keys: story, so do the story beats that walk through the door.
KEY_TABLE = [
    ItemData(story_key_name(_area), 800 + _i, ItemClassification.progression,
             ("key", _area))
    for _i, _area in enumerate(STORY_KEY_AREAS)
]
ITEM_TABLE += KEY_TABLE

# --- Character unlocks: offsets 500+ (character_locks option) ---
# Junction rights per character (value = savemap record index). While locked,
# the client zeroes the character's junction block every safe tick (GFs,
# junctioned magic, commands, abilities — memory.clear_char_junctions); the
# character still joins and fights, just unjunctioned. Squall (0) and the
# guest records Seifer/Edea (6-7) are never locked. Pool membership is
# conditional on the option (create_items removes these when it's off).
CHAR_UNLOCKS = [("Zell", 1), ("Irvine", 2), ("Quistis", 3),
                ("Rinoa", 4), ("Selphie", 5)]
ITEM_TABLE += [
    ItemData(f"{name}'s Junctions", 500 + i, ItemClassification.progression,
             ("char", ci))
    for i, (name, ci) in enumerate(CHAR_UNLOCKS)
]

# --- GF ability locks: offsets 600+ (ability_locks option, spec F1) ---
# One item per signature GF ability ("Quezacotl: Card Mod"). Until it arrives,
# the GF can still LEARN the ability in-game — the learn still sends its check
# — but the client revokes the learned bit within a second; once received it
# sticks, and a bit revoked earlier comes back by itself (its learn check
# proves the GF learned it). Locks, not grants: a granted bit
# would kill its own learn check and corrupt every mask-derived reading
# (design rationale in docs/feature-spec-v0.2.md §F1). Progression: the "GF
# Mastered" checks require them. Pool membership conditional on the option.
ABILITY_LOCK_TABLE = [
    ItemData(f"{GF_ORDER[_gf]}: {GF_ABILITY_NAMES[_aid]}", 600 + _i,
             ItemClassification.progression, ("ability", _gf, _aid))
    for _i, (_gf, _aid) in enumerate(SIGNATURE_ORDER)
]
ITEM_TABLE += ABILITY_LOCK_TABLE

# --- Junction locks: offsets 700+ (junction_locks option) ---
# One item per stat-junction ability, named exactly like the ability. While
# missing, the client clears the ability's bits (incl. the x2/x4 upgrades it
# governs) from every GF record — no GF offers the junction, so the stat can't
# be powered — and zeroes any magic still junctioned to that stat. On receipt
# the GFs' DEFAULT bits are restored (vanilla state); copies learned beyond
# default must be relearned. Progression: they gate the Mastered checks and
# are the party-power economy. One random item is precollected (create_items).
JUNCTION_LOCK_TABLE = [
    ItemData(GF_ABILITY_NAMES[_primary], 700 + _i,
             ItemClassification.progression, ("junction", _primary))
    for _i, _primary in enumerate(JUNCTION_LOCK_GROUPS)
]
ITEM_TABLE += JUNCTION_LOCK_TABLE

# --- Command locks: offsets 720+ (command_locks option) ---
# The four basic battle commands as items ("Draw Command"...). While missing,
# the client clears the command's ability bit from every GF record and empties
# equipped command slots holding it — Attack and limit breaks always remain.
COMMAND_LOCK_TABLE = [
    ItemData(f"{_name} Command", 720 + _i,
             ItemClassification.progression, ("command", _cid))
    for _i, (_name, _cid) in enumerate(COMMAND_ABILITY_IDS.items())
]
ITEM_TABLE += COMMAND_LOCK_TABLE

# --- Traps: offsets 400+ ---
# Replace a share of filler when `trap_chance` > 0. Every effect fires on a
# safe field tick and is fully recoverable: gil comes back, HP heals at any
# save point/tent, leaked magic redraws (checks-only: the cap is untouched, so
# the spell refills to it), the Jukebox tune is replaced by the game's own
# next music change. Nothing here can KO or strand.
_T = ItemClassification.trap
_TRAP_SPECS: list[tuple[str, int, tuple, int]] = [
    ("Gil Snatch",   400, ("trap_gil", 1500), 3),   # lose up to 1500 gil
    ("Ambush",       401, ("trap_hp", 1), 2),        # every party member drops to 1 HP
    ("Magic Leak",   402, ("trap_magic", 10), 2),    # lose 10 of your most-stocked spell
    ("Jukebox",      403, ("trap_music",), 2),       # a JUKEBOX_SONGS track takes over the
                                                     # music until the next scene change
]
TRAP_TABLE = [ItemData(n, o, _T, g) for n, o, g, _w in _TRAP_SPECS]
TRAP_WEIGHTS: dict[str, int] = {n: w for n, _o, _g, w in _TRAP_SPECS}
ITEM_TABLE += TRAP_TABLE

ITEM_DATA_BY_NAME: dict[str, ItemData] = {d.name: d for d in ITEM_TABLE}
item_name_to_id: dict[str, int] = {d.name: BASE_ID + d.id_offset for d in ITEM_TABLE}

item_name_groups = {
    "GFs": {f"GF {gf}" for gf in GF_ORDER},
    "Cameo GFs": {"GF Odin", "GF Phoenix", "GF Gilgamesh"},
    "Vehicles": {d.name for d in VEHICLE_TABLE},
    "Warps": {d.name for d in WARP_TABLE},
    "Story Keys": {d.name for d in KEY_TABLE},
    "Character Unlocks": {f"{name}'s Junctions" for name, _ci in CHAR_UNLOCKS},
    "Key Items": {"Magical Lamp", "Solomon Ring"},
    "Magic": {d.name for d in FILLER_TABLE if d.grant[0] in ("magic", "stock")},
    "Progressive Magic": {d.name for d in PROGRESSIVE_TABLE},
    "GF Ability Unlocks": {d.name for d in ABILITY_LOCK_TABLE},
    "Junction Unlocks": {d.name for d in JUNCTION_LOCK_TABLE},
    "Command Unlocks": {d.name for d in COMMAND_LOCK_TABLE},
    "Traps": {d.name for d in TRAP_TABLE},
}

# Lock-domain sanity: no completeAbilities bit may be governed by two lock
# options at once — a signature (ability_locks) bit must not also be a
# junction- or command-lock bit, or two items would fight over one bit.
# (Signature-vs-default disjointness is asserted against
# memory.GF_ABILITY_DEFAULTS in test_abilities.py.)
assert all(d.grant[2] not in
           set(COMMAND_ABILITY_IDS.values())
           | {aid for g in JUNCTION_LOCK_GROUPS.values() for aid in g}
           for d in ABILITY_LOCK_TABLE), \
    "an ability_locks item overlaps a junction/command lock group"

DEFAULT_FILLER = "500 Gil"
