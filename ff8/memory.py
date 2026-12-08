"""Memory map and process interface for FF8 Steam 2013 (FF8_EN.exe).

All offsets are module-relative statics (the 2013 port keeps the live savemap in static
module memory — no pointer chains). Sources: ff8-speedruns/ff8-memory (GPL-3.0),
ff8-speedruns/ff8-auto-splitter, wiki.ffrtt.ru FF8/Variables. See docs/research/ in the
repo for the full provenance report. Offsets marked VERIFY have not yet been confirmed
in-game by this project.
"""

import logging
import struct

logger = logging.getLogger("FF8Client")

PROCESS_NAME = "FF8_EN.exe"

# Near-miss executables players commonly have running instead of the supported
# one. Scanned while FF8_EN.exe can't be found, so the client's "waiting" loop
# can say what is actually wrong instead of retrying silently.
WRONG_PROCESS_HINTS = {
    "ffviii.exe": (
        "FF8 Remastered is running - Remastered is NOT supported. "
        "This world needs the Steam 2013 release (FF8_EN.exe)."),
    "ffviii_launcher.exe": (
        "The FF8 Remastered launcher is running - Remastered is NOT supported. "
        "This world needs the Steam 2013 release (FF8_EN.exe)."),
    "ff8_fr.exe": (
        "A non-English FF8 2013 executable is running (FF8_FR.exe). "
        "Only the English executable (FF8_EN.exe) is supported - "
        "switch the game's language to English in Steam."),
    "ff8_de.exe": (
        "A non-English FF8 2013 executable is running (FF8_DE.exe). "
        "Only the English executable (FF8_EN.exe) is supported - "
        "switch the game's language to English in Steam."),
    "ff8_es.exe": (
        "A non-English FF8 2013 executable is running (FF8_ES.exe). "
        "Only the English executable (FF8_EN.exe) is supported - "
        "switch the game's language to English in Steam."),
    "ff8_it.exe": (
        "A non-English FF8 2013 executable is running (FF8_IT.exe). "
        "Only the English executable (FF8_EN.exe) is supported - "
        "switch the game's language to English in Steam."),
    "ff8_launcher.exe": (
        "The FF8 2013 launcher is open but the game itself isn't running yet - "
        "press Play (the client attaches to FF8_EN.exe)."),
    # The 2000 PC release's exe; also what a Junction VIII profile pointed at
    # a non-Steam install launches.
    "ff8.exe": (
        "FF8.exe is running - that is the 2000 PC release (or a Junction VIII "
        "profile pointed at one), which is NOT supported. This world needs the "
        "Steam 2013 English release (FF8_EN.exe); in Junction VIII, set the game "
        "path to the Steam install."),
}


def find_wrong_process() -> str | None:
    """When FF8_EN.exe isn't running, name the near-miss the player has running
    instead (Remastered, a non-English 2013 exe, or just the launcher)."""
    import pymem.process
    try:
        names = {p.szExeFile.decode(errors="ignore").lower()
                 for p in pymem.process.list_processes()}
    except Exception:
        return None
    for name, hint in WRONG_PROCESS_HINTS.items():
        if name in names:
            return hint
    return None

# --- Music engine (Jukebox trap) ---
# Static RE of FF8_EN.exe 2026-09-11, mirroring FFNx's ff8_data.cpp chain:
# sm_battle_sound -> sdmusicplay -> sd_music_play. The game switches songs
# through sd_music_play(channel, akao_header, volume) [cdecl]: the header is
# "AKAO" + one byte holding (song id + 1); the function records the id in
# CURRENT_MUSIC[channel], then calls play_midi (the DirectMusic player, or
# FFNx's OGG/PSF player when AF3DN.P has jmp-hooked it). Field scripts reach
# it via MUSICLOAD/MUSICCHANGE; we reach it by running the same call on a
# remote thread inside the process. Verified live 2026-09-11 (FFNx install:
# Blue Fields -> Cactus Jack, FFNx log "sd_music_play (number=0, song_id=29,
# volume=127)"). Vanilla (DirectMusic) install not yet exercised.
SD_MUSIC_PLAY = 0x6B530
SD_MUSIC_PLAY_PROLOGUE = bytes.fromhex("81ec20010000568bb4242c010000")  # sub esp,0x120; push esi; mov esi,[esp+0x12c]
PLAY_MIDI = 0x6C2A0             # E9 here = FFNx external music hook installed
CURRENT_MUSIC = 0x18D2394       # u32[2] song id per channel ("Current BGM" in ff8-memory)
MUSIC_VOLUME_FULL = 127

# Song ids (ff8-memory reference/music.md). Ids >= 256 are streamed .wav
# tracks that don't fit the one-byte AKAO id, so they're not reachable here.
SONG_NAMES: dict[int, str] = {
    0: "Lose", 1: "The Winner", 4: "Never Look Back", 5: "Don't Be Afraid",
    7: "Dead End", 8: "Starting Up", 9: "Intruders", 12: "Don't Be Afraid (X-ATM092)",
    13: "Force Your Way", 14: "FITHOS LUSEC WECOS VINOSEC (No Intro)", 15: "Unrest",
    16: "The Stage is Set", 17: "The Landing", 18: "Love Grows", 19: "Waltz for the Moon",
    20: "Ami", 21: "Find Your Way", 22: "Julia", 23: "FITHOS LUSEC WECOS VINOSEC",
    24: "SeeD", 25: "Tell Me", 26: "Balamb GARDEN", 27: "Fear",
    28: "Dance with the Balamb-Fish", 29: "Cactus Jack", 35: "The Mission",
    36: "SUCCESSION OF WITCHES", 41: "Blue Fields", 42: "Breezy", 43: "Concert",
    46: "Timber Owls", 47: "Fragments of Memories", 48: "Fisherman's Horizon",
    49: "Heresy", 51: "My Mind", 52: "Where I Belong", 53: "Starting Up (Looped)",
    54: "Truth", 55: "Trust Me", 56: "Galbadia GARDEN", 57: "Martial Law",
    58: "Under Her Control", 59: "Only a Plank Between One and Perdition",
    60: "Junction", 61: "Roses and Wine", 62: "The Man with the Machine Gun",
    63: "A Sacrifice", 64: "ODEKA ke Chocobo", 65: "Drifting", 66: "Wounded",
    67: "Jailed", 68: "Retaliation", 69: "The Oath", 70: "Shuffle or Boogie",
    71: "Rivals", 72: "Blue Sky", 73: "Premonition", 75: "Galbadia GARDEN (No Intro)",
    76: "Maybe I'm a Lion", 77: "The Castle", 78: "Movin'", 79: "Overture",
    80: "The Spy", 81: "Mods de Chocobo", 82: "The Salt Flats", 83: "The Residents",
    84: "Lunatic Pandora", 85: "Silence and Motion", 86: "Tears of the Moon",
    88: "Tears of the Moon (Alternate)", 89: "Ride On", 90: "The Legendary Beast",
    91: "Slide Show Part 1", 92: "Slide Show Part 2", 93: "The Extreme",
    96: "The Successor", 97: "Compression of Time", 99: "The Landing (No Intro)",
}
# What the Jukebox trap puts on, auditioned in-game 2026-09-11 and picked
# from Discord suggestions: the Triple Triad theme, both chocobo themes, and
# the ragtime piano from Laguna's movie shoot. Never 0 (Lose — FFNx treats
# it as game over and flushes its music state) or 93 (The Extreme — FFNx
# pauses channel 0 for its intro).
JUKEBOX_SONGS: tuple[int, ...] = (70, 64, 81, 91, 92)


def akao_header(song_id: int) -> bytes:
    """The 16-byte stub sd_music_play parses: "AKAO", then song id + 1."""
    if not 0 <= song_id <= 254:
        raise ValueError(f"song id {song_id} does not fit the AKAO id byte")
    return b"AKAO" + bytes([song_id + 1]) + b"\0" * 11


def pick_jukebox_song(current: int, rng=None) -> int:
    """A JUKEBOX_SONGS entry other than what's playing now."""
    import random
    choices = [s for s in JUKEBOX_SONGS if s != current] or list(JUKEBOX_SONGS)
    return (rng or random).choice(choices)


def music_call_code(fn_addr: int, header_addr: int,
                    volume: int = MUSIC_VOLUME_FULL) -> bytes:
    """x86 stub for a remote thread: sd_music_play(0, header, volume); ret."""
    return (b"\x6a" + bytes([volume])                    # push volume
            + b"\x68" + struct.pack("<I", header_addr)   # push header
            + b"\x6a\x00"                                # push 0 (channel)
            + b"\xb8" + struct.pack("<I", fn_addr)       # mov eax, sd_music_play
            + b"\xff\xd0"                                # call eax
            + b"\x83\xc4\x0c"                            # add esp, 12 (cdecl)
            + b"\xc3")                                   # ret


# --- Core state ---
GIL = 0x18FE764                 # u32
GAME_MOMENT = 0x18FEAB8         # u16, savemap var 256 ("pro" in the autosplitter)
FIELD_ID = 0x18D2FC0            # u16, current/next field
ENGINE_STATE = 0x18E0758        # u32, 0 = field
MODULE_DISPATCH = 0x18D8FC6     # u16 mode_StateGlobal (community CT). CONFIRMED live
                                # 2026-08-28: 0=title, 2=worldmap, 3=battle,
                                # 100=victory transition (transient), 4=battle results
                                # (POST_BATTLE=1 throughout 100/4). 1=field
                                # (observed live 2026-08-31 on the new-game intro).
MODULE_BATTLE = 3
MODULE_BATTLE_WON = (100, 4)    # victory transition + results: the fight is
                                # already decided in the party's favour
MODULE_WORLDMAP = 2
MODULE_FIELD = 1
MODULE_MENU = 6                 # main menu open (observed live 2026-09-10; it
                                # flips a tick BEFORE the IN_MENU byte does)
MODULE_CARD_GAME = 8            # Triple Triad. Live 2026-10-02: FIELD_ID keeps
                                # the field the game was started from, POST_BATTLE
                                # pulses with junk values throughout (safe ticks
                                # happen between pulses), and TT_WINS rises at the
                                # end of the game, still inside module 8
MODULE_TITLE = 0                # title screen — the game's only route to the
                                # load menu (no in-game load exists), so seeing
                                # it means any save could be loaded next
IN_MENU = 0x1976358             # u8 bool
POST_BATTLE = 0x1678CA4         # u8, in post-battle results screen

# --- Battle tracking (autosplitter names: fight1 = POST_BATTLE, fight2 = IN_MENU) ---
ENCOUNTER_ID = 0x1996DA8        # u16, current/last encounter
# Ultimecia final-battle state machine (FF8Autosplitter.asl):
ULTIMECIA_FIELD = 573           # field ID of the final battle sequence
ENEMY_HP_P2 = 0x1927D98         # i32, phase 2 HP pool
ENEMY_HP_P3 = 0x1927F38         # i32, phase 3 HP pool
ENEMY_HP_P1M = 0x1927F3C        # i32, phase 1 max-HP marker (0 -> >0 = fight started)
FINAL_BLOW = 0x1927C30          # u8?, 0 -> 1 on the killing blow in phase 3.
                                # UNRELIABLE live 2026-08-28: read 52/62 (garbage)
                                # around the real fight and the ==1 edge never
                                # appeared at 2 Hz — kept only as a fast path;
                                # the authoritative win signal is phase 3 +
                                # battle exited alive (track_goal)

# --- Inventory: 198 entries x 2 bytes (item id, quantity) ---
INVENTORY = 0x18FE79C
INVENTORY_SLOTS = 198

# --- Characters: 8 records of 0x98, savemap order Squall..Edea (README
# "Character - Party Struct"). 32 magic slots at +0x10: (spell id, qty) byte pairs.
CHAR_BASE = 0x18FE0E8
CHAR_STRIDE = 0x98
CHAR_COUNT = 8
CHAR_PERMANENT = 6              # records 6-7 (Seifer, Edea) leave the roster;
                                # magic stocked there strands once they're gone
CHAR_MAGIC_OFFSET = 0x10
CHAR_MAGIC_SLOTS = 32
CHAR_CUR_HP_OFFSET = 0x00       # u16 current HP (Hyne PERSONNAGES.current_HPs)
CHAR_MAX_HP_OFFSET = 0x02       # u16 max HP

# Junction block (Hyne PERSONNAGES). Verified against all 273 library saves
# 2026-09-02 (save-library scan): gfs at +0x58 is the junctioned-GF
# bitmask — bits only for owned GFs, never the same GF on two characters — and
# every unjunctioned record holds zeros across the whole block, so "clear to
# zero" is exactly the game's own empty state.
#   +0x50 commands[3]+pad   +0x54 abilities[4]   +0x58 u16 junctioned GFs
#   +0x5A u2 / +0x5B alternative_model (SeeD/Galbadia costume — PRESERVE)
#   +0x5C j_HP..j_CHC (9 junctioned-magic ids)  +0x65 elem/status atk+def (10)
CHAR_GFS_OFFSET = 0x58
CHAR_JUNCTION_BLOCK1_OFFSET = 0x50   # commands + abilities + gfs
CHAR_JUNCTION_BLOCK1_LEN = 10
CHAR_JUNCTION_BLOCK2_OFFSET = 0x5C   # junctioned magic + elem/status junctions
CHAR_JUNCTION_BLOCK2_LEN = 19
# Sub-fields of the junction block (Hyne PERSONNAGES field order), used by the
# junction_locks / command_locks enforcement to strip exactly one stat or
# command instead of the whole block. The block's bounds and its all-zero
# unjunctioned state are library-verified (2026-09-02); the per-field order
# below is Hyne's struct order — CONFIRMED live 2026-09-03 (lock-suite
# self-test: zeroing a stat byte reads back as exactly that junction removed,
# and an equipped locked command slot empties cleanly).
#   +0x50 commands[3] (equipped command ability ids; empty slot = 0)
#   +0x5C j_HP j_STR j_VIT j_MAG j_SPR j_SPD j_EVA j_HIT j_LUCK (spell ids)
#   +0x65 elem-atk (1)  +0x66 st-atk (1)  +0x67 elem-def[4]  +0x6B st-def[4]
# (Hyne j_attEle, j_attMtl, j_defEle[4], j_defMtl[4]). The two middle fields
# were swapped here until 2026-10-02: with ST-Atk-J owned and Elem-Def-J
# locked, the client wiped the status-attack junction every safe tick. The
# 273-save library agrees with Hyne: 0x66 holds Slow/Blind/Pain/Sleep, 0x67+
# Firaga/Flare/Shell (test_memory pins this).
CHAR_COMMANDS_OFFSET = 0x50
CHAR_COMMANDS_LEN = 3
CHAR_ABILITIES_OFFSET = 0x54   # equipped ability ids, 4 slots (empty = 0)
CHAR_ABILITIES_LEN = 4
# Kernel ability id of Enc-None (Hyne Abilities order; abilities.py). Written
# into an empty slot it stops random encounters at once, no GF needed —
# live-verified on the world map 2026-09-14 (Battle Assist `enc`).
ENC_NONE_ABILITY = 81
MAIN_CHAR_COUNT = 6            # Squall..Selphie; Seifer/Edea are guest records
# junction-lock primary ability id -> the char-record bytes it powers
JUNCTION_CHAR_BYTES: dict[int, tuple[int, ...]] = {
    1: (0x5C,), 2: (0x5D,), 3: (0x5E,), 4: (0x5F,), 5: (0x60,),
    6: (0x61,), 7: (0x62,), 8: (0x63,), 9: (0x64,),
    10: (0x65,), 11: (0x66,),
    12: (0x67, 0x68, 0x69, 0x6A), 13: (0x6B, 0x6C, 0x6D, 0x6E),
}
CHAR_NAMES = ["Squall", "Zell", "Irvine", "Quistis", "Rinoa", "Selphie",
              "Seifer", "Edea"]
LOCKABLE_CHARS = (1, 2, 3, 4, 5)     # Zell..Selphie; Squall and the guest
                                     # records (Seifer, Edea) are never locked

# --- GFs: 16 records of 0x44 bytes; unlock flag byte at record start +? ---
# Quezacotl's unlock byte confirmed at 0x18FDCB9; Siren (index 3) at 0x18FDD85
# cross-checks against the autosplitter. Full record layout (HP/EXP/abilities) VERIFY.
GF_UNLOCK_BASE = 0x18FDCB9
GF_RECORD_STRIDE = 0x44
GF_COUNT = 16
GF_RECORD_BASE = GF_UNLOCK_BASE - 0x11      # 0x18FDCA8: record start (Hyne GF struct)
# GF learned-ability bitmask: Hyne GF.completeAbilities[16] at record +20,
# bit i = kernel ability id i (0..115; Hyne Abilities list order). Per-GF
# DEFAULT masks below are the pre-initialized new-game state — unanimous
# across all 273 library saves where the GF is not yet owned (save_scan,
# 2026-09-01) — so a multiworld-granted GF arrives with exactly these bits and
# "learned beyond default" is never satisfied by receipt alone.
GF_ABILITIES_OFFSET = 20
GF_ABILITIES_LEN = 16
# Hyne GFORCES.APs[24] at +36 (name 12, exp 4, u1, exists, HPs 2, abilities
# 16): one AP counter per learnable ability, indexed by the GF's own ability
# list; the game adds a won battle's AP to the counter of the ability being
# learned (+64 `learning`). Byte-sized: costs top out at 250.
GF_AP_OFFSET = 36
GF_AP_LEN = 24
# Hyne GFORCES.learning at +64 (after kills u16 +60 and KOs u16 +62): the
# kernel ability id the GF is learning, 0 = none. Save library 2026-12: the
# value's position in the GF's learn list is the index of the one AP counter
# that is part-way (Quezacotl learning 1 = HP-J, list index 8, counter 8 at
# 14/50), and a finished ability's counter rests at its cost.
GF_LEARNING_OFFSET = 64
GF_ABILITY_DEFAULTS: list[int] = [int.from_bytes(bytes.fromhex(h), "little") for h in (
    "1000f000000000000000000000000000",  # Quezacotl: Mag-J, Magic, GF, Draw, Item
    "2000f000000000000000000000000000",  # Shiva: Spr-J + commands
    "0404f000000000000000000000000000",  # Ifrit: Str-J, Elem-Atk-J + commands
    "1028f000000000000000000000000000",  # Siren: Mag-J, ST-Atk-J, ST-Def-J + commands
    "0200f000800000000000000000000000",  # Brothers: HP-J, HP+20% + commands
    "1000f400000000000000000000000000",  # Diablos: Mag-J, Abilityx3 + commands
    "0800f400000000000000000000000000",  # Carbuncle: Vit-J, Abilityx3 + commands
    "2040f000000000000000000000000000",  # Leviathan: Spr-J, Elem-Defx2 + commands
    "0414f000000000000000000000000000",  # Pandemona: Str-J, Elem-Atk-J, Elem-Def-J + commands
    "0401f400000000000000000000000000",  # Cerberus: Str-J, Hit-J, Abilityx3 + commands
    "2040f400000000000000000000000000",  # Alexander: Spr-J, Elem-Defx2, Abilityx3 + commands
    "000cf000000000000000000001000000",  # Doomtrain: Elem-Atk-J, ST-Atk-J, Junk Shop + commands
    "0000f800001004000000000000010000",  # Bahamut: Abilityx4, Str+60%, Mag+60%, Forbid Mag-RF + commands
    "0000f000000000003e00000000000000",  # Cactuar: the five stat Bonuses + commands
    "0000f0000c0000030000000000000000",  # Tonberry: LV Down/Up, Eva+30%, Luck+50% + commands
    "c001f000200000000000000000000000",  # Eden: Spd-J, Eva-J, Hit-J, Devour + commands
)]
GF_ABILITY_DEFAULT_BITS: list[int] = [m.bit_count() for m in GF_ABILITY_DEFAULTS]


def gf_abilities_addr(gf_index: int) -> int:
    """Module offset of a GF's 16-byte learned-ability mask."""
    return GF_RECORD_BASE + gf_index * GF_RECORD_STRIDE + GF_ABILITIES_OFFSET

# --- Draw point state: 2-bit fields, 4 per byte (ff8-memory README) ---
# Slot N -> byte DRAW_POINTS + N//4, bits (N%4)*2. 0=Full, 1=Half, 2=Empty,
# 3=Exhausted (never refills). Nonzero = the player has drawn it recently.
DRAW_POINTS = 0x18FEA2C
DRAW_POINTS_LEN = 0x40
DRAW_POINT_SLOTS = DRAW_POINTS_LEN * 4

# --- Draw point definitions: one byte per slot, same slot order as the state
# bits above, in the exe's .data (RVA == file offset 0x792328; FF8_EN.exe only,
# other languages sit elsewhere). Bits 0-5 = kernel magic index of the spell
# the point gives, 0x40 = refills, 0x80 = bountiful. Maelstrom's draw-point
# shuffle patches exactly this table in the exe, so the client reads it live
# at attach and lets in-game spell renames follow it instead of trusting the
# vanilla spell names in locations.py (which the tests cross-check against
# this table). Vanilla bytes read from the unmodded 2013 exe; they equal
# Maelstrom's own copy of the original table.
DRAW_POINT_DEFS = 0x792328
DRAW_POINT_DEFS_LEN = 0x100
DRAW_POINT_SPELL_MASK = 0x3F
DRAW_POINT_REFILLS = 0x40
DRAW_POINT_BOUNTIFUL = 0x80
DRAW_POINT_DEFS_VANILLA = bytes.fromhex(
    "5544999b0dccc7d5c1e9e6725506e3d8dedd21a0554a48705b4cc2ee094bc5e6"
    "59ecdc171fddef56e3deda1993c9105744d152e12d0f6565d81feb0e6913676a"
    "d05764570f8e68e74b2c2dc93020d34643d2ce5658195c5ba213f110e3e4d7d8"
    "e5dae1220f5756725b645c65580f200e10311319228181818181818181818181"
    "555b474248454441554a565b725e634b4c584d5d4e4965435a46674f5c645157"
    "52195f2011616a1013226766d16869cf6b6ced6e6f707193d2d1d0cecfe0d3e2"
    "d9d2d1d0cecfe0d3e2d9d2d1d0cecfe0d3e2d9d3d0cecfe0d3e2d9d0cee2e0d3"
    "e2d9d0cecfe0d3e2d9d0e2cfe0d3e2d9d0cecfe0d34455dce71021200e0f13f2")


def draw_point_spells(defs: bytes) -> list[int]:
    """Kernel magic index per draw point slot from a DRAW_POINT_DEFS table."""
    return [b & DRAW_POINT_SPELL_MASK for b in defs]

# --- Battle ally slots: 3 records of 0xD0 (README "Battle - Ally Slots") ---
BATTLE_ALLIES = 0x1927B18
ALLY_STRIDE = 0xD0
ALLY_COUNT = 3
ALLY_CUR_HP = 0x10              # u16 (the field is u32; ally HP never exceeds 9999)
ALLY_MAX_HP = 0x14              # u16
# Slot layout shared by allies and enemies (community CT; live probe 2026-09-14
# read atbmax=12000, atb 0..12000, HP as u32 in every occupied slot).
SLOT_ATB_MAX = 0x08             # u32, 12000 observed
SLOT_ATB_CUR = 0x0C             # u32, a turn is ready when it reaches the max
SLOT_CUR_HP = 0x10              # u32
SLOT_MAX_HP = 0x14              # u32
# --- Battle enemy slots: 4 records of 0xD0 straight after the allies (CT
# "Battle - Enemy Slots"; slot 7 onwards is other data). A dead enemy keeps
# its max HP with current 0; an empty slot is all zero.
BATTLE_ENEMIES = BATTLE_ALLIES + ALLY_COUNT * ALLY_STRIDE   # 0x1927D88
ENEMY_STRIDE = ALLY_STRIDE
ENEMY_COUNT = 4
# Per-slot level and battle stats (community CT "Level", "Battle - Strength"
# ... rows: 0x1927E3C = enemy slot 1 + 0xB4, same offsets on the ally slots).
# The damage formulas read these bytes, so scaling them at battle start
# changes the fight (enemy_power option).
SLOT_LEVEL = 0xB4
SLOT_STR = 0xB5
SLOT_VIT = 0xB6
SLOT_MAG = 0xB7
SLOT_SPR = 0xB8
SLOT_SPD = 0xB9

# --- Triple Triad (README "Triple Triad - Stats", CONFIRMED rows) ---
TT_WINS = 0x18FEFAC             # u16 total card wins (Hyne TTCARDS.tt_victory_count)
# CC Group quest bitmask offsets live in locations.py next to their checks.

# --- Hyne-derived savemap offsets (live MAIN base 0x18FDCA8, cross-anchored via
# persos/items/gil/game-moment/tt-rules/CC-byte/tt-wins; see docs/research).
# Live-save verification 2026-08-27 confirmed QUISTIS_LIMITS, ANGELO_KNOWN,
# TIMBER_MANIACS, and CARDS_RARE exactly. The MISC2 internals (DREAM_FLAGS,
# TONBERRY_KING_FLAG, BATTLES_WON, SEED_TEST_LEVEL, UFO_KILLED) were then
# confirmed OFFLINE 2026-08-31 by decoding 273 library saves with
# tools/save_scan.py (save MAIN == live savemap image; see that tool's docstring).
QUISTIS_LIMITS = 0x18FE76C      # u16 bitmask, blue magics learned (LIMITB+0) CONFIRMED
ZELL_DUELS = 0x18FE76E          # u16 bitmask, Duel moves known (LIMITB.zell, LIMITB+2).
                                # Bit order = Hyne ZellLBs list: 0 Punch Rush, 1 Booya,
                                # 2 Heel Drop, 3 Mach Kick, 4 Dolphin Blow, 5 Meteor
                                # Strike, 6 Burning Rave, 7 Meteor Barret, 8 Different
                                # Beat, 9 My Final Heaven. CONFIRMED offline 2026-08-31
                                # across 273 library saves: innate mask 0x004F set in
                                # every save, no bits past bit 9, and each learned bit
                                # (4/5/7/8/9) appears only in saves that own the matching
                                # Combat King issue (184/185/186/187/188) — reading the
                                # magazine sets the bit, exactly like Angelo's tricks.
ANGELO_KNOWN = 0x18FE773        # u8, Pet Pals issues read (LIMITB+7) CONFIRMED;
                                # bit order Rush..Wishing Star, innate bits 0/4 never set
ANGELO_COMPLETED = 0x18FE772    # u8, tricks fully learned (LIMITB+6); unused, for research
# MISC2.dream (MISC2+82). Bits per Hyne SaveData.h, CONFIRMED offline 2026-08-31
# against 273 library saves: bit 1 Odin, bit 2 Phoenix, bit 3 Gilgamesh
# (Gilgamesh CLEARS Odin — the two bits never coexist), bit 4 "Angelo disabled"
# (set while Rinoa is comatose, Esthar..Lunar Base), bit 5 "Angel Wing enabled"
# (Rinoa's sorceress limit, from the Ragnarok onward). Bits 4/5 are story-driven
# and must never be clobbered: the client only ORs its cameo bits in.
# Bit 0 = a Laguna dream is playing: set in exactly the 27 library saves whose
# party is Laguna/Kiros/Ward (ids 8-10), clear in the other 258 (2026-10-06).
DREAM_FLAGS = 0x18FE97A
DREAM_ACTIVE = 0x01
DREAM_ODIN = 0x02
DREAM_PHOENIX = 0x04
DREAM_GILGAMESH = 0x08
DREAM_ANGELO_DISABLED = 0x10
DREAM_ANGEL_WING = 0x20
TONBERRY_KING_FLAG = 0x18FE944  # u32 tomberry_sr_vaincu, 0 -> 1 on kill (MISC2+28).
                                # CONFIRMED offline 2026-08-31: =1 in exactly the 52
                                # legit saves that own GF Tonberry (and >=20 kills in
                                # misc2+24 tomberry_vaincus); 0 everywhere else.
TIMBER_MANIACS = 0x18FEAE8      # u16 bitmask of issues collected (FIELD+48) CONFIRMED
                                # bit -> location map from Hyne ItemEditor.cpp
                                # (bit0 Balamb Hotel .. bit13 White SeeD Ship),
                                # library-validated 2026-09-02; bits 14/15 unused.
CHOCOBO_FORESTS = 0x18FEC20     # vars 616-622: seven forest quest bytes; 0x80 =
                                # solved (library-settled 2026-09-02, values only
                                # {0,02,20,40,80}). Var->forest identity UNKNOWN —
                                # solved-count ladder only until one live diff.
CARDS_RARE = 0x18FEFA6          # 5 bytes, bit per rare card 77..109 (TTCARDS+110) CONFIRMED

# MISC2 struct base = 0x18FE928 (packed layout from Hyne SaveData.h). Interior
# anchors observed live or in the ff8-memory README: game_time (+0) is the
# README's confirmed IGT row, countdown (+4) its timer row, battle_escaped (+18)
# its 0x18FE93A row — so the struct's packing holds in live memory, unlike MISC3.
MISC2_BASE = 0x18FE928
GAME_TIME = MISC2_BASE          # u32 play time in seconds (live 2026-10-02: +3 over 3 s)
BATTLES_WON = 0x18FE934         # u32 victory_count (MISC2+12), battles won total.
                                # Offline 2026-08-31: equals MISC3.victory_count (var 20)
                                # in 270/273 saves (off by 1-4 in the rest), plausible
                                # 0..4157 range -> consistent; live +1 edge still unseen.
BATTLES_ESCAPED = 0x18FE93A     # u16 battle_escaped (MISC2+18); also the ff8-memory
                                # README's confirmed row for this address. Offline
                                # 2026-08-31: 0..180 across 273 saves, growing by disc.
TONBERRY_KILLS = 0x18FE940      # u32 tomberry_vaincus (MISC2+24), Tonberries killed.
                                # Offline 2026-08-31: 0 everywhere except Tonberry-quest
                                # saves (20/21/23) — the King spawns at 20.
MAGIC_DRAWN = 0x18FE95C         # magic_drawn_once[8] (MISC2+52): bit (spell_id - 1) set
                                # the first time that magic is obtained (draw points
                                # count: all 20 library saves that drew the FH Ultima
                                # point carry Ultima's bit). AP grants write inventory
                                # slots directly and never touch this — the drawn-magic
                                # ladder can't be self-fired by multiworld magic filler.
                                # CONFIRMED offline 2026-08-31: Fire (bit 0) set in
                                # 262/273 saves, Apocalypse (bit 19) only on final-battle
                                # saves, no bits >= 56 anywhere.
MAGIC_DRAWN_LEN = 7             # spell ids 1..56 -> bits 0..55: seven full bytes
# Only battle code writes magic_drawn_once (2026-10-23 xref of FF8_EN.exe):
# the start/end sweeps (0x48B7E0 / 0x48B8B0) mark every spell the active
# party holds, Draw -> Cast marks the spell drawn (battle command 6, call at
# 0x48D717), and the Magic command (command 2, 0x48D7D3) marks the spell for
# ANY caster: the stock lookup is skipped for slots 3+, the enemies. An
# enemy's Aura sent First Draw: Aura (Discord, 2026-10-13..23). A party
# caster holds what it casts, so the sweeps already cover it; the client
# NOPs this one call (memory.patch_code, bytes checked first).
MAGIC_CAST_DRAWN_CALL = 0x8D885             # module-relative: call 0x48B7A0
MAGIC_CAST_DRAWN_CALL_BYTES = bytes.fromhex("e816dfffff")
NOP5 = bytes.fromhex("0f1f440000")
NOP7 = bytes.fromhex("0f1f8000000000")
# The two sweeps' own write, `or [eax*4 + magic_drawn_once], edx`, inside the
# battle-start (0x48B7E0) and battle-end (0x48B8B0) routines. With both gone
# the mask is written by Draw -> Cast alone (and by the client, on a stock
# rise or a drained draw point), so stock the multiworld handed over never
# reads as drawn. Until 2026-12 the client let the sweeps run and cleared
# the bits of granted-but-undrawn spells on every safe tick, which also
# threw away a real Draw -> Cast of such a spell and showed the checks as
# "satisfied but unsent" between ticks (Discord 2026-11: First Draw:
# Tornado, Magic Collection 20/30/40).
MAGIC_SWEEP_WRITE_BYTES = bytes.fromhex("0914855ce9cf01")
MAGIC_SWEEP_PATCHES = (
    (0x8B84E, MAGIC_SWEEP_WRITE_BYTES, NOP7),      # battle start
    (0x8B93B, MAGIC_SWEEP_WRITE_BYTES, NOP7),      # battle end
)
PAGE_EXECUTE_READWRITE = 0x40
# Field draw points (FF8_EN.exe 0x522770, 2026-10-26 xref of the table at
# DRAW_POINT_DEFS). "Who will draw?" prints every name grey and turns one
# white only when 0x47ED90(record, spell) says that character can take a copy
# of the point's REAL spell (its first stack under 100, or a slot whose spell
# byte is 0) AND the character has the Draw command. Anyone else adds 0
# copies, gets the "can't draw" line and goes back to the menu, so the point
# never drains and its check can't be taken while every Draw holder is full
# of a spell the client's rename hides (Discord 2026-10-26: Laguna's dream,
# Galbadia Garden). With draw point checks on, the client changes two jumps:
# (module offset, vanilla bytes, patched bytes)
DRAW_POINT_PATCHES = (
    (0x122B65, bytes.fromhex("7564"), bytes.fromhex("9090")),  # 0x522B65 jne: no
                                     # room keeps the name grey -> white = has Draw
    (0x122E31, bytes.fromhex("7539"), bytes.fromhex("eb39")),  # 0x522E31 jne: 0
                                     # copies -> "stocked 0" and the point drains
)
ENEMIES_SCANNED = 0x18FE964     # ennemy_scanned_once[20] (MISC2+60): bit per enemy
                                # scan-page ever viewed. Offline 2026-08-31: popcount
                                # 0..134 across 273 saves, monotone with progress in
                                # each series. VERIFY live (which action sets a bit).
ENEMIES_SCANNED_LEN = 20
SEED_TEST_LEVEL = 0x18FE98B     # u8 testLevel (MISC2+99), SeeD written tests passed.
                                # Offline 2026-08-31: 0..30 across 273 saves, 30 on
                                # every kitchen-sink save -> consistent.

# Triple Triad card inventory (Hyne TTCARDS struct). Base = CARDS_RARE - 110;
# pinned live by two already-confirmed interior fields: cards_rare (+110) and
# tt_victory_count (+116 == TT_WINS). cards[77] at +0: one byte per common card,
# low 7 bits = quantity currently held, bit 7 = "obtained at least once" (Hyne's
# TTriadEditor "exists" flag). CONFIRMED offline 2026-08-31: in 273 saves bit 7
# is a strict superset of qty>0 (0 violations); card-refining runs show 60+
# bit-7 cards with <12 held. The unique-card ladder counts bit 7 so refining
# cards into items (core FF8 play) can't stall a collection check.
TT_CARDS = 0x18FEF38
TT_CARD_SEEN = 0x80
TT_CARDS_COMMON = 77
CARDS_RARE_COUNT = 33

# Triple Triad rules per region (FIELD.tt_rules[8], vars 272-279; the
# ff8-memory README's confirmed "TT rules per region" row). One bitmask per
# region, order per Hyne TTriadEditor: 0 Balamb, 1 Galbadia, 2 Trabia,
# 3 Centra, 4 Dollet, 5 FH, 6 Lunar Gate, 7 Esthar. Bits (same source):
# 0 Open, 1 Same, 2 Plus, 3 Random, 4 Sudden Death, 5 (Retry), 6 Same Wall,
# 7 Elemental. Virgin values are unanimous across all 19 early library saves
# (moment <= 50): 01/02/0C/0E/88/90/DF/C0 — so "virgin bit now clear" is a
# clean abolition signal (spreading only ever ADDS bits). Abolition evidence
# across 273 saves: Dollet Random cleared in 60, Trabia 54, Centra 29,
# Lunar Gate 15.
TT_RULES = 0x18FEAC8
TT_RULES_REGIONS = 8
TT_RULE_OPEN = 0x01
TT_RULE_RANDOM = 0x08
# Wins against Balamb Garden players (FIELD.tt_bgu_victory_count, var 478) —
# the counter the CC Group questline paces itself on. Offline 2026-08-31:
# bimodal across the library — 0 on non-card saves, 30..129 on every save
# with any CC-member bit set.
BGU_WINS = 0x18FEB96

# Character records (savemap PERSONNAGES, order Squall/Zell/Irvine/Quistis/
# Rinoa/Selphie/Seifer/Edea): weaponID byte at +0x09, between the live-anchored
# HP (+0) / EXP (+4) and magic (+0x10) fields. Kernel weapon ids, grouped per
# character (Hyne Data.cpp): Squall 0-6, Zell 7-10, Irvine 11-14, Quistis 15-18,
# Rinoa 19-23, Selphie 24-27, Seifer 28, Laguna/Kiros/Ward 30-32. CONFIRMED
# offline 2026-08-31: every one of 273 library saves reads inside those ranges
# (tools/save_scan.py check).
CHAR_WEAPON_OFFSET = 0x09
# Character EXP u32 at record +4 (Hyne PERSONNAGES.exp). Level is flat 1000
# EXP per level: level = exp // 1000 + 1 (Hyne PersoEditor sets exp =
# (level-1)*1000; every legit maxed library save sits at exactly 99000 =
# level 100). The save-header "level" byte is NOT this — it tracks the party
# average (a maxed Squall coexists with header levels 58-61), so level checks
# read the character record, not the header.
CHAR_EXP_OFFSET = 0x04
SQUALL_EXP = CHAR_BASE + CHAR_EXP_OFFSET
# MISC1.unlocked_weapons (Hyne SaveData.h, misc1+4): u32 bitmask, bit i = kernel
# weapon id i is LISTED in the junk shop. Read from the exe 2026-10-10: opening
# the shop sets the bit of every weapon a joined character can afford and has
# the parts for (0x4EA4D0, 0x4EA770), and the list shows exactly the weapons
# whose bit is set (a third write sits in the shop's drawing code, 0x4FD8A0).
# Monotonic, base weapons always set, every equipped id's bit set (285 library
# saves) — a superset of "weapon ever made", so the remodel checks read
# weaponID instead. Kept for /ff8verify.
WEAPONS_UNLOCKED = 0x18FE750

# Savemap field-variable block (vars 0..1023); GAME_MOMENT == VAR_BLOCK + 256.
# Vars 0..255 are the engine's MISC3 struct (Hyne SaveData.h) — packing anchored
# by seedExp (+16 == the ff8-memory README's confirmed "SeeD test points"
# 0x18FE9C8 row) and last_field_id (+84 == its "previous map ID" 0x18FEA0C row).
VAR_BLOCK = 0x18FE9B8
STEPS = 0x18FE9BC               # u32 MISC3.steps (var 4), lifetime step counter.
                                # Offline 2026-08-31: 3.7k on a fresh Balamb save up to
                                # 8.8M on kitchen-sink saves, monotone with playtime.
SEED_EXP = 0x18FE9C8            # u16 MISC3.seedExp (var 16) — SeeD rank points; rank =
                                # exp // 100, 0..31 with 31 = rank A (Hyne MiscEditor).
                                # The ff8-memory README's confirmed "SeeD test points"
                                # row. NON-MONOTONIC: decays every 3rd payslip / on bad
                                # conduct — rank checks rely on AP's once-sent latch, so
                                # they fire on the highest rank SEEN while connected.
                                # Offline 2026-09-01 (273 saves): graduation (moment 17)
                                # awards ~500 (one save 430); battles regain it (500->
                                # 546->552 on a testLevel=0 run); decay floor 138; legit
                                # ceiling exactly 3100 (=A); 5 cheated saves read 4095.
MONSTER_KILLS = 0x18FE9FC       # u32 MISC3.monster_kills (var 68), total enemies felled.
                                # Offline 2026-08-31: >= per-character kills[8] sum in
                                # all 273 saves, ~1.8x battles won -> consistent.
                                # STALE between field loads: the exe (0x52BC00, run when
                                # a field script loads) zeroes it and re-sums the eight
                                # character records' kill counters, so world-map kills
                                # count only at the next town. The Monsters Felled
                                # ladder sums the records itself (CHAR_KILLS_OFFSET).
CHAR_KILLS_OFFSET = 0x90        # u16 kills in each character record (Hyne PERSONNAGES.kills)
CHAR_EXISTS_OFFSET = 0x94       # u8 "exists": nonzero once the character has joined
                                # (live 2026-10-02: Squall 15, Zell 9, Irvine 0 at moment 205)

# CC Group membership bits (Jack/Club/Spade/Heart/Diamond = bits 0,1,2,3,4;
# live-verified 2026-08-27). Checks referencing it live in locations.py.
CC_GROUP_FLAGS = 0x18FEB95

# Ultimecia Castle seals (the autosplitter's `seal` byte; IDA var 334
# `UltimeciaSeals`). u8 BITMASK, one bit per broken seal — NOT a count.
# Confirmed offline 2026-08-31 across the save library: 0x00 on castle-entry
# saves, 0x21 on speedrun saves that break exactly two seals, 0xF7/0xEB on
# partial clears, 0xFF on all-seals saves. Seals broken = popcount.
SEAL_FLAGS = 0x18FEB06

# CC Group rank byte 2 (Hyne FIELD.tt_players_bgu_dialogs2, var 475):
# bit 1 = Kadowaki rank, bit 5 = King. VERIFY live.
CC_DIALOGS2 = 0x18FEB93
# Queen of Cards "last created card" 0-5 (FIELD.tt_cardqueen_quest, var 300).
QUEEN_QUEST = 0x18FEAE4
# PuPu/UFO quest byte (WORLDMAP.koyok_quest, varblock+1397): bits 2-5 the four
# sightings, bit 6 UFO?? beaten, bit 7 PuPu concluded. VERIFY live.
PUPU_QUEST = 0x18FEF2D
# UFO?? kill flag bit 0 (MISC2.ufo_battle_encountered, +32). VERIFY live.
UFO_KILLED = 0x18FE948

# --- World map vehicle state (vehicle_unlocks option) ---
# Hyne SaveData.h WORLDMAP struct = var block + 1280, 128 bytes (PUPU_QUEST
# above == its koyok_quest at +117, anchoring the base). The vehicle position
# blocks stay all-zero until the story first parks the vehicle — library scan
# 2026-09-03 (save_scan.py vars 1280 1407): bgu_pos first nonzero at disc 2 /
# moment ~750 (Garden becomes mobile), ragnarok_pos at disc 3 / moment ~3150
# (the airship). SPAWN is GAME_MOMENT-gated (proven live 2026-09-08: a Disc-1
# save with var256 baked to 3167 spawns the Ragnarok); the position blocks only
# say WHERE, not whether. Each block is 6 int16 words but encodes int32 X and Y
# as low/high word pairs: [Xlo, Xhi, Ylo, Yhi, height, heading]. The [3] word is
# the HIGH word of Y, NOT a "type marker" — zeroing it throws a seeded vehicle
# 65536 units (one world-map segment) away, which is what defeated every prior
# relocation attempt (confirmed live 2026-09-08).
WORLDMAP_BASE = 0x18FEEB8
WM_POS_LEN = 12                 # int32 X + int32 Y (word pairs) + height + heading
WM_CHAR_POS = WORLDMAP_BASE + 0
WM_RAGNAROK_POS = WORLDMAP_BASE + 24
WM_BGU_POS = WORLDMAP_BASE + 36
# vehicles_instructions_worldmap (+116), Hyne bit comment
# "voiture|Unused|BGU|Chocobo|Hydre|???|???|Unused": bit 0 car, bit 2 mobile
# Garden, bit 4 Ragnarok. Availability/usage-help bits; kept set alongside a seed.
WM_VEHICLE_FLAGS = WORLDMAP_BASE + 116
WM_FLAG_BGU = 0x04
WM_FLAG_RAGNAROK = 0x10
# Live world-map avatar "vehicle type" (0 on foot; 0x30/0x31/0x32 while riding a
# vehicle). Read to suppress the moment-window while the player is already
# aboard. CONFIRMED live 2026-09-08 (rose to 0x32 on boarding the Ragnarok).
WM_AVATAR_TYPE = 0x1C409E0
WM_RIDING_TYPES = (0x30, 0x31, 0x32)
# The world map's own u16 copy of GAME_MOMENT. sub_544860 copies var256 into
# it on every map load (0x5448F2 / 0x544903), right before vehicle placement;
# the entrance script's "moment >=" / "moment <" tests read THIS copy every
# tick (0x54613A), not var256. The early-vehicle window fakes var256 during
# that load, so the copy kept the fake after the window closed and every town
# door judged a Disc-1 player at Disc 3 (Timber before Dollet, Edea's House,
# FH...). CONFIRMED live 2026-10-02: var256 205 on the world map, copy 3167.
WM_MOMENT_COPY = 0x1C36BDE

# --- Story keys (story_keys option) ---
# wmsetus.obj is decompressed whole into a fixed buffer on every world-map
# load; section 8 of it is the ENTRANCE SCRIPT the world map evaluates every
# tick (docs/research/world-map-entrances.md). Story keys patch u16 words
# inside it (regions.STORY_KEY_AREAS carries the offsets + vanilla values).
WMSET_BUF = 0x1A9DC3C
ENTRANCE_SCRIPT = WMSET_BUF + 0xB70
ENTRANCE_SCRIPT_LEN = 0xA5C
# Pointer to the walkmesh triangle under the avatar; byte +0xE bit 3 of the
# 16-byte record marks a town footprint ("door tile").
WM_CUR_TRIANGLE_PTR = 0x1C409FC
WM_DOOR_TILE_MASK = 0x08
# {active, avatar type, wm entry field, 0xFF}: what the world map posts when
# a door fires; byte 2 is the wm field (0..71) the entrance script chose.
WM_EXIT_REQUEST = 0x1C36B4C

# --- Fast-travel warp (fast_travel option) ---
# Live world-map position, three signed i32 (X, Y, Z) — ff8-memory's
# "World map X/Y/Z (Squall)". Writing these teleports the avatar; the engine
# reloads the destination segment terrain (proven live 2026-09-06). This is a
# DIFFERENT space from the savemap char_pos (int16); the world-map.md landmark
# table is in this space, so its coords are written verbatim.
WORLD_POS = 0x1C3EE80          # i32 X; +4 Y; +8 Z
# Item/magic menu "use on who?" target — the cursor's place in the menu's
# character list, which holds every JOINED character (char record exists
# byte != 0) in roster order, reserve members included. NOT the roster index:
# live 2026-10-02 at moment 205 (Irvine and Rinoa not joined; party Squall,
# Zell, Selphie; Quistis in reserve) a Potion on Squall/Zell/Selphie stored
# 0/1/3. It persists after the menu closes (2026-09-08). The in-game warp
# trigger reads it the tick it sees the warp item consumed.
WARP_TARGET_CHAR = 0x1976D10   # u8, index into joined_chars()

# MISC2 struct (Hyne SaveData.h) base = 0x18FE928, anchored two independent
# ways: UFO_KILLED above == MISC2+32, and MISC1 base 0x18FE74C
# (WEAPONS_UNLOCKED-4) + MISC1(32) + LIMITB(16) + ITEMS(428) == 0x18FE928.
# module/location are what the save preview header shows ("B-Garden-
# Cafeteria" etc.); the engine refreshes them on field/worldmap transitions.
FIELD_MSD_PTR = 0x18E4778       # u32 absolute pointer to the current field's
                                # message table (.msd: u32 offsets, then FF8-text
                                # strings), heap-allocated per field load.
                                # CONFIRMED live 2026-09-10 (bcport1a): the two
                                # statics holding it are +0x18E4778 and +0x18E50C8.
FIELD_MSD_PTR = 0x18E4778       # u32 absolute pointer to the current field's
                                # message table (.msd: u32 offsets, then FF8-text
                                # strings), heap-allocated per field load.
                                # CONFIRMED live 2026-09-10 (bcport1a): the two
                                # statics holding it are +0x18E4778 and +0x18E50C8.
SAVE_MODULE = 0x18FE998         # u16 MISC2.module: 1=field, 2=worldmap, 3=battle
CURRENT_LOCATION = 0x18FE99A    # u16 MISC2.location: location-name id 0..250
                                # (Hyne Locations::fillList order; ff8/areas.py
                                # groups these into tracker map areas)

# --- AP client persistent state, embedded in the savemap ---
# Field vars 753-1023 are verified free (FF8ModdingWiki IDA + JSM scan of all
# 882 field scripts: referenced nowhere, zero in real saves) and sit inside
# the save file's checksummed span — so bytes written here persist through the
# game's own save/load. The client stores its per-save delivery state at vars
# 1000+: reloading an older save (or starting a new game) then re-grants
# exactly the items that save has not yet received, replacing the old
# "consumables lost on reload" limitation.
AP_STATE_MAGIC_OFF = 0x18FE9B8 + 1000   # u16 magic "AP" (0x4150)
AP_STATE_MAGIC = 0x4150
AP_STATE_FINGERPRINT_OFF = 0x18FE9B8 + 1002  # u32 seed+slot fingerprint
AP_STATE_APPLIED_OFF = 0x18FE9B8 + 1006      # u16 items applied to this save

# --- Savemap snapshot span: one read covers every savemap-resident offset the
# watcher consumes (GF records through the TTCARDS tail). Battle-module and
# engine-state addresses (BATTLE_ALLIES, ENCOUNTER_ID, IN_MENU, ...) sit far
# outside and stay individual reads.
SAVEMAP_BASE = 0x18FDCA8
SAVEMAP_END = 0x18FEFB0        # exclusive; past TT_WINS (0x18FEFAC + 2)
SAVEMAP_SIZE = SAVEMAP_END - SAVEMAP_BASE


class SavemapSnapshot:
    """One tick's savemap state, parsed out of a single read_bytes so every
    trigger evaluates against the same instant — no torn reads between the
    dozens of fields the watcher consults. Read-only; writes go through
    FF8Interface directly."""

    def __init__(self, buf: bytes):
        self.buf = buf
        self._item_counts: dict[int, int] | None = None
        self._draw_states: list[int] | None = None
        self._unique_cards: int | None = None
        # When the vehicle moment-window is faking GAME_MOMENT in live memory,
        # the client sets this to the TRUE moment so every story/goal/check
        # trigger evaluated against this snapshot sees the real value, never the
        # fake. None = read straight from the buffer.
        self.moment_override: int | None = None

    # -- primitives (module-relative offsets, same address space as FF8Interface) --
    def read_u8(self, offset: int) -> int:
        return self.buf[offset - SAVEMAP_BASE]

    def read_u16(self, offset: int) -> int:
        i = offset - SAVEMAP_BASE
        return int.from_bytes(self.buf[i:i + 2], "little")

    def read_u32(self, offset: int) -> int:
        i = offset - SAVEMAP_BASE
        return int.from_bytes(self.buf[i:i + 4], "little")

    def read_bytes(self, offset: int, size: int) -> bytes:
        i = offset - SAVEMAP_BASE
        return self.buf[i:i + size]

    # -- derived views --
    def game_moment(self) -> int:
        if self.moment_override is not None:
            return self.moment_override
        return self.read_u16(GAME_MOMENT)

    def gf_unlocked(self, gf_index: int) -> bool:
        return self.read_u8(GF_UNLOCK_BASE + gf_index * GF_RECORD_STRIDE) != 0

    def item_counts(self) -> dict[int, int]:
        """The whole inventory as {item id: total count}; cached, read-only."""
        if self._item_counts is None:
            raw = self.read_bytes(INVENTORY, INVENTORY_SLOTS * 2)
            counts: dict[int, int] = {}
            for slot in range(INVENTORY_SLOTS):
                iid, qty = raw[slot * 2], raw[slot * 2 + 1]
                if iid and qty:
                    counts[iid] = counts.get(iid, 0) + qty
            self._item_counts = counts
        return self._item_counts

    def count_item(self, item_id: int) -> int:
        return self.item_counts().get(item_id, 0)

    def draw_states(self) -> list[int]:
        if self._draw_states is None:
            raw = self.read_bytes(DRAW_POINTS, DRAW_POINTS_LEN)
            self._draw_states = [(b >> shift) & 0b11
                                 for b in raw for shift in (0, 2, 4, 6)]
        return self._draw_states

    def unique_cards_owned(self) -> int:
        if self._unique_cards is None:
            raw = self.read_bytes(TT_CARDS, 115)
            commons = sum(1 for b in raw[:TT_CARDS_COMMON] if b & TT_CARD_SEEN)
            rare_bytes = raw[110:115]
            rares = sum(b.bit_count() for b in rare_bytes[:4]) + (rare_bytes[4] & 0x01)
            self._unique_cards = commons + rares
        return self._unique_cards

    def char_weapon(self, char_index: int) -> int:
        return self.read_u8(CHAR_BASE + char_index * CHAR_STRIDE + CHAR_WEAPON_OFFSET)

    def gf_abilities(self, gf_index: int) -> int:
        """A GF's learned-ability bitmask as a 128-bit int (bit = ability id)."""
        return int.from_bytes(self.read_bytes(gf_abilities_addr(gf_index),
                                              GF_ABILITIES_LEN), "little")

    def gf_abilities_learned(self, gf_index: int) -> int:
        """Abilities learned beyond the GF's new-game default set (Amnesia
        Greens can push a mask below default, hence the clamp)."""
        return max(0, self.gf_abilities(gf_index).bit_count()
                   - GF_ABILITY_DEFAULT_BITS[gf_index])

    def gf_abilities_learned_total(self) -> int:
        return sum(self.gf_abilities_learned(i) for i in range(GF_COUNT))

    def magic_totals(self) -> dict[int, int]:
        """Total stock per spell id across all 8 character records. Party-
        global on purpose: the junction Switch menu moves whole magic
        inventories between characters, so a per-character ledger would
        misread a swap as a draw."""
        totals: dict[int, int] = {}
        for char in range(CHAR_COUNT):
            raw = self.read_bytes(CHAR_BASE + char * CHAR_STRIDE + CHAR_MAGIC_OFFSET,
                                  CHAR_MAGIC_SLOTS * 2)
            for slot in range(CHAR_MAGIC_SLOTS):
                sid, qty = raw[slot * 2], raw[slot * 2 + 1]
                if sid and qty:
                    totals[sid] = totals.get(sid, 0) + qty
        return totals

    def kills_total(self) -> int:
        """Enemies felled, live: the sum the exe copies into MONSTER_KILLS
        only when a field loads."""
        return sum(self.read_u16(CHAR_BASE + char * CHAR_STRIDE + CHAR_KILLS_OFFSET)
                   for char in range(CHAR_COUNT))

    def magic_by_char(self) -> list[dict[int, int]]:
        """Stock per spell id for each of the 8 character records. Only used
        to choose WHO gives back repossessed magic (the character whose stock
        rose); the cap itself stays party-global (magic_totals)."""
        out: list[dict[int, int]] = []
        for char in range(CHAR_COUNT):
            raw = self.read_bytes(CHAR_BASE + char * CHAR_STRIDE + CHAR_MAGIC_OFFSET,
                                  CHAR_MAGIC_SLOTS * 2)
            stock: dict[int, int] = {}
            for slot in range(CHAR_MAGIC_SLOTS):
                sid, qty = raw[slot * 2], raw[slot * 2 + 1]
                if sid and qty:
                    stock[sid] = stock.get(sid, 0) + qty
            out.append(stock)
        return out


class FF8Interface:
    """Thin pymem wrapper. All addresses module-relative; attach() resolves the base."""

    def __init__(self):
        self.pm = None
        self.base = 0
        # User-facing message when FF8_EN.exe was FOUND but couldn't be opened
        # (antivirus / permissions). None while absent or attached.
        self.last_attach_error: str | None = None

    @property
    def attached(self) -> bool:
        return self.pm is not None

    def attach(self) -> bool:
        import pymem
        import pymem.exception
        try:
            self.pm = pymem.Pymem(PROCESS_NAME)
            self.base = self.pm.base_address
            self.last_attach_error = None
            try:   # which install is hooked: the first thing to check in a report
                where = f", {self.pm.process_base.filename}"
            except Exception:
                where = ""
            logger.info(f"Attached to {PROCESS_NAME} (base 0x{self.base:X}{where})")
            return True
        except pymem.exception.ProcessNotFound:
            self.pm = None
            self.last_attach_error = None
            return False
        except Exception as e:
            self.pm = None
            self.last_attach_error = (
                f"Found {PROCESS_NAME} but couldn't attach ({type(e).__name__}). "
                "The game is probably running as administrator (Junction VIII "
                "often is) or antivirus is blocking memory access; running the "
                "Archipelago Launcher as administrator too is the usual fix.")
            return False

    def detach(self) -> None:
        self.pm = None
        self.base = 0

    # -- primitives --
    def read_u8(self, offset: int) -> int:
        return self.pm.read_uchar(self.base + offset)

    def read_u16(self, offset: int) -> int:
        return self.pm.read_ushort(self.base + offset)

    def read_u32(self, offset: int) -> int:
        return self.pm.read_uint(self.base + offset)

    def read_bytes(self, offset: int, size: int) -> bytes:
        return self.pm.read_bytes(self.base + offset, size)

    def write_u8(self, offset: int, value: int) -> None:
        self.pm.write_uchar(self.base + offset, value & 0xFF)

    def write_u16(self, offset: int, value: int) -> None:
        self.pm.write_ushort(self.base + offset, value & 0xFFFF)

    def write_u32(self, offset: int, value: int) -> None:
        self.pm.write_uint(self.base + offset, value & 0xFFFFFFFF)

    def write_bytes(self, offset: int, data: bytes) -> None:
        self.pm.write_bytes(self.base + offset, data, len(data))

    # absolute addresses (pointer targets), expressed through the offset
    # primitives so a fake process backed by one buffer behaves the same
    def read_abs(self, addr: int, size: int) -> bytes:
        return self.read_bytes(addr - self.base, size)

    def write_abs(self, addr: int, data: bytes) -> None:
        self.write_bytes(addr - self.base, data)

    # -- code patches --
    def patch_code(self, offset: int, expected: bytes, new: bytes) -> str:
        """Replace `expected` with `new` in the game's code. Returns "patched",
        "already" (the new bytes are there), or "mismatch" (neither: another
        exe build or a mod's hook owns the spot, so nothing is written)."""
        current = self.read_bytes(offset, len(expected))
        if current == new:
            return "already"
        if current != expected:
            return "mismatch"
        self._write_code(offset, new)
        return "patched"

    def _write_code(self, offset: int, data: bytes) -> None:
        """Write to a read-only code page: lift the protection around the
        write, then put it back."""
        import ctypes
        from pymem.ressources import kernel32
        addr = ctypes.c_void_p(self.base + offset)
        old = ctypes.c_ulong()
        if not kernel32.VirtualProtectEx(self.pm.process_handle, addr, len(data),
                                         PAGE_EXECUTE_READWRITE, ctypes.byref(old)):
            raise OSError("VirtualProtectEx refused the code page")
        try:
            self.write_bytes(offset, data)
        finally:
            kernel32.VirtualProtectEx(self.pm.process_handle, addr, len(data),
                                      old.value, ctypes.byref(ctypes.c_ulong()))

    # -- game state --
    def game_moment(self) -> int:
        return self.read_u16(GAME_MOMENT)

    def field_id(self) -> int:
        return self.read_u16(FIELD_ID)

    def location_id(self) -> int:
        return self.read_u16(CURRENT_LOCATION)

    def gil(self) -> int:
        return self.read_u32(GIL)

    def in_battle(self) -> bool:
        """True during real combat (module 3) or the victory/results phase
        (POST_BATTLE pulse — also what the self-test's fake battles write).
        POST_BATTLE alone is NOT combat: it stays 0 the whole real fight
        (confirmed live 2026-08-28)."""
        return (self.read_u16(MODULE_DISPATCH) == MODULE_BATTLE
                or self.read_u8(POST_BATTLE) != 0)

    def battle_won_phase(self) -> bool:
        """True during the victory transition and results screen (module
        100/4, observed live 2026-08-28). The fight is over and won; zeroing HP
        here cannot produce a game over, it only sends the party back to the
        field at 0 HP (the DeathLink dodge Hdot reported, 2026-09-10). The
        self-test's fake battles pulse POST_BATTLE without touching the module,
        so they never look like this phase."""
        return self.read_u16(MODULE_DISPATCH) in MODULE_BATTLE_WON

    def battle_results(self) -> bool:
        """True while the victory/results flag is up (real win: from the
        victory transition through the rewards screen; never on a wipe)."""
        return self.read_u8(POST_BATTLE) != 0

    def encounter_id(self) -> int:
        return self.read_u16(ENCOUNTER_ID)

    def is_safe(self) -> bool:
        """True when it's safe to read savemap state and write rewards: not in a
        menu/battle (the two flags the autosplitter gates on) and past the title
        screen. ENGINE_STATE is deliberately not consulted — observed value 6 while
        standing on a normal field screen (2026-08-26), so "0 = field" does not hold
        as a gate."""
        module = self.read_u16(MODULE_DISPATCH)
        return (self.read_u8(IN_MENU) == 0
                and self.read_u8(POST_BATTLE) == 0
                and module != MODULE_BATTLE
                # The title screen still holds the LAST loaded save's savemap
                # (a new seed's client credited the old seed's checks from it,
                # 2026-09-25): nothing is read or written until a game is
                # actually running.
                and module != MODULE_TITLE
                and self.game_moment() > 0)

    def snapshot(self) -> SavemapSnapshot:
        """Read the whole savemap span in one call (~4.9 KB)."""
        return SavemapSnapshot(self.read_bytes(SAVEMAP_BASE, SAVEMAP_SIZE))

    # -- GFs --
    def gf_unlocked(self, gf_index: int) -> bool:
        return self.read_u8(GF_UNLOCK_BASE + gf_index * GF_RECORD_STRIDE) != 0

    def gf_flags_all(self) -> list[bool]:
        """All 16 unlock flags in one read (re-assertion path)."""
        span = GF_RECORD_STRIDE * (GF_COUNT - 1) + 1
        raw = self.read_bytes(GF_UNLOCK_BASE, span)
        return [raw[i * GF_RECORD_STRIDE] != 0 for i in range(GF_COUNT)]

    def set_gf_unlocked(self, gf_index: int, unlocked: bool) -> None:
        # Confirmed in-game 2026-08-26: the unlock byte alone is sufficient — records
        # are pre-initialized at new game (sane level/HP, default junction abilities,
        # summonable in battle). No record template needed.
        self.write_u8(GF_UNLOCK_BASE + gf_index * GF_RECORD_STRIDE, 1 if unlocked else 0)

    # -- character junction locks (character_locks option) --
    def _char_junction_block1(self, char_index: int,
                              keep_abilities: tuple[int, ...]) -> bytes:
        """Block 1 (commands + abilities + GFs) with any equipped ability id
        in ``keep_abilities`` blanked out, so client-owned abilities (Battle
        Assist's Enc-None) neither count as junction state nor get stripped
        by a character lock."""
        base = CHAR_BASE + char_index * CHAR_STRIDE
        raw = bytearray(self.read_bytes(base + CHAR_JUNCTION_BLOCK1_OFFSET,
                                        CHAR_JUNCTION_BLOCK1_LEN))
        if keep_abilities:
            first = CHAR_ABILITIES_OFFSET - CHAR_JUNCTION_BLOCK1_OFFSET
            for i in range(first, first + CHAR_ABILITIES_LEN):
                if raw[i] in keep_abilities:
                    raw[i] = 0
        return bytes(raw)

    def char_junctions_active(self, char_index: int,
                              keep_abilities: tuple[int, ...] = ()) -> bool:
        """True if the character holds any junction state (GFs, commands,
        abilities, junctioned magic, elemental/status junctions). Equipped
        abilities listed in ``keep_abilities`` do not count."""
        base = CHAR_BASE + char_index * CHAR_STRIDE
        return (any(self._char_junction_block1(char_index, keep_abilities))
                or any(self.read_bytes(base + CHAR_JUNCTION_BLOCK2_OFFSET,
                                       CHAR_JUNCTION_BLOCK2_LEN)))

    def clear_char_junctions(self, char_index: int,
                             keep_abilities: tuple[int, ...] = ()) -> None:
        """Strip every junction from a character — the library-verified empty
        state is all zeros. Skips +0x5A/+0x5B (unknown + costume byte) and
        leaves magic stock, HP, EXP, and stats untouched; a GF freed this way
        is simply unjunctioned, never lost. Equipped abilities listed in
        ``keep_abilities`` stay in their slots."""
        base = CHAR_BASE + char_index * CHAR_STRIDE
        block1 = bytearray(CHAR_JUNCTION_BLOCK1_LEN)
        if keep_abilities:
            first = CHAR_ABILITIES_OFFSET - CHAR_JUNCTION_BLOCK1_OFFSET
            cur = self.read_bytes(base + CHAR_ABILITIES_OFFSET, CHAR_ABILITIES_LEN)
            for i, ability in enumerate(cur):
                if ability in keep_abilities:
                    block1[first + i] = ability
        self.write_bytes(base + CHAR_JUNCTION_BLOCK1_OFFSET, bytes(block1))
        self.write_bytes(base + CHAR_JUNCTION_BLOCK2_OFFSET,
                         bytes(CHAR_JUNCTION_BLOCK2_LEN))

    # -- inventory --
    def read_inventory(self) -> list[tuple[int, int]]:
        raw = self.read_bytes(INVENTORY, INVENTORY_SLOTS * 2)
        return [(raw[i * 2], raw[i * 2 + 1]) for i in range(INVENTORY_SLOTS)]

    def count_item(self, item_id: int) -> int:
        return sum(qty for iid, qty in self.read_inventory() if iid == item_id)

    def add_item(self, item_id: int, qty: int) -> bool:
        inv = self.read_inventory()
        for slot, (iid, have) in enumerate(inv):
            if iid == item_id and have > 0:
                self.write_bytes(INVENTORY + slot * 2, bytes([item_id, min(have + qty, 100)]))
                return True
        for slot, (iid, have) in enumerate(inv):
            if iid == 0 or have == 0:
                self.write_bytes(INVENTORY + slot * 2, bytes([item_id, min(qty, 100)]))
                return True
        logger.warning(f"Inventory full; could not grant item {item_id} x{qty}")
        return False

    def remove_item(self, item_id: int, qty: int = 1) -> None:
        """Remove up to qty copies (one vanilla handout), leaving other copies —
        e.g. an AP-granted duplicate — untouched."""
        for slot, (iid, have) in enumerate(self.read_inventory()):
            if iid == item_id and have > 0 and qty > 0:
                take = min(have, qty)
                left = have - take
                qty -= take
                new = bytes([item_id, left]) if left > 0 else bytes([0, 0])
                self.write_bytes(INVENTORY + slot * 2, new)

    def add_gil(self, amount: int) -> None:
        self.write_u32(GIL, min(self.gil() + amount, 99_999_999))

    # -- traps (one-shot, field-only, recoverable) --
    def take_gil(self, amount: int) -> int:
        """Remove up to `amount` gil (down to 0). Returns what was taken."""
        cur = self.gil()
        take = min(cur, amount)
        self.write_u32(GIL, cur - take)
        return take

    def ambush_party(self, hp_left: int = 1) -> int:
        """Drop every living character to hp_left HP; returns how many.
        Live 2026-09-30: the record's max-HP word reads 0 for every character
        in the running game (the game recomputes max HP and only writes it
        into the record at save time), so a `max > 0` guard made this trap a
        no-op for everyone since v0.3.0. Current HP alone decides."""
        hit = 0
        for char_index in range(CHAR_COUNT):
            rec = CHAR_BASE + char_index * CHAR_STRIDE
            cur = self.read_u16(rec + CHAR_CUR_HP_OFFSET)
            if cur > hp_left:
                self.write_u16(rec + CHAR_CUR_HP_OFFSET, hp_left)
                hit += 1
        return hit

    def leak_magic(self, qty: int) -> tuple[int, int] | None:
        """Remove up to qty of the party's most-stocked spell; (spell, taken)."""
        totals = self.snapshot().magic_totals()
        if not totals:
            return None
        sid = max(totals, key=totals.get)
        take = min(qty, totals[sid])
        self.remove_magic(sid, take)
        return sid, take

    # -- music (Jukebox trap) --
    def current_song(self, channel: int = 0) -> int:
        return self.read_u32(CURRENT_MUSIC + 4 * channel)

    def music_engine_hooked(self) -> bool:
        """True when FFNx's external-music player has replaced play_midi."""
        return self.read_u8(PLAY_MIDI) == 0xE9

    def play_song(self, song_id: int) -> bool:
        """Switch the background music to song_id by running the game's own
        sd_music_play on a remote thread. Refuses (False) unless the function
        prologue matches, so a foreign executable is never called into. The
        game's next scripted music change puts its own track back."""
        if self.read_bytes(SD_MUSIC_PLAY, len(SD_MUSIC_PLAY_PROLOGUE)) != SD_MUSIC_PLAY_PROLOGUE:
            logger.warning("play_song: sd_music_play prologue mismatch; not calling it")
            return False
        header = akao_header(song_id)
        try:
            self._remote_call(header, lambda header_addr: music_call_code(
                self.base + SD_MUSIC_PLAY, header_addr))
        except Exception as e:   # remote thread refused (antivirus, permissions)
            logger.warning(f"play_song: remote call failed ({type(e).__name__}: {e})")
            return False
        return True

    def _remote_call(self, data: bytes, code_for) -> None:
        """Allocate data + code in the process, run the code on a new thread,
        wait for it, free. code_for(data_addr) -> machine code ending in ret."""
        mem = self.pm.allocate(64)
        try:
            self.pm.write_bytes(mem, data, len(data))
            code = code_for(mem)
            self.pm.write_bytes(mem + 32, code, len(code))
            self.pm.start_thread(mem + 32)          # blocks until the stub returns
        finally:
            self.pm.free(mem)

    # -- savemap bit flags --
    def set_bits(self, offset: int, mask: int) -> None:
        self.write_u8(offset, self.read_u8(offset) | mask)

    # -- fast-travel warp (fast_travel option) --
    def on_world_map(self) -> bool:
        return self.read_u16(MODULE_DISPATCH) == MODULE_WORLDMAP

    def warp(self, x: int, y: int, z: int) -> bool:
        """Teleport the avatar to world coords (x, y, z). Only acts on the
        world map — the position is meaningless elsewhere and a field/battle
        write would corrupt state. Returns True if the write happened."""
        if not self.on_world_map():
            return False
        self.write_bytes(WORLD_POS, struct.pack("<3i", x, y, z))
        return True

    def world_pos(self) -> tuple[int, int, int]:
        return struct.unpack("<3i", self.read_bytes(WORLD_POS, 12))

    def warp_target_char(self) -> int:
        """The item menu's last target: an index into joined_chars()."""
        return self.read_u8(WARP_TARGET_CHAR)

    def joined_chars(self) -> list[int]:
        """Character record indices the menus list, in order: every
        character who has joined (exists byte set), roster order."""
        return [c for c in range(CHAR_COUNT)
                if self.read_u8(CHAR_BASE + c * CHAR_STRIDE + CHAR_EXISTS_OFFSET)]

    # -- world map vehicles (vehicle_unlocks option) --
    def avatar_riding(self) -> bool:
        """True while the world-map avatar is aboard a vehicle (not on foot)."""
        return self.read_u32(WM_AVATAR_TYPE) in WM_RIDING_TYPES

    def park_vehicle_at_char(self, pos_offset: int, flag_mask: int,
                             x_nudge: int = 300) -> tuple[int, int]:
        """Park a vehicle beside the player: copy the player's FULL position
        (int32 X and Y as low/high word pairs — the whole 12-byte record, so no
        segment/high-word is lost), shift X by x_nudge so it sits next to rather
        than on top of the player, set the availability bit, and force a valid
        heading word. Returns the (X, Y) int32 it parked at.

        MUST be called while OFF the world map (in a battle/field): on the world
        map the live vehicle object mirrors its own position back over this
        block within a frame, and the wm reload then reads the stale value; a
        write made off-map survives to the next wm load and takes effect. The
        caller is responsible for that timing."""
        rec = bytearray(self.read_bytes(WM_CHAR_POS, WM_POS_LEN))
        x = int.from_bytes(rec[0:4], "little", signed=True) + x_nudge
        struct.pack_into("<i", rec, 0, max(-2**31, min(2**31 - 1, x)))
        y = int.from_bytes(rec[4:8], "little", signed=True)
        struct.pack_into("<h", rec, 10, 1)          # heading word
        self.write_bytes(pos_offset, bytes(rec))
        self.set_bits(WM_VEHICLE_FLAGS, flag_mask)
        return x, y

    # -- magic --
    def add_magic(self, spell_id: int, qty: int) -> bool:
        """Stock spells into the party's magic inventories: existing stacks
        anywhere in the permanent roster (records 0-5, Squall..Selphie) are
        topped up (cap 100 each) before a new stack opens on the first
        character who doesn't hold the spell yet, Squall first, so a spell
        the Switch menu has moved around never splinters into a second stack.
        A second stack on one character is the last resort, once everyone
        with a free slot already holds the spell: the game only reads a
        character's first stack, so a 100 + 60 Squall read as full and
        couldn't draw the spell at a draw point (Discord 2026-10-26). The
        temporary Seifer/Edea records are touched only once the permanent six
        are completely full (the checks-only roster's 33 spell kinds can
        outgrow one character's 32 slots). Returns False if any of the stock
        found no room (all 8 characters full)."""
        raws: dict[int, bytearray] = {}
        for group in (range(CHAR_PERMANENT), range(CHAR_PERMANENT, CHAR_COUNT)):
            for phase in ("top_up", "new", "second"):
                for char_index in group:
                    base = CHAR_BASE + char_index * CHAR_STRIDE + CHAR_MAGIC_OFFSET
                    if char_index not in raws:
                        raws[char_index] = bytearray(
                            self.read_bytes(base, CHAR_MAGIC_SLOTS * 2))
                    raw = raws[char_index]
                    if phase == "new" and any(
                            raw[s * 2] == spell_id and raw[s * 2 + 1]
                            for s in range(CHAR_MAGIC_SLOTS)):
                        continue
                    for slot in range(CHAR_MAGIC_SLOTS):
                        if qty <= 0:
                            return True
                        sid, have = raw[slot * 2], raw[slot * 2 + 1]
                        if phase == "top_up":
                            if sid == spell_id and 0 < have < 100:
                                take = min(qty, 100 - have)
                                raw[slot * 2 + 1] = have + take
                                self.write_bytes(base + slot * 2,
                                                 bytes([spell_id, have + take]))
                                qty -= take
                        elif sid == 0 or have == 0:
                            take = min(qty, 100)
                            raw[slot * 2:slot * 2 + 2] = bytes([spell_id, take])
                            self.write_bytes(base + slot * 2, bytes([spell_id, take]))
                            qty -= take
                            if phase == "new":
                                break       # one stack per character
        return qty <= 0

    def remove_magic(self, spell_id: int, qty: int,
                     prefer: tuple[int, ...] = ()) -> None:
        """Remove up to qty of a spell across every character (checks-only
        enforcement), clearing a stack to (0, 0) when it empties — the same
        state the game leaves when the last junctioned copy is cast. The
        `prefer` characters (whoever just drew it) give theirs up first; the
        rest follow in record order. Without it, Squall paid for a draw made
        by a party he wasn't even in (reported 2026-09-28)."""
        order = list(dict.fromkeys(prefer)) + [c for c in range(CHAR_COUNT)
                                               if c not in prefer]
        for char_index in order:
            base = CHAR_BASE + char_index * CHAR_STRIDE + CHAR_MAGIC_OFFSET
            raw = self.read_bytes(base, CHAR_MAGIC_SLOTS * 2)
            for slot in range(CHAR_MAGIC_SLOTS):
                if qty <= 0:
                    return
                sid, have = raw[slot * 2], raw[slot * 2 + 1]
                if sid == spell_id and have > 0:
                    take = min(have, qty)
                    qty -= take
                    left = have - take
                    new = bytes([spell_id, left]) if left > 0 else bytes([0, 0])
                    self.write_bytes(base + slot * 2, new)

    def unique_cards_owned(self) -> int:
        """Number of distinct Triple Triad cards ever obtained: commons with the
        bit-7 "seen" flag plus set rare-ownership bits (33 bits over 5 bytes)."""
        raw = self.read_bytes(TT_CARDS, 115)
        commons = sum(1 for b in raw[:TT_CARDS_COMMON] if b & TT_CARD_SEEN)
        rare_bytes = raw[110:115]
        rares = sum(b.bit_count() for b in rare_bytes[:4]) + (rare_bytes[4] & 0x01)
        return commons + rares

    def char_weapon(self, char_index: int) -> int:
        return self.read_u8(CHAR_BASE + char_index * CHAR_STRIDE + CHAR_WEAPON_OFFSET)

    def gf_abilities(self, gf_index: int) -> int:
        """A GF's learned-ability bitmask as a 128-bit int (bit = ability id)."""
        return int.from_bytes(self.read_bytes(gf_abilities_addr(gf_index),
                                              GF_ABILITIES_LEN), "little")

    def gf_abilities_learned(self, gf_index: int) -> int:
        """Abilities learned beyond the GF's new-game default set (Amnesia
        Greens can push a mask below default, hence the clamp)."""
        return max(0, self.gf_abilities(gf_index).bit_count()
                   - GF_ABILITY_DEFAULT_BITS[gf_index])

    def gf_abilities_learned_total(self) -> int:
        return sum(self.gf_abilities_learned(i) for i in range(GF_COUNT))

    # -- GF ability locks (ability_locks / junction_locks / command_locks) --
    def gf_ability_masks_all(self) -> list[int]:
        """All 16 learned-ability masks in one read (lock enforcement path)."""
        raw = self.read_bytes(GF_RECORD_BASE, GF_RECORD_STRIDE * GF_COUNT)
        return [int.from_bytes(
            raw[i * GF_RECORD_STRIDE + GF_ABILITIES_OFFSET:
                i * GF_RECORD_STRIDE + GF_ABILITIES_OFFSET + GF_ABILITIES_LEN],
            "little") for i in range(GF_COUNT)]

    def write_gf_abilities(self, gf_index: int, mask: int) -> None:
        """Replace a GF's learned-ability mask. Hyne writes the same bytes to
        saves; we write live memory — the lock options' one write pattern."""
        self.write_bytes(gf_abilities_addr(gf_index),
                         mask.to_bytes(GF_ABILITIES_LEN, "little"))

    def strip_locked_char_state(self, junction_bytes: tuple[int, ...],
                                command_ids: tuple[int, ...]
                                ) -> list[tuple[int, list[int], list[int]]]:
        """Junction/command lock cleanup on the character records: zero the
        junction bytes powering a locked stat and empty any equipped command
        slot holding a locked command id. Zero is the game's own unjunctioned
        state (library-verified for the whole block). Returns one
        (character, stripped junction offsets, stripped command ids) entry
        per character touched, so the client can say what went and why.
        Runs on every record — the locks are party-wide, guests included
        (unlike character_locks)."""
        touched: list[tuple[int, list[int], list[int]]] = []
        for char_index in range(CHAR_COUNT):
            rec = CHAR_BASE + char_index * CHAR_STRIDE
            offs: list[int] = []
            cmds: list[int] = []
            for off in junction_bytes:
                if self.read_u8(rec + off):
                    self.write_u8(rec + off, 0)
                    offs.append(off)
            if command_ids:
                raw = self.read_bytes(rec + CHAR_COMMANDS_OFFSET,
                                      CHAR_COMMANDS_LEN)
                for slot, equipped in enumerate(raw):
                    if equipped in command_ids:
                        self.write_u8(rec + CHAR_COMMANDS_OFFSET + slot, 0)
                        cmds.append(equipped)
            if offs or cmds:
                touched.append((char_index, offs, cmds))
        return touched

    def equip_enc_none(self) -> list[tuple[int, int]]:
        """Battle Assist `enc`: put Enc-None into the first empty ability slot
        of every main character that does not already have it. Returns the
        (character, slot) pairs written this call, so the caller can take
        exactly those back later and leave a player-equipped Enc-None alone."""
        written = []
        for char_index in range(MAIN_CHAR_COUNT):
            rec = CHAR_BASE + char_index * CHAR_STRIDE + CHAR_ABILITIES_OFFSET
            slots = list(self.read_bytes(rec, CHAR_ABILITIES_LEN))
            if ENC_NONE_ABILITY in slots or 0 not in slots:
                continue
            slot = slots.index(0)
            self.write_u8(rec + slot, ENC_NONE_ABILITY)
            written.append((char_index, slot))
        return written

    def unequip_enc_none(self, slots: list[tuple[int, int]]) -> int:
        """Empty the ability slots equip_enc_none filled, where they still
        hold Enc-None. Returns slots cleared."""
        cleared = 0
        for char_index, slot in slots:
            addr = CHAR_BASE + char_index * CHAR_STRIDE + CHAR_ABILITIES_OFFSET + slot
            if self.read_u8(addr) == ENC_NONE_ABILITY:
                self.write_u8(addr, 0)
                cleared += 1
        return cleared

    # -- draw points --
    def read_draw_states(self) -> list[int]:
        """All 2-bit draw point states, indexed by slot (0=Full/never drawn)."""
        raw = self.read_bytes(DRAW_POINTS, DRAW_POINTS_LEN)
        return [(b >> shift) & 0b11 for b in raw for shift in (0, 2, 4, 6)]

    def draw_point_defs(self) -> bytes:
        """The exe's 256-byte draw point table (slot -> spell/flags byte).
        Static data: read once per attach."""
        return self.read_bytes(DRAW_POINT_DEFS, DRAW_POINT_DEFS_LEN)

    # -- battle party (DeathLink) --
    def ally_hps(self) -> list[tuple[int, int]]:
        """(current, max) HP per battle ally slot; max == 0 means slot empty.
        Battle-module memory — only meaningful while in_battle()."""
        out = []
        for i in range(ALLY_COUNT):
            rec = BATTLE_ALLIES + i * ALLY_STRIDE
            out.append((self.read_u16(rec + ALLY_CUR_HP), self.read_u16(rec + ALLY_MAX_HP)))
        return out

    def kill_party(self) -> None:
        """Zero every occupied ally slot's HP (DeathLink receive). VERIFY: assumed
        the battle engine notices externally-zeroed HP and runs its KO/game-over
        logic on the next tick."""
        for i in range(ALLY_COUNT):
            rec = BATTLE_ALLIES + i * ALLY_STRIDE
            if self.read_u16(rec + ALLY_MAX_HP) > 0:
                self.write_u16(rec + ALLY_CUR_HP, 0)

    # -- battle assist (ff8/assist.py) --
    def enemy_hps(self) -> list[tuple[int, int]]:
        """(current, max) HP per enemy slot; max == 0 means slot empty.
        Battle-module memory — only meaningful while in_battle()."""
        out = []
        for i in range(ENEMY_COUNT):
            rec = BATTLE_ENEMIES + i * ENEMY_STRIDE
            out.append((self.read_u32(rec + SLOT_CUR_HP), self.read_u32(rec + SLOT_MAX_HP)))
        return out

    # -- Enemy Power (enemy_power option) --
    def scale_enemy_slot(self, slot: int, pct: int) -> int | None:
        """Scale one enemy slot's HP (max and current) and its Str/Vit/Mag/
        Spr bytes to `pct`% (CT layout: level +0xB4, then the five stats).
        Returns the new max HP, or None for an empty slot. Stats never go
        below 1 unless they were 0 (a 0 Vit stays 0)."""
        rec = BATTLE_ENEMIES + slot * ENEMY_STRIDE
        max_hp = self.read_u32(rec + SLOT_MAX_HP)
        if max_hp <= 0:
            return None
        new_max = max(1, max_hp * pct // 100)
        cur = self.read_u32(rec + SLOT_CUR_HP)
        new_cur = max(1, cur * pct // 100) if cur > 0 else 0
        self.write_u32(rec + SLOT_MAX_HP, new_max)
        self.write_u32(rec + SLOT_CUR_HP, min(new_cur, new_max))
        for off in (SLOT_STR, SLOT_VIT, SLOT_MAG, SLOT_SPR):
            v = self.read_u8(rec + off)
            if v:
                self.write_u8(rec + off, max(1, v * pct // 100))
        return new_max

    def enemy_max_hps(self) -> list[int]:
        return [self.read_u32(BATTLE_ENEMIES + i * ENEMY_STRIDE + SLOT_MAX_HP)
                for i in range(ENEMY_COUNT)]

    # -- Triple Triad rules (triple_triad_rules option) --
    def enforce_tt_rules(self, clear_random: bool, set_open: bool) -> bool:
        """Rewrite the eight per-region rule bytes; True if anything changed."""
        raw = bytearray(self.read_bytes(TT_RULES, TT_RULES_REGIONS))
        new = bytearray(raw)
        for i in range(TT_RULES_REGIONS):
            if clear_random:
                new[i] &= ~TT_RULE_RANDOM & 0xFF
            if set_open:
                new[i] |= TT_RULE_OPEN
        if new != raw:
            self.write_bytes(TT_RULES, bytes(new))
            return True
        return False

    # -- AP multiplier (ap_multiplier option) --
    def gf_ap_arrays(self) -> list[bytes]:
        """Each GF's 24 per-ability AP counters (Hyne GFORCES.APs at +36)."""
        return [self.read_bytes(GF_RECORD_BASE + i * GF_RECORD_STRIDE + GF_AP_OFFSET, GF_AP_LEN)
                for i in range(GF_COUNT)]

    def write_gf_ap(self, gf_index: int, slot: int, value: int) -> None:
        self.write_u8(GF_RECORD_BASE + gf_index * GF_RECORD_STRIDE + GF_AP_OFFSET + slot,
                      min(255, max(0, value)))

    def gf_learning(self, gf_index: int) -> int:
        """Kernel id of the ability the GF is learning (0 = none)."""
        return self.read_u8(GF_RECORD_BASE + gf_index * GF_RECORD_STRIDE + GF_LEARNING_OFFSET)

    def set_gf_learning(self, gf_index: int, ability_id: int) -> None:
        self.write_u8(GF_RECORD_BASE + gf_index * GF_RECORD_STRIDE + GF_LEARNING_OFFSET,
                      ability_id)

    def oneshot_enemies(self, hp_left: int = 1) -> int:
        """Drop every living enemy to hp_left HP so the next hit that lands
        kills it; returns how many were hit. Empty and dead slots are left
        alone. Live 2026-09-15: the engine only processes an enemy death when
        damage is applied — an enemy written to 0 HP keeps acting until it is
        struck — so the assist leaves 1 HP rather than faking a kill."""
        hit = 0
        for i in range(ENEMY_COUNT):
            rec = BATTLE_ENEMIES + i * ENEMY_STRIDE
            if self.read_u32(rec + SLOT_MAX_HP) > 0 and self.read_u32(rec + SLOT_CUR_HP) > hp_left:
                self.write_u32(rec + SLOT_CUR_HP, hp_left)
                hit += 1
        return hit

    def fill_ally_atb(self) -> int:
        """Set every living ally's ATB to its max (a turn is ready at once);
        returns how many bars were topped up."""
        hit = 0
        for i in range(ALLY_COUNT):
            rec = BATTLE_ALLIES + i * ALLY_STRIDE
            if self.read_u32(rec + SLOT_MAX_HP) == 0 or self.read_u32(rec + SLOT_CUR_HP) == 0:
                continue
            atb_max = self.read_u32(rec + SLOT_ATB_MAX)
            if atb_max and self.read_u32(rec + SLOT_ATB_CUR) < atb_max:
                self.write_u32(rec + SLOT_ATB_CUR, atb_max)
                hit += 1
        return hit

    def heal_allies(self) -> int:
        """Top every living ally up to max HP; returns how many were healed.
        KO'd allies (0 HP) are never revived from outside."""
        hit = 0
        for i in range(ALLY_COUNT):
            rec = BATTLE_ALLIES + i * ALLY_STRIDE
            cur, mx = self.read_u32(rec + SLOT_CUR_HP), self.read_u32(rec + SLOT_MAX_HP)
            if 0 < cur < mx:
                self.write_u32(rec + SLOT_CUR_HP, mx)
                hit += 1
        return hit
