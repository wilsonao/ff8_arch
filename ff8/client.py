"""Archipelago client for Final Fantasy VIII (Steam 2013).

Polls FF8_EN.exe memory (~2 Hz) to detect checks, suppresses vanilla rewards, and
writes received multiworld items into the live savemap. Pattern follows the KH2 /
FF12 Open World clients; battle-victory and endgame detection follow the speedrun
autosplitter (see docs/research/ in the repo).
"""

import asyncio
import struct
import json
import os
import threading
import time
import zlib

import Utils
from BaseClasses import ItemClassification
from CommonClient import (ClientCommandProcessor, CommonContext, get_base_parser,
                          gui_enabled, handle_url_arg, logger, server_loop)
from NetUtils import ClientStatus
from Utils import user_path

from .abilities import (COMMAND_ABILITY_IDS, GF_ABILITY_AP, GF_ABILITY_NAMES,
                        GF_ABILITY_PREREQ, GF_LEARN_LISTS,
                        GF_SIGNATURE_ABILITIES, JUNCTION_LOCK_GROUPS,
                        ability_mask)
from .areas import AREA_BY_LOCATION
from .assist import (FEATURES as ASSIST_FEATURES, AssistState, apply_assist,
                     apply_enc_none, oneshot_verdict)
from .fields import DRAW_POINT_FIELDS
from .pickups import PICKUP_LINES
from .items import (BASE_ID, ITEM_TABLE, GF_ORDER, MAGICAL_LAMP_GAME_ID,
                    PROGRESSIVE_MAGIC_STAGES, SOLOMON_RING_GAME_ID)
from .locations import DRAW_POINT_TABLE, ENC_OMEGA, LOCATION_TABLE, RETIRED_LOCATIONS
from .regions import BEAT_START_MOMENT, EARLY_ENTRY_AREAS, STORY_KEY_AREAS
from . import memory
from . import text as ingame_text
from .version import WORLD_VERSION, minor as version_minor
from .memory import FF8Interface
from .warp import (WARP_BY_KEY, WARP_CRYSTAL_ITEM_ID, WARP_CRYSTAL_ITEM_NAME,
                   WARP_CRYSTAL_STOCK, WARP_DESTINATIONS)

ITEM_DATA_BY_ID = {BASE_ID + d.id_offset: d for d in ITEM_TABLE}
# GF index -> its acquisition-location id(s) (the locations that carry `gf` for
# vanilla-reward revocation). Used to revoke a credited vanilla GF continuously.
GF_ACQUISITION_LOCS: dict[int, list[int]] = {}
for _loc in LOCATION_TABLE:
    if _loc.gf is not None:
        GF_ACQUISITION_LOCS.setdefault(_loc.gf, []).append(BASE_ID + _loc.id_offset)
POLL_SECONDS = 0.5
PENDING_WARP_SECONDS = 15.0     # armed crystal warp expires if the player
                                # doesn't return to the world map in time
REHOOK_SECONDS = 5.0
INSTANCE_STALE_SECONDS = 6.0    # a lock heartbeat older than this = dead client
# AP 0.6.8 added CommonContext.reset_session_state, which core calls when the
# client connects to a different seed/slot, before it replays the previous
# session's checks and goal. 0.6.7 (minimum_ap_version) lacks it, so there the
# client runs its own copy from RoomInfo (FF8Context.on_package).
CORE_RESETS_SESSION = hasattr(CommonContext, "reset_session_state")
GOAL_OMEGA = 1                  # options.Goal.option_omega, via slot_data
GOAL_EDEA = 2                   # options.Goal.option_edea, via slot_data
# Game moment stamped right after winning the Deling City parade battle — the
# autosplitter's "Edea I" split ("After boss battle", pro == 392). The Laguna
# dream that follows holds 395, so >= 392 is only ever true post-victory.
EDEA_GOAL_MOMENT = 392
MAGIC_CHECKS_ONLY = 1           # options.MagicMode.option_checks_only, via slot_data

# vehicle_unlocks grants: grant key -> (savemap position block, availability
# bit, display name, spawn-threshold moment). The world map only spawns a
# vehicle once GAME_MOMENT clears its story threshold, so the client fakes the
# moment up to that value while on the world map (see the moment-window below).
VEHICLE_GRANTS = {
    "ragnarok": (memory.WM_RAGNAROK_POS, memory.WM_FLAG_RAGNAROK, "Ragnarok", 3150),
}
# The vehicle spawns at a world-map REBUILD (returning from a battle), which
# reads GAME_MOMENT. So the fake is applied only transiently around a battle,
# NOT continuously: through the battle itself and for a short grace after
# returning to the world map (long enough for the rebuild to run and spawn the
# vehicle), then the true moment is restored. This keeps the story moment
# HONEST during all normal world-map play — continuous faking presented a
# Disc-3 moment on a Disc-1 map indefinitely, which is suspected in a live
# crash (2026-09-09). Fields (1) read the moment in their scripts (faking there
# black-screens the field — confirmed live), and a menu open could let a save
# capture the fake, so both are excluded. The vehicle object, once spawned,
# PERSISTS after the moment is restored (proven live: boarded at the true
# moment), so the ~3 s window is only needed to spawn it, not to keep it.
MOMENT_BATTLE_MODULES = frozenset({3, 4, 5, 100})  # battle / results / victory
MOMENT_GRACE_SECONDS = 3.0      # keep faking this long after a battle so the
                                # world-map rebuild sees it, then restore
VEHICLE_FAKE_MARGIN = 17        # fake to threshold+margin so it clears cleanly
# Story stretches that own a vehicle (moments from ff8-memory storyId.md):
# the client neither fakes, seeds, nor withholds that vehicle while the TRUE
# moment is inside one of these [start, end) ranges, so a scripted flight or
# crash plays out exactly as vanilla. A vehicle you own is otherwise kept
# available for the whole game (2026-09-09 requirement).
#   ragnarok: 2544-3150 the space sequence (no world map; the story spawns the
#             ship itself at 3150); 3790-4005 the Lunatic Pandora attack
#             through the Disc 4 opening.
# The first range is not a flight but the opening of the game: until the
# party walks out of the Garden as SeeDs for the Timber mission (moment 205,
# the state the early ship was live-tested in, 2026-09-09) the story keeps
# the world map on rails: the Fire Cavern trip, the Dollet exam, the walk
# back for the results. A ship boarded right after the exam left the avatar
# invisible and the Garden gate answering "You can't go out in these
# conditions" (Discord 2026-11). The world's logic starts every ship edge
# at the Timber beat to match (regions.SHIP_EARLIEST_BEAT).
RAGNAROK_EARLIEST_MOMENT = 205
VEHICLE_BLACKOUTS: dict[str, tuple[tuple[int, int], ...]] = {
    "ragnarok": ((0, RAGNAROK_EARLIEST_MOMENT), (2544, 3150), (3790, 4005)),
}


def vehicle_blacked_out(key: str, moment: int) -> bool:
    return any(lo <= moment < hi for lo, hi in VEHICLE_BLACKOUTS.get(key, ()))

# spell id -> display name, for checks-only enforcement logs ("Firaga", not
# "spell 3"); derived from the magic items' grant payloads (the spell stocks
# cover every spell but Apocalypse).
SPELL_NAMES = {d.grant[1]: d.name.rsplit(" x", 1)[0]
               for d in ITEM_TABLE if d.grant[0] == "magic"}
SPELL_NAMES.update({d.grant[1]: d.name.removesuffix(" Stock")
                    for d in ITEM_TABLE if d.grant[0] == "stock"})

# Progressive families: stage spell id -> (family item name, stage index),
# and the family items' AP ids.
PROGRESSIVE_STAGE_OF = {sid: (name, i)
                        for name, stages in PROGRESSIVE_MAGIC_STAGES.items()
                        for i, (sid, _qty) in enumerate(stages)}
PROGRESSIVE_ITEM_IDS = {d.name: BASE_ID + d.id_offset
                        for d in ITEM_TABLE if d.grant[0] == "prog_magic"}

# game item id -> the location its use/consumption feeds. Once that check is
# sent, the item was spent on purpose and must not be re-asserted.
KEY_ITEM_GATES = {
    MAGICAL_LAMP_GAME_ID: BASE_ID + 5,    # "Magical Lamp: Diablos"
    SOLOMON_RING_GAME_ID: BASE_ID + 11,   # "Solomon Ring: Doomtrain"
}
# game item id -> the locations that take the vanilla copy of it away the
# moment it is handed over ("Cid's Parting Gift", "Tears Point: Fallen Relic")
ITEM_HANDOUT_LOCS: dict[int, list[int]] = {}
for _loc in LOCATION_TABLE:
    for _kind, _value in _loc.triggers:
        if _kind == "item":
            ITEM_HANDOUT_LOCS.setdefault(_value, []).append(BASE_ID + _loc.id_offset)


def unlock_summary(ctx: "FF8Context", moment: int) -> list[str]:
    """One line per lock option this slot plays with: what is open and what is
    still locked. Shared by /ff8 and the client window's FF8 tab. Reads the
    live game (vehicle flags), so the caller handles a failed read."""
    lines = []
    if ctx.slot_data.get("character_locks"):
        names = [memory.CHAR_NAMES[i]
                 for i in sorted(unlocked_char_indices(ctx))]
        lines.append("Character locks on — junction rights: "
                     + ", ".join(["Squall"] + names))
    if ctx.slot_data.get("junction_locks"):
        have = received_junction_primaries(ctx)
        missing = [GF_ABILITY_NAMES[p] for p in JUNCTION_LOCK_GROUPS
                   if p not in have]
        lines.append("Junction locks — still locked: "
                     + (", ".join(missing) if missing else "none"))
    if ctx.slot_data.get("command_locks"):
        have = received_command_ids(ctx)
        missing = [name for name, cid in COMMAND_ABILITY_IDS.items()
                   if cid not in have]
        lines.append("Command locks — still locked: "
                     + (", ".join(missing) if missing else "none"))
    if ctx.slot_data.get("ability_locks"):
        unlocked = sum(mask.bit_count() for mask in
                       permitted_signature_bits(ctx).values())
        total = sum(map(len, GF_SIGNATURE_ABILITIES.values()))
        lines.append(f"GF ability locks — {unlocked}/{total} signature "
                     "abilities unlocked")
    if ctx.slot_data.get("vehicle_unlocks"):
        owned = received_vehicle_keys(ctx)
        flags = ctx.ff8.read_u8(memory.WM_VEHICLE_FLAGS)
        parts = []
        for key, (_pos, flag, name, threshold) in VEHICLE_GRANTS.items():
            state = ("owned" if key in owned
                     else "withheld" if vehicle_gates_active(ctx) and moment >= threshold
                     else "not owned")
            if key == "ragnarok" and moment < RAGNAROK_EARLIEST_MOMENT:
                state += ", held until the Timber mission"
            elif vehicle_blacked_out(key, moment):
                state += ", story blackout"
            parts.append(f"{name}: {state}, "
                         f"{'boardable' if flags & flag else 'absent'}")
        lines.append("Vehicles — " + "; ".join(parts))
    table = story_key_table(ctx)
    if table:
        owned = received_story_keys(ctx)
        shut = doors_to_shut(ctx)
        mode = {STORY_KEYS_AREAS: "areas", STORY_KEYS_STORY: "story"}.get(
            ctx.slot_data.get("story_keys"), "?")
        lines.append(f"Story keys ({mode}) — {len(owned)}/{len(table)} keys; "
                     "doors shut: "
                     + (", ".join(sorted(shut)) if shut else "none"))
    return lines


def option_summary(ctx: "FF8Context") -> str | None:
    """The client-enforced difficulty options this seed was generated with, so
    a player can check what they actually set ("I believe I have it set to
    2x", 2026-10-07). None for a seed older than those options."""
    if "ap_multiplier" not in ctx.slot_data:
        return None
    mult = ctx.slot_data.get("ap_multiplier") or 1
    rules = {TT_RULES_NO_RANDOM: "no Random",
             TT_RULES_OPEN_NO_RANDOM: "Open, no Random"}.get(
        ctx.slot_data.get("triple_triad_rules"), "vanilla")
    return (f"AP multiplier x{mult}"
            + (" (added after each battle; the results screen shows the normal amount)"
               if mult > 1 else "")
            + f" · Enemy Power {ctx.slot_data.get('enemy_power') or 100}%"
            + f" · Triple Triad rules: {rules}")


class FF8CommandProcessor(ClientCommandProcessor):
    def _cmd_ff8(self):
        """Show FF8 game connection status."""
        ctx = self.ctx
        if ctx.ff8.attached:
            try:
                moment = moment_true(ctx)
                faked = " (vehicle window active)" if ctx.moment_faked else ""
                self.output(f"Attached. game_moment={moment}{faked} "
                            f"field={ctx.ff8.field_id()} gil={ctx.ff8.gil()} "
                            f"safe={ctx.ff8.is_safe()} in_battle={ctx.ff8.in_battle()} "
                            f"encounter={ctx.ff8.encounter_id()}")
                in_save = read_save_state(ctx)
                save_desc = "no AP header yet" if in_save is None else str(in_save)
                self.output(f"Items in this save: {save_desc}/{len(ctx.items_received)} "
                            f"(session high-water {ctx.applied_item_count}) · "
                            f"checks sent: {len(ctx.checked_locations)} · "
                            f"last_encounter={ctx.last_encounter} · "
                            f"DeathLink {'on' if 'DeathLink' in ctx.tags else 'off'}"
                            f"{' (death pending)' if ctx.pending_deathlink else ''} · "
                            f"magic {'checks_only' if magic_checks_only(ctx) else 'vanilla'} · "
                            f"assist {ctx.assist.describe()}")
                for line in unlock_summary(ctx, moment):
                    self.output(line)
                options = option_summary(ctx)
                if options:
                    self.output(options)
                if ctx.story_hold:
                    frm, to = ctx.story_hold
                    self.output(f"Story jump held: moment {frm} -> {to}. Story checks "
                                f"past {frm} wait until you reload an earlier save "
                                "or run /ff8keepstory.")
            except Exception as e:
                self.output(f"Attached, but reads are failing ({type(e).__name__}). If "
                            "the game was closed or restarted, the client finds it "
                            "again within a few seconds: run /ff8 once more.")
        else:
            self.output("Not attached to FF8_EN.exe. Is the game running?")

    def _cmd_ff8verify(self):
        """Dump the raw VERIFY-offset values (research aid, one savemap snapshot)."""
        ctx = self.ctx
        if not ctx.ff8.attached:
            self.output("Not attached to FF8_EN.exe. Is the game running?")
            return
        try:
            snap = ctx.ff8.snapshot()
        except Exception:
            self.output("Attached, but reads are failing (game closed?).")
            return
        rare = snap.read_bytes(memory.CARDS_RARE, 5)
        defs = ctx.draw_point_defs
        dp = ("unread" if defs is None else "vanilla"
              if defs == memory.DRAW_POINT_DEFS_VANILLA else "MODIFIED")
        self.output(f"[verify] draw_point_defs={dp} "
                    f"kernel_modded={sorted(ctx.kernel_text.modded) if ctx.kernel_text else '?'}")
        self.output(f"[verify] tt_wins={snap.read_u16(memory.TT_WINS)} "
                    f"dream=0x{snap.read_u8(memory.DREAM_FLAGS):02X} "
                    f"tonberry_king={snap.read_u32(memory.TONBERRY_KING_FLAG)} "
                    f"blue_magic=0x{snap.read_u16(memory.QUISTIS_LIMITS):04X} "
                    f"angelo=0x{snap.read_u8(memory.ANGELO_KNOWN):02X} "
                    f"angelo_done=0x{snap.read_u8(memory.ANGELO_COMPLETED):02X} "
                    f"timber_maniacs=0x{snap.read_u16(memory.TIMBER_MANIACS):04X} "
                    f"cc=0x{snap.read_u8(memory.CC_GROUP_FLAGS):02X} "
                    f"rare_cards={rare.hex()}")
        weapons = [snap.char_weapon(i) for i in range(6)]
        self.output(f"[verify] battles_won={snap.read_u32(memory.BATTLES_WON)} "
                    f"seed_tests={snap.read_u8(memory.SEED_TEST_LEVEL)} "
                    f"unique_cards={snap.unique_cards_owned()} "
                    f"seals=0x{snap.read_u8(memory.SEAL_FLAGS):02X} "
                    f"weapons={weapons} "
                    f"weapons_made=0x{snap.read_u32(memory.WEAPONS_UNLOCKED):08X}")
        self.output(f"[verify] cc2=0x{snap.read_u8(memory.CC_DIALOGS2):02X} "
                    f"queen={snap.read_u8(memory.QUEEN_QUEST)} "
                    f"pupu=0x{snap.read_u8(memory.PUPU_QUEST):02X} "
                    f"ufo_killed={snap.read_u32(memory.UFO_KILLED) & 1} "
                    f"obel={snap.read_bytes(memory.VAR_BLOCK + 1398, 8).hex()} "
                    f"choco={snap.read_bytes(memory.VAR_BLOCK + 616, 7).hex()}")
        magic_drawn = sum(b.bit_count() for b in
                          snap.read_bytes(memory.MAGIC_DRAWN, memory.MAGIC_DRAWN_LEN))
        scanned = sum(b.bit_count() for b in
                      snap.read_bytes(memory.ENEMIES_SCANNED, memory.ENEMIES_SCANNED_LEN))
        squall_exp = snap.read_u32(memory.SQUALL_EXP)
        self.output(f"[verify] zell=0x{snap.read_u16(memory.ZELL_DUELS):04X} "
                    f"squall_lv={min(100, squall_exp // 1000 + 1)} (exp={squall_exp}) "
                    f"magic_drawn={magic_drawn} scanned={scanned} "
                    f"escaped={snap.read_u16(memory.BATTLES_ESCAPED)} "
                    f"steps={snap.read_u32(memory.STEPS)} "
                    f"monster_kills={snap.read_u32(memory.MONSTER_KILLS)} "
                    f"tonberries={snap.read_u32(memory.TONBERRY_KILLS)} "
                    f"seed_exp={snap.read_u16(memory.SEED_EXP)}")
        lvl_sets = [sum(1 for i in range(11)
                        if snap.read_u8(memory.TT_CARDS + lvl * 11 + i)
                        & memory.TT_CARD_SEEN)
                    for lvl in range(7)]
        self.output(f"[verify] tt_rules={snap.read_bytes(memory.TT_RULES, 8).hex()} "
                    f"(virgin 01020c0e8890dfc0) "
                    f"bgu_wins={snap.read_u8(memory.BGU_WINS)} "
                    f"level_sets={'/'.join(str(n) for n in lvl_sets)}")
        learned = [snap.gf_abilities_learned(i) for i in range(memory.GF_COUNT)]
        self.output(f"[verify] gf_abilities_beyond_default={learned} "
                    f"total={sum(learned)} "
                    f"quezacotl_mask={snap.gf_abilities(0):032x}")

    def _cmd_ff8magic(self):
        """Show the checks-only magic ledger: current stock vs. granted cap
        per spell."""
        ctx = self.ctx
        if not magic_checks_only(ctx):
            self.output("Magic mode is vanilla for this slot; no ledger.")
            return
        if not ctx.ff8.attached:
            self.output("Not attached to FF8_EN.exe. Is the game running?")
            return
        if ctx.magic_expected is None:
            self.output("Ledger not baselined yet (needs one safe field tick).")
            return
        try:
            totals = ctx.ff8.snapshot().magic_totals()
        except Exception:
            self.output("Attached, but reads are failing (game closed?).")
            return
        sids = sorted(set(ctx.magic_expected) | set(totals))
        lines = [f"{SPELL_NAMES.get(sid, f'spell {sid}')} "
                 f"{totals.get(sid, 0)}/{ctx.magic_expected.get(sid, 0)}"
                 for sid in sids]
        self.output("Stock/cap: " + (", ".join(lines) if lines
                                     else "nothing stocked or granted yet"))
        if ctx.slot_data.get("progressive_magic"):
            counts: dict[str, int] = {}
            for net_item in ctx.items_received:
                data = ITEM_DATA_BY_ID.get(net_item.item)
                if data and data.grant[0] == "prog_magic":
                    counts[data.name] = counts.get(data.name, 0) + 1
            self.output("Progressive stages: " + ", ".join(
                f"{name.removeprefix('Progressive ')} "
                f"{min(counts.get(name, 0), len(stages))}/{len(stages)}"
                for name, stages in PROGRESSIVE_MAGIC_STAGES.items()))

    def _cmd_ff8assist(self, *words: str):
        """Battle Assist (off by default; never touches logic or the save).
        Usage: /ff8assist [on|off] or /ff8assist oneshot|atb|hp|enc [on|off].
        oneshot = One Shot mode: random encounters die to the first hit
        (bosses and scripted fights are always fought for real), atb = ATB
        always full, hp = HP kept full, enc = no random encounters (Enc-None
        kept equipped)."""
        ctx = self.ctx
        state = ctx.assist
        args = [w.lower() for w in words]
        if args:
            if args[0] in ("on", "off") and len(args) == 1:
                for f in ASSIST_FEATURES:
                    setattr(state, f, args[0] == "on")
            elif args[0] in ASSIST_FEATURES and len(args) <= 2:
                if len(args) == 2 and args[1] not in ("on", "off"):
                    self.output("Usage: /ff8assist [on|off] or "
                                "/ff8assist oneshot|atb|hp|enc [on|off]")
                    return
                value = (args[1] == "on") if len(args) == 2 else not getattr(state, args[0])
                setattr(state, args[0], value)
            else:
                self.output("Usage: /ff8assist [on|off] or "
                            "/ff8assist oneshot|atb|hp|enc [on|off]")
                return
        self.output(f"Battle Assist: {state.describe()} — "
                    f"oneshot {'on' if state.oneshot else 'off'} (random encounters "
                    f"die to one hit), atb {'on' if state.atb else 'off'} (ATB always "
                    f"full), hp {'on' if state.hp else 'off'} (HP kept full), "
                    f"enc {'on' if state.enc else 'off'} (no random encounters); "
                    f"{state.oneshots} fights one-shot this session.")
        if state.enc:
            self.output("Enc-None sits in an ability slot while enc is on and "
                        "is taken back out when you turn it off; a pending "
                        "DeathLink lifts it until the death lands.")
        if state.oneshot:
            self.output("Bosses and scripted fights are always fought for real. "
                        "Turn oneshot off before a fight you want to Draw or "
                        "Card in, and note DeathLink deaths take priority.")
        if ctx.ff8.attached and ctx.battle_active:
            enc = ctx.last_encounter
            verdict = oneshot_verdict(enc)
            self.output(f"Current fight: encounter {enc} — "
                        + ("random, one-shot eligible" if verdict is None
                           else verdict))

    def _cmd_deathlink(self):
        """Toggle DeathLink on/off for this session."""
        ctx = self.ctx
        enable = "DeathLink" not in ctx.tags
        Utils.async_start(ctx.update_death_link(enable))
        self.output(f"DeathLink {'enabled' if enable else 'disabled'}.")

    def _cmd_ff8adopt(self):
        """Adopt the currently loaded save into this campaign (answers the
        HOLDING warning): send its held bulk catch-up checks, or claim a save
        stamped by another seed (its old header is discarded)."""
        ctx = self.ctx
        if not ctx.save_frozen:
            self.output("Nothing is held right now — the loaded save is "
                        "already tracking normally.")
            return
        ctx.adopt_confirmed = True
        self.output("Adopt armed: the next tick accepts the loaded save.")

    def _cmd_ff8keepstory(self):
        """Accept a story jump the client held (see the "Story jumped" warning):
        send the held story checks and keep playing from here. Reloading a
        save from before the jump is usually the better fix."""
        ctx = self.ctx
        if not ctx.story_hold:
            self.output("No story jump is held right now.")
            return
        ctx.story_hold_accept = True
        self.output("Accepted: the held story checks go out on the next tick.")

    def _cmd_ff8moment(self, value: str = ""):
        """Show the story moment (true vs. live) — or, with a number, write it.
        Repair tool for a save that captured a vehicle spawn window's temporary
        value (e.g. 3167 on Disc 1/2): note the moment from a healthy save at
        the same point, load the bad save on a field or the world map, run
        /ff8moment <that number>, then save."""
        ctx = self.ctx
        if not ctx.ff8.attached:
            self.output("FF8 is not attached.")
            return
        live = ctx.ff8.game_moment()
        true = moment_true(ctx)
        if not value:
            state = f"faked to {live} for a vehicle spawn" if ctx.moment_faked else "live"
            self.output(f"Story moment: {true} ({state}); furthest this slot has "
                        f"reached: {ctx.max_moment}.")
            return
        try:
            new = int(value)
        except ValueError:
            self.output("Usage: /ff8moment [number]")
            return
        if not 0 <= new <= 0xFFFF:
            self.output("The moment is a 16-bit value (0-65535).")
            return
        if ctx.moment_faked or not ctx.ff8.is_safe():
            self.output("Not now: stand still on a field or the world map with "
                        "no menu open and no battle, then try again.")
            return
        ctx.ff8.write_u16(memory.GAME_MOMENT, new)
        ctx.max_moment = min(ctx.max_moment, new) if new < true else ctx.max_moment
        ctx.save_sidecar()
        self.output(f"Story moment written: {true} -> {new}. Save the game to keep it.")

    def _cmd_ff8missed(self):
        """Diagnose unchecked locations: list any whose state-based condition
        already reads satisfied (they should fire within a tick — if they
        persist here, something is wrong)."""
        ctx = self.ctx
        if not ctx.ff8.attached:
            self.output("Not attached to FF8_EN.exe.")
            return
        try:
            snap = ctx.ff8.snapshot()
        except Exception:
            self.output("Reads are failing (game closed?).")
            return
        if not (ctx.sweeps_off and ctx.sweep_clean):
            # Spells the multiworld handed over are not "drawn" yet, whatever
            # the game's battle sweep wrote since the last safe tick: judge
            # the list the way the watcher will (it listed First Draw and
            # Magic Collection checks that could not send, Discord 2026-11).
            buf = bytearray(snap.buf)
            for spell in ctx.magic_pending:
                pos = memory.MAGIC_DRAWN + (spell - 1) // 8 - memory.SAVEMAP_BASE
                buf[pos] &= ~(1 << ((spell - 1) % 8)) & 0xFF
            snap.buf = bytes(buf)
        satisfied, pending_state, pending_edge = [], 0, 0
        for loc in LOCATION_TABLE:
            loc_id = BASE_ID + loc.id_offset
            if loc_id not in ctx.missing_locations or loc_id in ctx.locations_checked:
                continue
            state_triggers = [(k, v) for k, v in loc.triggers if k in STATE_TRIGGER_KINDS]
            if not state_triggers:
                pending_edge += 1
                continue
            if any(trigger_satisfied(ctx, k, v, snap, [], {})
                   for k, v in state_triggers):
                satisfied.append(loc.name)
            else:
                pending_state += 1
        self.output(f"Unchecked: {pending_state} state-based not yet met, "
                    f"{pending_edge} edge-based (fire only while watching), "
                    f"{len(satisfied)} satisfied-but-unsent.")
        for name in satisfied[:20]:
            self.output(f"  SATISFIED but unsent: {name}")
        if len(satisfied) > 20:
            self.output(f"  ... and {len(satisfied) - 20} more")
        if satisfied:
            self.output("These should send within a second on a field screen; "
                        "if they persist, use /ff8check or report a bug.")

    def _cmd_ff8check(self, *location_words: str):
        """Manually send a check by (partial) location name — a rescue for an
        edge-based check the client provably missed (e.g. a boss killed while
        the client was disconnected). Usage: /ff8check <name>"""
        ctx = self.ctx
        query = " ".join(location_words).strip().lower()
        if not query:
            self.output("Usage: /ff8check <location name (or unique part of it)>")
            return
        missing = [loc for loc in LOCATION_TABLE
                   if BASE_ID + loc.id_offset in ctx.missing_locations]
        matches = [loc for loc in missing if loc.name.lower() == query]
        if not matches:
            matches = [loc for loc in missing if query in loc.name.lower()]
        if not matches:
            self.output(f"No unchecked location matches '{query}'.")
            return
        if len(matches) > 1:
            self.output(f"Ambiguous ({len(matches)} matches): "
                        + "; ".join(loc.name for loc in matches[:6]))
            return
        loc = matches[0]
        Utils.async_start(ctx.check_locations([BASE_ID + loc.id_offset]))
        self.output(f"Manually sent: {loc.name}")

    def _cmd_ff8warp(self, *dest_words: str):
        """Fast-travel to an unlocked destination (fast_travel option). With no
        argument, lists your unlocked destinations. Usage: /ff8warp <place>"""
        ctx = self.ctx
        if not ctx.slot_data.get("fast_travel") and not story_key_table(ctx):
            self.output("Fast Travel is off for this slot.")
            return
        unlocked = received_warp_keys(ctx)
        if not unlocked:
            self.output("No warp destinations unlocked yet — find some "
                        "\"Warp: <place>\" or \"Key: <area>\" items.")
            return
        avail = [WARP_BY_KEY[k] for k in
                 (d.key for d in WARP_DESTINATIONS) if k in unlocked]
        if not dest_words:
            self.output(f"In game: use a {WARP_CRYSTAL_ITEM_NAME} on a party "
                        "member (world map) to warp to their destination:")
            for i, d in enumerate(avail):
                who = (memory.CHAR_NAMES[i] if i < len(memory.CHAR_NAMES)
                       else f"slot {i}")
                note = "" if not ctx.ff8.attached or warp_open(ctx, d) else \
                    f"  (opens with the {d.region} chapter)"
                self.output(f"  {who} -> {d.name}{note}")
            self.output("Or here: /ff8warp <place> (partial name ok)")
            return
        if not ctx.ff8.attached:
            self.output("Not attached to FF8_EN.exe. Is the game running?")
            return
        query = " ".join(dest_words).lower().replace(" ", "")
        matches = [d for d in avail if d.key == query]
        if not matches:
            matches = [d for d in avail if query in d.key
                       or query in d.name.lower().replace(" ", "")]
        if not matches:
            self.output(f"No unlocked destination matches '{query}'. "
                        "Unlocked: " + ", ".join(d.name for d in avail))
            return
        if len(matches) > 1:
            self.output(f"Ambiguous ({len(matches)}): "
                        + ", ".join(d.name for d in matches))
            return
        dest = matches[0]
        try:
            if not warp_open(ctx, dest):
                self.output(f"{dest.name} isn't open yet — the story reaches it "
                            f"in the {dest.region} chapter (its interiors assume "
                            "that story state).")
                return
            if not ctx.ff8.on_world_map():
                self.output("You can only warp from the world map.")
                return
            if not ctx.ff8.is_safe():
                self.output("Not safe to warp right now (menu/battle). "
                            "Try again on the field.")
                return
            if warp_player(ctx, dest):
                self.output(f"Warped to {dest.name}.")
            else:
                self.output("Warp failed (not on the world map).")
        except Exception:
            self.output("Attached, but the write failed (game closed?).")


class FF8Context(CommonContext):
    command_processor = FF8CommandProcessor
    game = "Final Fantasy VIII"
    items_handling = 0b111
    want_slot_data = True

    def __init__(self, server_address, password):
        super().__init__(server_address, password)
        self.ff8 = FF8Interface()
        self.slot_data: dict = {}
        self.save_fingerprint = 0       # crc32(seed:slot); set on Connected
        # Fingerprint pre-0.8.0 clients stamped: crc32("None:<slot>") because
        # CommonContext.seed_name is never set for patchless clients, so every
        # seed with the same slot name shared one fingerprint (a new seed then
        # accepted the OLD seed's save still loaded in memory and credited its
        # checks — Discord report 2026-09-25). Saves carrying the legacy value
        # are still ours; the header is re-stamped with the seed-keyed value
        # the next time items are delivered.
        self.legacy_fingerprint = 0
        self.applied_item_count = 0     # sidecar high-water mark of granted items
        self.ap_set_gf_flags: set[int] = set()  # GF flags we wrote (vs. vanilla writes)
        self.prev_gf_flags: list[bool] | None = None
        self.ap_set_dream_bits = 0      # cameo-GF bits we wrote (vs. vanilla)
        self.prev_dream_flags = 0
        self.prev_item_counts: dict[int, int] = {}
        # card wins and field on the last vetted tick ("cc_win" triggers)
        self.prev_tt_wins: int | None = None
        self.prev_tt_field: int | None = None
        self.prev_warp_crystal: int | None = None  # fast_travel: crystal count baseline
        # fast_travel: what the unsafe gap before this safe tick held (see
        # track_warp_window). A crystal drop is a warp request only when a menu
        # was opened from the world map, no battle ran and no gil came in.
        self.warp_prev_module: int | None = None
        self.warp_gap_map_menu = False
        self.warp_gap_battle = False
        self.warp_gap_gil: int | None = None
        self.warp_mapping_logged: tuple = ()       # last mapping announced
        self.pending_warp = None                   # (WarpDest, deadline): armed by a
                                                   # crystal spend, fires on the next
                                                   # safe world-map tick
        self.vehicle_follow = False                # a warp left the ship behind:
                                                   # seed_vehicles parks it beside you
        # Story keys: the set of areas whose doors are currently shut in the
        # resident entrance script (None = nothing applied on this world-map
        # visit), doors whose bytes did not match the expected data (log-once),
        # and the per-door "Locked:" message rate limit.
        self.doors_applied: set[str] | None = None
        self.early_applied: set[str] | None = None
        self.doors_mismatch_logged: set[str] = set()
        self.doors_retry = 0            # ticks in a row a door word read wrong
        self.door_message_until: dict[str, float] = {}
        # (offset, vanilla, locked) words of every door that should be shut,
        # for the door_guard thread; () = guard idle
        self.door_guard_words: tuple[tuple[int, int, int], ...] = ()
        self.sent_moment: int | None = None   # story moment published for the tracker
        self.goal_sent = False
        self.max_moment = 0             # highest game moment ever seen (sidecar)
        # Story-jump guard (check_story_jump): the true moment on the last
        # vetted tick of the save now loaded (None = fresh baseline: attach,
        # title screen, new connection), and a held jump (from, to) — sidecar,
        # so a restart can't wave it through as offline catch-up.
        self.story_prev_moment: int | None = None
        self.load_clock: tuple[int, float] | None = None   # (play time, monotonic): track_save_load
        self.load_suspect: tuple[int, float] | None = None  # the clock before a suspected load
        # save signature (_save_signature) that goes with load_clock, the one
        # from before the suspicion, and non-menu ticks seen since it began
        self.load_sig: tuple[int, int, int, int] | None = None
        self.load_suspect_sig: tuple[int, int, int, int] | None = None
        self.load_settle = 0
        self.story_hold: tuple[int, int] | None = None
        self.story_hold_accept = False
        self._sidecar_loaded = False
        # Vehicle moment-window (vehicle_unlocks): while a granted vehicle's
        # spawn threshold is faked into GAME_MOMENT so the world map spawns it
        # early, `moment_faked` is True and `true_moment` holds the REAL
        # savemap moment. Every story/goal/check reader consults true_moment (or
        # snapshot.moment_override) so the fake is invisible to them. A fast
        # safety loop restores the true value the instant the state stops being
        # fake-safe (a menu opens, a field/title loads, the player boards).
        self.true_moment: int | None = None
        self.moment_faked = False
        self._moment_fake_value: int | None = None
        self._moment_grace_until = 0.0   # monotonic deadline: keep faking on the
                                         # world map this long after a battle
        self._moment_battle_origin: int | None = None  # module the current
                                         # battle was entered from (fake only
                                         # world-map battles: a field battle
                                         # returns to field scripts)
        # (true, fake) recorded in the sidecar while a fake is live. If the
        # client dies, loses the process, or disconnects mid-fake, the fake
        # stays in the game's memory and can be saved. On the next tick that
        # sees the fake value with no fake active, the true value is written
        # back (a player's save reached Disc 2 carrying 3167 — 2026-09-23).
        self.fake_record: tuple[int, int] | None = None
        # First Draw / magic-collection attribution (resolve_pending_draws):
        # spells the multiworld granted whose drawn-once bit was still clear.
        # The game's battle sweep sets that bit for any stocked spell, ours
        # included (players saw "First Draw: Triple" after RECEIVING Triple
        # and fighting once), so while a spell is pending its bit is cleared
        # until a draw point or a stock rise shows a real draw. The previous
        # safe tick's stock, draw-point states and dream flag are the baseline.
        self.magic_pending: set[int] = set()
        # the game's battle sweeps are patched out (apply_code_patches), and
        # the bits they left behind have been cleared once since the attach
        self.sweeps_off = False
        self.sweep_clean = False
        self.magic_prev_totals: dict[int, int] | None = None
        self.draw_states_prev: list[int] | None = None
        self.magic_prev_dream: bool | None = None
        # Phase 4 options (client-enforced, from slot_data)
        self.tt_rules_logged = False
        self.enemy_power_written: dict[int, int] = {}   # enemy slot -> max HP we wrote
        self.enemy_power_logged = False
        self.gf_ap_prev: list[bytes] | None = None
        self.gf_mask_prev: list[int] | None = None
        # Magical Lamp window: Diablos hidden while the menu is open (see
        # maintain_lamp_window)
        self.lamp_window = False
        self.lamp_window_logged = False
        # GF Cactuar set aside on Cactuar Island (maintain_cactuar_window)
        self.cactuar_window = False
        self.cactuar_window_logged = False
        self.key_items_dropped: set[int] = set()    # drop_spent_key_item log-once
        # Seed name the server reports in RoomInfo, captured ourselves: core's
        # CommonContext.server_seed_name only exists in AP 0.6.8+, and this
        # world supports 0.6.7 (minimum_ap_version), where reading it crashes.
        self.ff8_server_seed_name: str | None = None
        # (seed name, slot name) of the last Connected session: on 0.6.7 a
        # RoomInfo for a different one runs reset_session_state ourselves.
        self.ff8_session_identity: tuple[str | None, str | None] | None = None
        self.session_switched = False   # set by reset_session_state, read on Connected
        # True once this connection's ReceivedItems sync has landed. Lock
        # enforcement (ability/junction/command) waits for it: revoking with a
        # stale-empty items_received would strip abilities the player has
        # legitimately unlocked — and an F1 revocation costs a relearn, so it
        # must never fire on a race. (junction_locks guarantees a precollected
        # item, so a fresh campaign syncs immediately.)
        self.items_synced = False
        # Single-instance guard: only one client may write the one FF8 process
        # at a time. Two writers keep independent magic-cap ledgers and fight
        # over every write (observed live 2026-09-03: one grants a spell, the
        # other repossesses it). A client that finds another's fresh heartbeat
        # stands down until it goes stale.
        self.owns_instance_lock = False
        self.stood_down_logged = False
        # Foreign-save guards (2026-08-31): freeze reason (None = tracking
        # normally), the last logged reason (log-once), and the one-shot
        # /ff8adopt confirmation that lets a held save into the campaign.
        self.save_frozen: str | None = None
        self.last_freeze_log: str | None = None
        self.attach_hint_logged: str | None = None  # log-once wrong-exe/attach-denied hint
        self.adopt_confirmed = False
        # Checks-only magic mode: per-spell caps = baseline stock + granted
        # magic items. None = not yet baselined; reset whenever a different
        # save may have loaded (attach, title screen, adopt, reconnect).
        self.magic_expected: dict[int, int] | None = None
        self.magic_last_moment = 0
        # refined_magic option: menu/battle sightings since the last
        # enforcement tick, and that tick's full inventory counts — the
        # evidence enforce_magic uses to tell a refine from a draw.
        self.refine_menu_seen = False
        self.refine_battle_seen = False
        self.magic_prev_items: dict[int, int] | None = None
        # last enforcement tick's stock per character: who drew it gives it back
        self.magic_prev_by_char: list[dict[int, int]] | None = None
        # battle tracking
        self.battle_active = False
        self.last_encounter = 0
        self.won_encounters: set[int] = set()
        # (encounter, field id the fight started on): tells apart fights that
        # reuse one encounter id on different screens (Ragnarok Propagators)
        self.battle_field = -1
        self.won_fights: set[tuple[int, int]] = set()
        self.battle_since_safe = False  # a battle ran since the last check pass
        self.party_alive_seen = False   # guards against stale HP at battle start
        self.battle_wiped = False       # all occupied ally slots at 0 HP = loss
        self.results_seen = False       # victory/results flag pulsed this battle
        self.last_battle_outcome = ""   # "won" | "lost" | "escaped" (set at battle end)
        # DeathLink
        self.pending_deathlink = False  # received; retired only by an observed wipe
        self.death_sent_this_battle = False
        self.deathlink_received_this_battle = False  # armed (killing) this battle
        self.deathlink_battle_seen = False  # a battle tick ran since the last field tick
        # Battle Assist toggles (/ff8assist): session-only, off by default
        self.assist = AssistState()
        # Locked characters stripped on the previous safe tick (log throttle)
        self.char_lock_stripped: set[int] = set()
        # Map area last published to data storage (tracker follow-the-player)
        self.sent_area: str | None = None
        self.sent_field: int | None = None
        # In-game text: resident kernel.bin item names rewritten to show what
        # each item-check location holds in this multiworld (ff8/text.py).
        self.kernel_text: ingame_text.KernelText | None = None
        self.draw_point_defs: bytes | None = None   # the exe's table, read at attach
        self.draw_patches_on: bool | None = None    # memory.DRAW_POINT_PATCHES state
                                                    # (None = this process unseen)
        self.text_scouted = False       # LocationScouts sent this connection
        self.text_logged: str | None = None
        # Ultimecia endgame state machine (autosplitter logic)
        self.ult_phase = -1
        self.prev_field = -1
        self.prev_p1m = 0
        self.prev_final = 0

    async def server_auth(self, password_requested: bool = False):
        if password_requested and not self.password:
            await super().server_auth(password_requested)
        await self.get_username()
        await self.send_connect()

    def make_gui(self):
        # Imported here: kivy may only load once a window is wanted (--nogui
        # and the tests never get this far).
        from .gui import FF8Manager
        return FF8Manager

    # --- sidecar persistence (idempotent consumable grants across reconnects) ---
    def _sidecar_path(self) -> str:
        # Keyed by the SERVER's seed name: CommonContext.seed_name stays None
        # for patchless clients (it is only filled from a patch file), which
        # used to collapse every campaign onto one "None_<slot>.json" and leak
        # applied counts / max_moment across seeds (found live 2026-08-31: a
        # fresh seed inherited max_moment 4050 from the previous test seed).
        folder = user_path("FF8AP")
        os.makedirs(folder, exist_ok=True)
        return os.path.join(folder, f"{self.ff8_server_seed_name}_{self.auth}.json")

    def load_sidecar(self):
        try:
            with open(self._sidecar_path(), encoding="utf-8") as f:
                data = json.load(f)
            self.applied_item_count = data.get("applied_item_count", 0)
            self.max_moment = data.get("max_moment", 0)
            rec = data.get("fake_record")
            self.fake_record = (int(rec[0]), int(rec[1])) if rec else None
            self.magic_pending = {int(s) for s in data.get("magic_pending", [])}
            hold = data.get("story_hold")
            self.story_hold = (int(hold[0]), int(hold[1])) if hold else None
        except FileNotFoundError:
            self.applied_item_count = 0
            self.max_moment = 0
            self.fake_record = None
            self.magic_pending = set()
            self.story_hold = None
        self._sidecar_loaded = True

    def save_sidecar(self):
        if not self._sidecar_loaded:
            return
        try:
            with open(self._sidecar_path(), "w", encoding="utf-8") as f:
                json.dump({"applied_item_count": self.applied_item_count,
                           "max_moment": self.max_moment,
                           "fake_record": list(self.fake_record) if self.fake_record else None,
                           "magic_pending": sorted(self.magic_pending),
                           "story_hold": list(self.story_hold) if self.story_hold else None}, f)
        except OSError:
            pass   # a failed bookkeeping write must never take the client down

    def reset_session_state(self):
        """Forget the previous seed/slot when this client is reused for a
        different one. Core 0.6.8+ calls this from its Connected handler before
        it replays the old session's checks and goal; on 0.6.7, which credited
        those to the new seed, on_package calls it from RoomInfo instead and the
        core fields are cleared here."""
        if CORE_RESETS_SESSION:
            super().reset_session_state()
        else:   # backport of CommonContext.reset_session_state (AP 0.6.8)
            self.locations_checked = set()
            self.locations_scouted = set()
            self.locations_info = {}
            self.items_received = []
            self.missing_locations = set()
            self.checked_locations = set()
            self.server_locations = set()
            self.finished_game = False
            self.ready = False
            self.stored_data = {}
            self.stored_data_notification_keys = set()
            self.current_energy_link_value = None
        self.goal_sent = False          # else track_goal never sends the new seed's
        self.ult_phase = -1
        self.pending_deathlink = False  # a death from the old multiworld
        self.session_switched = True

    def on_package(self, cmd: str, args: dict):
        if cmd == "RoomInfo":
            # Captured here (not from core's 0.6.8-only server_seed_name) so the
            # sidecar can be keyed by seed on 0.6.7 too. RoomInfo precedes
            # Connected, so it is set before load_sidecar() reads it.
            self.ff8_server_seed_name = args.get("seed_name")
            # 0.6.7: server_auth already sent Connect from inside this RoomInfo,
            # and its Connected reply (where core replays the old checks and
            # goal) is handled only after this returns.
            if (not CORE_RESETS_SESSION and self.ff8_session_identity is not None
                    and (self.ff8_server_seed_name, self.auth) != self.ff8_session_identity):
                self.reset_session_state()
        if cmd == "Connected":
            self.ff8_session_identity = (self.ff8_server_seed_name, self.auth)
            self.slot_data = args.get("slot_data", {})
            seed_version = str(self.slot_data.get("world_version") or "")
            if seed_version and WORLD_VERSION:
                logger.info(f"Seed generated with FF8 apworld v{seed_version}; "
                            f"this client is v{WORLD_VERSION}.")
                if version_minor(seed_version) != version_minor(WORLD_VERSION):
                    logger.warning(
                        "The versions differ: checks or items added or changed "
                        "between them may not line up. Use the apworld version "
                        "the seed was generated with (the host can tell you), "
                        "and mention both numbers in a bug report.")
            elif WORLD_VERSION:
                logger.info(f"This client is FF8 apworld v{WORLD_VERSION}; the seed "
                            "was generated before v0.11.0 (it carries no version).")
            if repair_story_key_table(story_key_table(self)):
                logger.info("Story keys: this seed was generated with the Lunar Gate "
                            "and Sorceress Memorial doors crossed; each now opens "
                            "with its own key.")
            # Seed-keyed (RoomInfo's seed_name) — see legacy_fingerprint.
            self.save_fingerprint = zlib.crc32(
                f"{self.ff8_server_seed_name}:{self.auth}".encode()) & 0xFFFFFFFF
            self.legacy_fingerprint = zlib.crc32(
                f"None:{self.auth}".encode()) & 0xFFFFFFFF
            self.magic_expected = None   # new slot/seed: never reuse a ledger
            self.sent_area = None        # republish the area for the tracker
            self.sent_field = None
            self.sent_moment = None
            self.items_synced = False    # wait for this connection's item sync
            self.text_scouted = False    # new slot: scout the item checks again
            # Per-session attribution state belongs to the seed we were
            # connected to: a client reused for a new seed must not carry an
            # old battle win or "we wrote this GF" note across.
            self.won_encounters = set()
            self.won_fights = set()
            self.ap_set_gf_flags = set()
            self.ap_set_dream_bits = 0
            self.prev_gf_flags = None    # re-baseline against this seed's items
            self.magic_prev_totals = None
            self.draw_states_prev = None
            self.magic_prev_dream = None
            self.gf_ap_prev = None       # AP baseline belongs to one save
            self.gf_mask_prev = None
            self.story_prev_moment = None
            self.story_hold_accept = False
            self.load_clock = self.load_suspect = None
            self.load_sidecar()
            if self.slot_data.get("death_link"):
                Utils.async_start(self.update_death_link(True))
            elif self.session_switched and "DeathLink" in self.tags:
                # the previous slot's DeathLink (its option or /deathlink) must
                # not carry into a slot that didn't opt in
                Utils.async_start(self.update_death_link(False))
            self.session_switched = False
        if cmd == "ReceivedItems":
            self.items_synced = True

    def on_deathlink(self, data: dict) -> None:
        super().on_deathlink(data)
        self.pending_deathlink = True

    async def shutdown(self):
        # never leave a faked moment behind in the live game
        if self.moment_faked and self.ff8.attached:
            try:
                restore_true_moment(self)
            except Exception:
                pass
        if self.kernel_text is not None and self.ff8.attached:
            try:
                self.kernel_text.restore()   # leave vanilla names behind
            except Exception:
                pass
        self.save_sidecar()
        release_instance_lock(self)
        await super().shutdown()


def expected_gf_indices(ctx: FF8Context) -> set[int]:
    """GF indices the player should have: everything received from the server."""
    out = set()
    for net_item in ctx.items_received:
        data = ITEM_DATA_BY_ID.get(net_item.item)
        if data and data.grant[0] == "gf":
            out.add(data.grant[1])
    return out


def expected_dream_mask(ctx: FF8Context) -> int:
    """Cameo-GF (dream byte) bits received from the server."""
    mask = 0
    for net_item in ctx.items_received:
        data = ITEM_DATA_BY_ID.get(net_item.item)
        if data and data.grant[0] == "bit" and data.grant[1] == memory.DREAM_FLAGS:
            mask |= data.grant[2]
    return mask


def unlocked_char_indices(ctx: FF8Context) -> set[int]:
    """Character record indices whose junction locks are lifted: everything
    received from the server (character_locks option)."""
    out = set()
    for net_item in ctx.items_received:
        data = ITEM_DATA_BY_ID.get(net_item.item)
        if data and data.grant[0] == "char":
            out.add(data.grant[1])
    return out


def permitted_signature_bits(ctx: FF8Context) -> dict[int, int]:
    """Per-GF mask of signature-ability bits whose lock item arrived
    (ability_locks option)."""
    out: dict[int, int] = {}
    for net_item in ctx.items_received:
        data = ITEM_DATA_BY_ID.get(net_item.item)
        if data and data.grant[0] == "ability":
            out[data.grant[1]] = out.get(data.grant[1], 0) | (1 << data.grant[2])
    return out


def received_junction_primaries(ctx: FF8Context) -> set[int]:
    """Primary ability ids of the junction-lock items received."""
    return {data.grant[1] for net_item in ctx.items_received
            if (data := ITEM_DATA_BY_ID.get(net_item.item))
            and data.grant[0] == "junction"}


def received_game_items(ctx: FF8Context) -> set[int]:
    """Game item ids the multiworld has handed this slot."""
    return {data.grant[1] for net_item in ctx.items_received
            if (data := ITEM_DATA_BY_ID.get(net_item.item)) and data.grant[0] == "item"}


def received_command_ids(ctx: FF8Context) -> set[int]:
    """Command ability ids (20-23) whose lock items were received."""
    return {data.grant[1] for net_item in ctx.items_received
            if (data := ITEM_DATA_BY_ID.get(net_item.item))
            and data.grant[0] == "command"}


def received_vehicle_keys(ctx: FF8Context) -> set[str]:
    """VEHICLE_GRANTS keys received (vehicle_unlocks option)."""
    return {data.grant[1] for net_item in ctx.items_received
            if (data := ITEM_DATA_BY_ID.get(net_item.item))
            and data.grant[0] == "vehicle"}


def vehicle_gates_active(ctx: FF8Context) -> bool:
    """vehicle_gates: the story's own vehicles are withheld until their item."""
    return bool(ctx.slot_data.get("vehicle_unlocks")) and bool(ctx.slot_data.get("vehicle_gates"))


# --- Vehicle moment-window (vehicle_unlocks) -------------------------------
# The world map spawns a granted vehicle only once GAME_MOMENT clears its story
# threshold. To open travel early the client fakes the moment up to that
# threshold WHILE ON THE WORLD MAP, and restores the real value everywhere a
# reader could see it: the story/goal/check triggers read the stashed true
# moment (moment_true / snapshot.moment_override), and a fast safety loop pulls
# the fake back out of live memory the instant a menu/field/title/boarding makes
# faking unsafe — so no save and no story script ever sees it.

def moment_true(ctx: FF8Context) -> int:
    """The real game moment, whether or not it is currently being faked."""
    if ctx.moment_faked and ctx.true_moment is not None:
        return ctx.true_moment
    return ctx.ff8.game_moment()


def snapshot_true(ctx: FF8Context) -> memory.SavemapSnapshot:
    """A savemap snapshot whose game_moment() reports the true value even when
    the vehicle window is faking GAME_MOMENT in live memory."""
    snap = ctx.ff8.snapshot()
    if ctx.moment_faked and ctx.true_moment is not None:
        snap.moment_override = ctx.true_moment
    return snap


def vehicle_window_target(ctx: FF8Context) -> int | None:
    """The moment to fake to, or None if no window should be active: the highest
    owned vehicle whose story threshold the TRUE moment has not yet reached.
    Once the real story has advanced past a vehicle's threshold (it grants the
    vehicle itself), the window switches off and vanilla behaviour resumes."""
    if not ctx.slot_data.get("vehicle_unlocks"):
        return None
    keys = received_vehicle_keys(ctx)
    if not keys:
        return None
    true = moment_true(ctx)
    thresholds = [VEHICLE_GRANTS[k][3] for k in keys if k in VEHICLE_GRANTS
                  and true < VEHICLE_GRANTS[k][3]
                  and not vehicle_blacked_out(k, true)]
    if not thresholds:
        return None
    return max(thresholds) + VEHICLE_FAKE_MARGIN


def _set_fake_record(ctx: FF8Context, rec: tuple[int, int] | None) -> None:
    """Persist (true, fake) while a fake is live so an interrupted fake can be
    repaired later; None once it has been restored."""
    if getattr(ctx, "fake_record", None) == rec:
        return
    ctx.fake_record = rec
    save = getattr(ctx, "save_sidecar", None)
    if callable(save):
        save()


def restore_true_moment(ctx: FF8Context) -> None:
    """Undo any active fake, writing the real moment back to live memory."""
    if ctx.moment_faked:
        if ctx.true_moment is not None:
            ctx.ff8.write_u16(memory.GAME_MOMENT, ctx.true_moment)
        ctx.moment_faked = False
        ctx.true_moment = None
    _set_fake_record(ctx, None)


def abandon_fake(ctx: FF8Context) -> None:
    """Error path: try to put the true moment back, then drop the fake state.
    Called where the client is about to lose track of the game (exception in
    a loop, process gone). The sidecar record stays if the restore failed, so
    repair_leaked_moment can finish the job when the process is seen again."""
    try:
        if ctx.moment_faked and ctx.true_moment is not None and ctx.ff8.attached:
            ctx.ff8.write_u16(memory.GAME_MOMENT, ctx.true_moment)
            if ctx.ff8.game_moment() == ctx.true_moment:
                _set_fake_record(ctx, None)
    except Exception:
        pass
    ctx.moment_faked = False
    ctx.true_moment = None


def repair_leaked_moment(ctx: FF8Context, cur: int) -> bool:
    """A fake that outlived the client: the live moment equals the value we
    were faking to while no fake is active and the record says the story was
    really further back. Write the true value back. This also heals a SAVE
    that captured the fake, because loading it presents the same live value.
    Returns True when a repair was written this tick."""
    rec = getattr(ctx, "fake_record", None)
    if rec is None or ctx.moment_faked:
        return False
    true, fake = rec
    if cur != fake or true >= fake:
        return False
    ctx.ff8.write_u16(memory.GAME_MOMENT, true)
    logger.warning(f"Repaired the story moment: {fake} -> {true}. A vehicle "
                   "spawn window was interrupted and its temporary value was "
                   "left in the game (it may also be in a save you made since; "
                   "saving again now stores the repaired value).")
    _set_fake_record(ctx, None)
    return True


def update_moment_window(ctx: FF8Context) -> None:
    """One tick of the moment-window state machine. Safe to call from both the
    2 Hz watcher and the fast safety loop. Reads the live module/menu/avatar,
    keeps the fake applied only in fake-safe states, and adopts any moment the
    game changes itself (a legit story advance) rather than clobbering it."""
    if not ctx.ff8.attached:
        return
    cur = ctx.ff8.game_moment()
    if repair_leaked_moment(ctx, cur):
        cur = ctx.ff8.game_moment()
    if ctx.moment_faked and cur != ctx._moment_fake_value:
        # the game moved the moment on its own -> that is the new truth
        ctx.true_moment = cur
        ctx.moment_faked = False
        _set_fake_record(ctx, None)
    target = vehicle_window_target(ctx)
    module = ctx.ff8.read_u16(memory.MODULE_DISPATCH)
    now = time.monotonic()
    in_battle = module in MOMENT_BATTLE_MODULES
    on_worldmap = module == memory.MODULE_WORLDMAP
    prev_module = getattr(ctx, "_moment_prev_module", None)
    ctx._moment_prev_module = module
    if in_battle:
        if prev_module is not None and prev_module not in MOMENT_BATTLE_MODULES:
            ctx._moment_battle_origin = prev_module
        # Only a battle entered FROM the world map returns to a world-map
        # rebuild. A field battle (bosses, scripted fights) returns to field
        # scripts that read the moment on their first frames — before even the
        # 30 Hz restore could land — so those are never faked at all.
        from_worldmap = getattr(ctx, "_moment_battle_origin", None) == memory.MODULE_WORLDMAP
        if from_worldmap:
            # extend the grace so it still covers the world-map rebuild on return
            ctx._moment_grace_until = now + MOMENT_GRACE_SECONDS
        else:
            ctx._moment_grace_until = 0.0
            in_battle = False   # treat as not fake-safe
    elif not on_worldmap:
        # a field (story scripts) or the title: end the grace so neither ever
        # sees a fake, and fall through to restore below
        ctx._moment_grace_until = 0.0
        ctx._moment_battle_origin = None
    elif (prev_module is not None and prev_module != module
          and prev_module not in MOMENT_BATTLE_MODULES):
        # arriving on the world map from a field or a save load rebuilds the
        # map exactly like a battle return does; without a grace here the
        # vehicle vanished after every town visit (live, 2026-09-09)
        ctx._moment_grace_until = now + MOMENT_GRACE_SECONDS
    fake_safe = (ctx.ff8.read_u8(memory.IN_MENU) == 0
                 and not ctx.ff8.avatar_riding()
                 and (in_battle
                      or (on_worldmap and now < ctx._moment_grace_until)))
    if target is not None and fake_safe:
        if not ctx.moment_faked:
            ctx.true_moment = cur
            ctx.moment_faked = True
            _set_fake_record(ctx, (cur, target))
        if ctx.ff8.game_moment() != target:
            ctx.ff8.write_u16(memory.GAME_MOMENT, target)
        ctx._moment_fake_value = target
    else:
        restore_true_moment(ctx)
        if on_worldmap:
            heal_wm_moment_copy(ctx)


# Every value the window can fake to. Only a copy holding one of these (and
# differing from the true moment) is ours to correct; anything else is the
# game's own state and is left alone.
VEHICLE_FAKE_TARGETS = frozenset(threshold + VEHICLE_FAKE_MARGIN
                                 for _pos, _flag, _name, threshold in VEHICLE_GRANTS.values())


def heal_wm_moment_copy(ctx: FF8Context) -> None:
    """World map, no fake live: the map's door-gate copy of the moment
    (memory.WM_MOMENT_COPY) still holds the value faked during its load.
    Write the true moment into it so doors judge the real story. Placement
    already ran at load, so the spawned vehicle stays."""
    copy = ctx.ff8.read_u16(memory.WM_MOMENT_COPY)
    if copy not in VEHICLE_FAKE_TARGETS:
        return
    true = ctx.ff8.game_moment()
    if copy == true:
        return
    ctx.ff8.write_u16(memory.WM_MOMENT_COPY, true)
    if not getattr(ctx, "wm_copy_heal_logged", False):
        ctx.wm_copy_heal_logged = True
        logger.info(f"World map doors now follow the real story (moment {true}); "
                    "the early vehicle stays where it spawned.")


# X offset from the player when parking: big enough to clear the model, small
# enough to stay on the player's walkable patch.
# 900 for the Ragnarok: at 500 the ship's model pinned Squall on the tile a
# field exit drops him on (Balamb town entrance, live 2026-09-09); a manual
# park at +900 in the Kashkabald Desert was clear and boardable.
VEHICLE_PARK_NUDGE = {"ragnarok": 900}


def seed_vehicles(ctx: FF8Context) -> None:
    """Keep every owned vehicle available for the rest of the game. Outside a
    vehicle's story blackout, its availability bit is (re)set every tick —
    before AND after the story's own hand-over, so a script that takes the
    vehicle back never leaves the player without it. Before the hand-over
    (while the moment window is spawning it early), whenever the player is OFF
    the world map (in a battle/field, where the live vehicle object can't
    clobber the write) it is also parked beside the player so it spawns next
    to them on the next world-map load; each vehicle gets its own offset so
    multiple owned vehicles land apart, not stacked on the player. After the
    hand-over the vehicle stays where the player (or the story) left it."""
    if not ctx.slot_data.get("vehicle_unlocks"):
        return
    keys = received_vehicle_keys(ctx)
    if not keys:
        return
    true = moment_true(ctx)
    off_map = ctx.ff8.read_u16(memory.MODULE_DISPATCH) != memory.MODULE_WORLDMAP
    follow = getattr(ctx, "vehicle_follow", False)
    for key in keys:
        grant = VEHICLE_GRANTS.get(key)
        if grant is None or vehicle_blacked_out(key, true):
            continue
        pos, flag, name, threshold = grant
        ctx.ff8.set_bits(memory.WM_VEHICLE_FLAGS, flag)
        if off_map and (true < threshold or follow or vehicle_at_withhold_spot(ctx, pos)):
            # early spawn, a /ff8warp that left the ship behind (past the
            # hand-over too: a player warped to Esthar could not get back to
            # it, Discord 2026-10-17), or the item arrived after vehicle_gates
            # had parked the story's vehicle out at sea: bring it back beside
            # the player. Not when it is already parked nearby: re-parking
            # after EVERY fight dropped the ship onto the hidden draw points
            # the player was walking to (2026-09-25); a ship left far behind
            # still catches up.
            if not vehicle_near_player(ctx, pos):
                ctx.ff8.park_vehicle_at_char(pos, flag,
                                             x_nudge=VEHICLE_PARK_NUDGE.get(key, 500))
    if off_map:
        ctx.vehicle_follow = False


# Half a world-map segment: a parked ship within this of the player is left
# where it is (the park nudge is 900).
VEHICLE_NEAR_UNITS = 4096


def vehicle_near_player(ctx: FF8Context, pos: int) -> bool:
    rec = ctx.ff8.read_bytes(pos, memory.WM_POS_LEN)
    vx, vy = struct.unpack_from("<ii", rec, 0)
    if (vx, vy) == (0, 0):
        return False                       # never parked yet
    px, py = struct.unpack_from("<ii", ctx.ff8.read_bytes(memory.WM_CHAR_POS, 8), 0)
    return abs(vx - px) <= VEHICLE_NEAR_UNITS and abs(vy - py) <= VEHICLE_NEAR_UNITS


# Where a withheld vehicle is parked: open sea south of Esthar (the spot a
# mid-flight save left the Ragnarok, 2026-09-09 — Squall dropped there could
# not take a step in any direction). Only the position matters; the record's
# heading word is forced valid like every other park.
WITHHOLD_PARK_XY = (24808, 37892)


def vehicle_at_withhold_spot(ctx: FF8Context, pos: int) -> bool:
    rec = ctx.ff8.read_bytes(pos, memory.WM_POS_LEN)
    return struct.unpack_from("<ii", rec, 0) == WITHHOLD_PARK_XY


def withhold_vehicles(ctx: FF8Context) -> None:
    """vehicle_gates: once the story would have handed a vehicle over (true
    moment past its threshold) but its item has not arrived, keep it out of
    reach by parking it far out at sea whenever the player is OFF the world
    map (the write takes effect on the next map load, like every park).
    Found live (2026-09-09): past the hand-over the availability bit does
    nothing a player can feel — the object spawns and boards regardless, and
    clearing the bit on a save made aboard dropped the party into the sea —
    so the bit is left alone. Never while riding (a scripted flight, or a
    save made aboard, must finish on its own), never inside the vehicle's
    story blackout (the story repositions it for its own flights), and never
    once the item arrives (seed_vehicles takes over). EXPERIMENTAL."""
    if not vehicle_gates_active(ctx):
        return
    if ctx.ff8.read_u16(memory.MODULE_DISPATCH) == memory.MODULE_WORLDMAP:
        return
    if ctx.ff8.avatar_riding():
        return
    owned = received_vehicle_keys(ctx)
    true = moment_true(ctx)
    for key, (pos, _flag, _name, threshold) in VEHICLE_GRANTS.items():
        if key in owned or true < threshold or vehicle_blacked_out(key, true):
            continue
        if vehicle_at_withhold_spot(ctx, pos):
            continue
        rec = bytearray(ctx.ff8.read_bytes(pos, memory.WM_POS_LEN))
        struct.pack_into("<ii", rec, 0, *WITHHOLD_PARK_XY)
        struct.pack_into("<h", rec, 10, 1)
        ctx.ff8.write_bytes(pos, bytes(rec))


def received_warp_keys(ctx: FF8Context) -> set[str]:
    """Warp destination keys unlocked: "Warp: <place>" items (fast_travel)
    plus the destination each owned story key carries (story_keys)."""
    keys = {data.grant[1] for net_item in ctx.items_received
            if (data := ITEM_DATA_BY_ID.get(net_item.item))
            and data.grant[0] == "warp"}
    table = story_key_table(ctx)
    for area in received_story_keys(ctx):
        dest = table.get(area, {}).get("warp")
        if dest:
            keys.add(dest)
    return keys


def unlocked_warp_dests(ctx: FF8Context):
    """Unlocked destinations in canonical order — index i is the destination
    the i-th character in the item menu's list (memory.joined_chars) warps to."""
    keys = received_warp_keys(ctx)
    return [d for d in WARP_DESTINATIONS if d.key in keys]


# Warp destinations of the areas surveyed safe to enter before their beat
# (regions.STORY_KEY_AREAS early=True): Winhill, Shumi Village, Centra Ruins.
EARLY_WARP_KEYS = frozenset(STORY_KEY_AREAS[a].warp for a in EARLY_ENTRY_AREAS
                            if STORY_KEY_AREAS[a].warp)


def warp_player(ctx: FF8Context, dest) -> bool:
    """Teleport to a warp destination (world map only). A warp on foot leaves
    a parked vehicle behind, so seed_vehicles is told to bring an owned one
    along on the next off-map tick. Returns True if the write happened."""
    riding = ctx.ff8.avatar_riding()
    if not ctx.ff8.warp(dest.x, dest.y, dest.z):
        return False
    if not riding:
        ctx.vehicle_follow = True
    return True


def warp_open(ctx: FF8Context, dest) -> bool:
    """A destination is warpable once the story has reached its beat, or when
    its area is surveyed safe for early entry. A town's interiors assume the
    story state: warping to Esthar on Disc 1 lands on an empty map
    (2026-09-25), and Fisherman's Horizon entered early softlocks."""
    if dest.key in EARLY_WARP_KEYS:
        return True
    return moment_true(ctx) >= BEAT_START_MOMENT.get(dest.region, 0)


def track_warp_window(ctx: FF8Context):
    """Every tick (fast_travel). Menus and battles are unsafe, so
    maintain_warp_crystal only sees a crystal count drop afterwards; remember
    what the gap held. A Potion drunk in battle, used from a field menu or
    sold through Call Shop also lowers the count: those used to warp (stale
    target) or get refunded (free Potions / gil)."""
    module = ctx.ff8.read_u16(memory.MODULE_DISPATCH)
    in_menu = ctx.ff8.read_u8(memory.IN_MENU) != 0 or module == memory.MODULE_MENU
    if in_menu:
        if ctx.warp_prev_module == memory.MODULE_WORLDMAP and not ctx.warp_gap_map_menu:
            ctx.warp_gap_map_menu = True
            ctx.warp_gap_gil = ctx.ff8.gil()
    else:
        ctx.warp_prev_module = module
    if module in MOMENT_BATTLE_MODULES:
        ctx.warp_gap_battle = True


def maintain_warp_crystal(ctx: FF8Context):
    """In-game fast travel (fast_travel option), run on safe ticks: keep one
    warp crystal (a real item) in the inventory, and when the player spends it
    on a party member from a world-map menu, warp to that slot's destination
    and refund the crystal. The targeted party slot (memory.warp_target_char)
    selects the destination; slot i -> the i-th unlocked destination. Any other
    spend (battle, field menu, a Call Shop sale) is the item's ordinary use."""
    map_menu, battle, gil_before = ctx.warp_gap_map_menu, ctx.warp_gap_battle, ctx.warp_gap_gil
    ctx.warp_gap_map_menu = ctx.warp_gap_battle = False
    ctx.warp_gap_gil = None
    dests = unlocked_warp_dests(ctx)
    if not dests:
        ctx.prev_warp_crystal = None
        ctx.pending_warp = None
        return
    # Announce the current character->destination mapping once, when it
    # changes. The menu's target list is every joined character in roster
    # order (reserve included), so a character's destination moves when
    # someone ahead of them joins; destinations past the list are console-only.
    # A destination the story has not reached yet keeps its place in the list
    # and says so: Timber and Trabia Garden were offered as usable right after
    # the Dollet exam, and only the attempt said otherwise (Discord, 2026-10-07).
    joined = ctx.ff8.joined_chars()
    mapping = tuple((memory.CHAR_NAMES[joined[i]] if i < len(joined) else None,
                     d.name if warp_open(ctx, d)
                     else f"{d.name} (not until the {d.region} chapter)")
                    for i, d in enumerate(dests))
    if mapping != ctx.warp_mapping_logged:
        ctx.warp_mapping_logged = mapping
        listed = [f"{c}->{n}" for c, n in mapping if c]
        extra = [n for c, n in mapping if not c]
        logger.info("Fast Travel — use a %s on a character from the world-map menu "
                    "to warp: %s%s", WARP_CRYSTAL_ITEM_NAME, ", ".join(listed),
                    f" (/ff8warp only: {', '.join(extra)})" if extra else "")

    cur = ctx.ff8.count_item(WARP_CRYSTAL_ITEM_ID)
    if ctx.prev_warp_crystal is None:
        # Baseline; make sure the player is holding a crystal to spend.
        if cur < WARP_CRYSTAL_STOCK:
            ctx.ff8.add_item(WARP_CRYSTAL_ITEM_ID, WARP_CRYSTAL_STOCK - cur)
            cur = WARP_CRYSTAL_STOCK
        ctx.prev_warp_crystal = cur
        return

    sold = gil_before is not None and ctx.ff8.gil() > gil_before
    if cur < ctx.prev_warp_crystal and (not map_menu or battle or sold):
        pass   # used in battle / a field menu, or sold: not a warp, no refund
    elif cur < ctx.prev_warp_crystal:
        # A crystal was spent -> the player requested a warp on the last-
        # targeted slot. Refund the exact drop (the player may hold many
        # crystals; topping up to WARP_CRYSTAL_STOCK would swallow the spend)
        # and arm the warp: the spend happens inside the item menu, where
        # warping is unsafe, so it fires on the next safe world-map tick.
        ctx.ff8.add_item(WARP_CRYSTAL_ITEM_ID, ctx.prev_warp_crystal - cur)
        slot = ctx.ff8.warp_target_char()
        if slot < len(dests) and not warp_open(ctx, dests[slot]):
            logger.info(f"{dests[slot].name} isn't open yet — the story reaches "
                        f"it in the {dests[slot].region} chapter.")
        elif slot < len(dests):
            ctx.pending_warp = (dests[slot], time.time() + PENDING_WARP_SECONDS)
        else:
            joined = ctx.ff8.joined_chars()
            name = (memory.CHAR_NAMES[joined[slot]] if slot < len(joined)
                    else f"slot {slot}")
            logger.info(f"{name} isn't mapped to a warp destination "
                        f"(you have {len(dests)} unlocked).")
    # Top up to the held stock (covers a fresh save with zero crystals).
    cur = ctx.ff8.count_item(WARP_CRYSTAL_ITEM_ID)
    if cur < WARP_CRYSTAL_STOCK:
        ctx.ff8.add_item(WARP_CRYSTAL_ITEM_ID, WARP_CRYSTAL_STOCK - cur)
        cur = WARP_CRYSTAL_STOCK
    ctx.prev_warp_crystal = cur

    if ctx.pending_warp is not None:
        dest, deadline = ctx.pending_warp
        if ctx.ff8.on_world_map() and ctx.ff8.is_safe():
            ctx.pending_warp = None
            warp_player(ctx, dest)
            logger.info(f"Warped to {dest.name}.")
        elif time.time() > deadline:
            ctx.pending_warp = None
            logger.info(f"Warp to {dest.name} cancelled — you left the "
                        f"world map before it could fire.")


# --- Story keys (story_keys option) -------------------------------------------
# Walking into a town from the world map is decided by the ENTRANCE SCRIPT,
# a data table the world map evaluates every tick (docs/research/
# world-map-entrances.md). Slot data ships, per key, the u16 words that shut
# the door (lock patches: offset, vanilla value, locked value). The script is
# re-read from disk on every world-map load, so the client re-applies its
# doors on the first tick of every world-map visit and forgets them when the
# map is left. The story moment is never touched. Early entry (unlock
# patches: the entry's moment threshold -> 0) is applied only for areas the
# table flags `early` (interiors surveyed safe before the story arrives),
# only with vehicle_unlocks on, only once the key is in hand, and only while
# the true moment is still below the threshold: elsewhere a town the story
# has not reached can soft-lock (Deling City's hotel lounge, 2026-09-11).
STORY_KEYS_OFF, STORY_KEYS_AREAS, STORY_KEYS_STORY = 0, 1, 2
DOOR_MESSAGE_SECONDS = 10.0     # "Locked: Key: X" at most this often per door


def story_key_table(ctx: FF8Context) -> dict:
    """area -> {lock, unlock, story_beats, warp, segments, wm_fields, pass}."""
    return ctx.slot_data.get("story_key_areas") or {}


# Seeds generated before the fix carry these two doors crossed in slot_data
# (regions.STORY_KEY_AREAS has the story): their "Lunar Gate" holds the
# Sealing Facility's door (segment 441) and the other way round.
CROSSED_STORY_DOORS = ("Lunar Gate", "Sorceress Memorial")
STORY_DOOR_FIELDS = ("lock", "unlock", "segments", "wm_fields")


def repair_story_key_table(table: dict) -> bool:
    """Un-cross the two doors in an older seed's table, in place. The story
    windows and the key names stay: only the door words move."""
    gate, memorial = (table.get(area) for area in CROSSED_STORY_DOORS)
    if not gate or not memorial or list(gate.get("segments", ())) != [441]:
        return False
    for field in STORY_DOOR_FIELDS:
        gate[field], memorial[field] = memorial[field], gate[field]
    return True


def received_story_keys(ctx: FF8Context) -> set[str]:
    return {data.grant[1] for net_item in ctx.items_received
            if (data := ITEM_DATA_BY_ID.get(net_item.item))
            and data.grant[0] == "key"}


def story_pass_active(ctx: FF8Context, info: dict, moment: int) -> bool:
    """The door opens by itself while the story walks through it — in BOTH
    key modes. Story mode used to keep it shut: logic already required the
    key before the beat, but the fill can put that key anywhere reachable
    (a Disc-1 Ragnarok flight...), and the story carries the player through
    doors that are not world-map doors (the train into Deling City). A player
    left Deling for the Tomb and found it shut behind them (2026-09-25). The
    pass makes a key mean "visit outside the story", never "finish the story"."""
    if not ctx.slot_data.get("story_keys"):
        return False
    return any(lo <= moment < hi for lo, hi in info.get("pass", ()))


def doors_to_shut(ctx: FF8Context) -> set[str]:
    table = story_key_table(ctx)
    if not table:
        return set()
    owned = received_story_keys(ctx)
    moment = moment_true(ctx)
    return {area for area, info in table.items()
            if area not in owned and not story_pass_active(ctx, info, moment)}


def doors_to_open_early(ctx: FF8Context) -> set[str]:
    """Areas whose story-moment gate the client lowers this tick (early
    entry): flagged early, key in hand, the ship in the pool, and the true
    moment still below the gate (at or above it the vanilla words already
    let the player in, so nothing is written)."""
    table = story_key_table(ctx)
    if not table or not ctx.slot_data.get("vehicle_unlocks"):
        return set()
    owned = received_story_keys(ctx)
    moment = moment_true(ctx)
    return {area for area, info in table.items()
            if info.get("early") and info["unlock"] and area in owned
            and any(moment < vanilla for _off, vanilla, _early in info["unlock"])}


def world_segment(x: int, y: int) -> int:
    """32x24 world-map segment index of a WORLD_POS coordinate (8192 units per
    segment; the entrance script's `segment ==` opcode uses the same math)."""
    col = ((x + 0x60000) % 0x40000) >> 13
    row = ((y + 0x48000) % 0x30000) >> 13
    return row * 32 + col


DOOR_MISMATCH_TICKS = 6     # ~3 s of wrong words before a door is reported


def apply_doors(ctx: FF8Context, shut: set[str], early: set[str] = frozenset()) -> set[str]:
    """Write every door's lock words to their locked (shut) or vanilla (open)
    value, and its story-moment gate words to their lowered (early entry) or
    vanilla value. A word that holds neither of its two values is left alone
    and its area returned: either the script is not in memory yet (the world
    map loads it a moment after the module flips; one early read printed a
    warning for every door at once, Discord 2026-11) or it is a different
    entrance script (another game version or language file). The caller
    retries and reports only what stays wrong (enforce_story_keys)."""
    table = story_key_table(ctx)
    script = ctx.ff8.read_bytes(memory.ENTRANCE_SCRIPT, memory.ENTRANCE_SCRIPT_LEN)
    bad: set[str] = set()
    for area, info in table.items():
        targets = [(off, locked if area in shut else vanilla, vanilla, locked)
                   for off, vanilla, locked in info["lock"]]
        targets += [(off, lowered if area in early else vanilla, vanilla, lowered)
                    for off, vanilla, lowered in info.get("unlock", ())]
        current = [struct.unpack_from("<H", script, off)[0] for off, *_ in targets]
        if any(cur not in (vanilla, locked)
               for cur, (_off, _target, vanilla, locked) in zip(current, targets)):
            bad.add(area)
            continue
        for cur, (off, target, _v, _l) in zip(current, targets):
            if cur != target:
                ctx.ff8.write_u16(memory.ENTRANCE_SCRIPT + off, target)
    return bad


def enforce_story_keys(ctx: FF8Context) -> None:
    """Every tick. On the world map: keep the doors of missing keys shut (and
    reopen a door the moment its key arrives or a story pass begins). Off the
    world map: nothing to write (the script is reloaded on the next visit),
    but a field entered through a door that was shut is reported as a bug.
    On or off the map, the door guard thread is told which words to hold."""
    table = story_key_table(ctx)
    if not table:
        ctx.door_guard_words = ()
        return
    if ctx.items_synced:
        ctx.door_guard_words = tuple(tuple(p) for area in sorted(doors_to_shut(ctx))
                                     for p in table[area]["lock"])
    module = ctx.ff8.read_u16(memory.MODULE_DISPATCH)
    if module != memory.MODULE_WORLDMAP:
        if module == memory.MODULE_FIELD and ctx.doors_applied:
            req = ctx.ff8.read_bytes(memory.WM_EXIT_REQUEST, 4)
            if req[0] == 1:
                through = [area for area, info in table.items()
                           if req[2] in info["wm_fields"] and area in ctx.doors_applied]
                if through:
                    logger.warning("Story keys: entered %s through a shut door "
                                   "(wm field %d, moment %d) — please report this",
                                   through[0], req[2], moment_true(ctx))
        ctx.doors_applied = None
        ctx.early_applied = None
        ctx.doors_retry = 0
        return
    if not ctx.items_synced:
        return
    shut = doors_to_shut(ctx)
    early = doors_to_open_early(ctx)
    changed = shut != ctx.doors_applied or early != ctx.early_applied
    if changed or ctx.doors_retry:
        bad = apply_doors(ctx, shut, early)
        if changed:
            if ctx.doors_applied is not None:
                for area in sorted(ctx.doors_applied - shut):
                    logger.info("Story keys: %s is open", area)
            for area in sorted(early - (ctx.early_applied or set())):
                logger.info("Story keys: %s is open early (moment %d)", area, moment_true(ctx))
            ctx.doors_applied = shut
            ctx.early_applied = early
        # Doors that read wrong are tried again every tick (the door guard
        # holds the shut ones meanwhile) and reported once, in one line, only
        # if they are still wrong after DOOR_MISMATCH_TICKS.
        ctx.doors_retry = min(ctx.doors_retry + 1, DOOR_MISMATCH_TICKS) if bad else 0
        new = sorted(bad - ctx.doors_mismatch_logged)
        if new and ctx.doors_retry >= DOOR_MISMATCH_TICKS:
            ctx.doors_mismatch_logged |= bad
            logger.warning("Story keys: the entrance script does not match the "
                           "expected game data at %d door%s (%s); %s left as the "
                           "game has %s. A modded or non-English world map does "
                           "this.", len(new), "" if len(new) == 1 else "s",
                           ", ".join(new), "it is" if len(new) == 1 else "they are",
                           "it" if len(new) == 1 else "them")
    announce_shut_door(ctx, shut)


DOOR_GUARD_POLL = 0.005         # seconds between door-guard reads on the map


def door_guard(ctx: FF8Context) -> None:
    """Worker thread (story keys). The world map reloads the entrance script
    from disk on every visit, after a battle too, and the 2 Hz tick left up to
    half a second of vanilla doors: a battle fought standing on the Centra
    Ruins dropped the player inside without the key (Discord, 2026-10-17).
    Every few milliseconds on the world map, a shut door found back at its
    vanilla word is locked again."""
    while not ctx.exit_event.is_set():
        try:
            busy = guard_doors_once(ctx)
        except Exception:
            busy = True     # a lost process: the watcher re-hooks, this keeps polling
        time.sleep(DOOR_GUARD_POLL if busy else 0.25)


def guard_doors_once(ctx: FF8Context) -> bool:
    """One door-guard pass; False when no door needs guarding. Each write
    re-checks that the door is still meant to be shut, so a key arriving
    mid-pass is never undone."""
    words = ctx.door_guard_words
    if not words:
        return False
    ff8 = ctx.ff8
    if ff8.attached and ff8.read_u16(memory.MODULE_DISPATCH) == memory.MODULE_WORLDMAP:
        script = ff8.read_bytes(memory.ENTRANCE_SCRIPT, memory.ENTRANCE_SCRIPT_LEN)
        for word in words:
            off, vanilla, locked = word
            if (struct.unpack_from("<H", script, off)[0] == vanilla
                    and word in ctx.door_guard_words):
                ff8.write_u16(memory.ENTRANCE_SCRIPT + off, locked)
    return True


# Segments two doors share, split the way the entrance script itself splits
# them (entries 4 and 13): (area, segment) -> (axis, op, local value). The
# door words already respect the split; only the "Locked" message didn't —
# walking into Trabia Garden with its key printed "Locked: Key: Chocobo
# Forests" (2026-09-29), and the Balamb Garden gate could print Fire Cavern.
DOOR_SEGMENT_SPLITS: dict[tuple[str, int], tuple[str, str, int]] = {
    ("Trabia Garden", 150): ("y", ">=", 0x1000),
    ("Chocobo Forests", 150): ("y", "<=", 0xFFF),
    ("Fire Cavern", 275): ("x", ">=", 0x15A0),
}


def segment_local(x: int, y: int) -> tuple[int, int]:
    """Position inside the 8192-unit segment (the script's X>= / Y<= tests)."""
    return ((x + 0x60000) % 0x40000) & 0x1FFF, ((y + 0x48000) % 0x30000) & 0x1FFF


def door_here(area: str, seg: int, x: int, y: int) -> bool:
    split = DOOR_SEGMENT_SPLITS.get((area, seg))
    if split is None:
        return True
    axis, op, value = split
    lx, ly = segment_local(x, y)
    v = lx if axis == "x" else ly
    return v >= value if op == ">=" else v <= value


def announce_shut_door(ctx: FF8Context, shut: set[str]) -> None:
    """Standing on a shut door's tiles: say which key is missing (rate-limited)."""
    if not shut:
        return
    x, y, _z = ctx.ff8.world_pos()
    seg = world_segment(x, y)
    table = story_key_table(ctx)
    area = next((a for a in sorted(shut)
                 if seg in table[a]["segments"] and door_here(a, seg, x, y)), None)
    if area is None:
        return
    tri = ctx.ff8.read_u32(memory.WM_CUR_TRIANGLE_PTR)
    if not tri or not (ctx.ff8.read_abs(tri, 16)[0xE] & memory.WM_DOOR_TILE_MASK):
        return
    now = time.monotonic()
    if now >= ctx.door_message_until.get(area, 0.0):
        ctx.door_message_until[area] = now + DOOR_MESSAGE_SECONDS
        logger.info("Locked: Key: %s", area)


def magic_checks_only(ctx: FF8Context) -> bool:
    return ctx.slot_data.get("magic_mode") == MAGIC_CHECKS_ONLY


def refined_magic_kept(ctx: FF8Context) -> bool:
    return magic_checks_only(ctx) and bool(ctx.slot_data.get("refined_magic"))


def track_refine_window(ctx: FF8Context):
    """Runs every tick, after track_battle. Menus and battles are unsafe
    ticks, so enforce_magic never observes them live — it only sees the
    accumulated stock delta on the next safe tick. Remember what that gap
    contained: a menu is the only place a refine can happen, a battle the
    only way a draw could land in the same gap. enforce_magic consumes and
    clears both flags."""
    if not refined_magic_kept(ctx):
        return
    if ctx.ff8.read_u8(memory.IN_MENU):
        ctx.refine_menu_seen = True
    if ctx.battle_active:
        ctx.refine_battle_seen = True


def enforce_magic(ctx: FF8Context):
    """Checks-only magic mode, run every safe tick: total stock per spell may
    never exceed its cap (stock at baseline + magic items granted). Anything
    above cap — draws, refines — is repossessed; stock below cap is left
    alone, so casting is normal and drawing can refill spent stock back up to
    the cap. The cap model (rather than a strict ledger that ratchets down on
    every cast) is deliberate: party shuffles and Laguna dreams can make
    magic vanish and reappear wholesale, and a cap can never destroy stock
    that merely came back. Re-baselines whenever a different save may be
    loaded: attach, the title screen (only route to the load menu), a
    game-moment regression, adopt, reconnect.

    refined_magic option: a stock increase is kept — absorbed into the cap —
    instead of repossessed when the unsafe gap it arrived in shows the refine
    signature: a menu was open (refines only happen there), no battle ran
    (no draws could have mixed in), and at least one inventory item was spent
    (every ...Mag-RF ability consumes items; a draw never does, so a field
    draw point whose UI trips the menu flag still gets repossessed)."""
    if not magic_checks_only(ctx) or ctx.save_frozen:
        return
    snap = snapshot_true(ctx)
    totals = snap.magic_totals()
    moment = snap.game_moment()
    menu_seen, battle_seen = ctx.refine_menu_seen, ctx.refine_battle_seen
    ctx.refine_menu_seen = ctx.refine_battle_seen = False
    items = snap.item_counts()
    prev_items, ctx.magic_prev_items = ctx.magic_prev_items, items
    by_char = snap.magic_by_char()
    prev_by_char, ctx.magic_prev_by_char = ctx.magic_prev_by_char, by_char
    if dream_rewind(snap, moment):
        moment = ctx.magic_last_moment   # Laguna's first dream, not an earlier save
    floor = granted_magic_floor(ctx)
    if ctx.magic_expected is None or moment < ctx.magic_last_moment:
        if ctx.magic_expected is not None:
            logger.info("Checks-only magic: ledger re-baselined "
                        "(an earlier save was loaded).")
        ctx.magic_expected = {sid: max(totals.get(sid, 0), floor.get(sid, 0))
                              for sid in set(totals) | set(floor)}
        ctx.magic_last_moment = moment
        return
    ctx.magic_last_moment = moment
    for sid, qty in floor.items():
        if ctx.magic_expected.get(sid, 0) < qty:
            ctx.magic_expected[sid] = qty
    keep_refined = (refined_magic_kept(ctx) and menu_seen and not battle_seen
                    and prev_items is not None
                    and any(items.get(iid, 0) < qty
                            for iid, qty in prev_items.items()))
    for sid, total in totals.items():
        excess = total - ctx.magic_expected.get(sid, 0)
        if excess <= 0:
            continue
        name = SPELL_NAMES.get(sid, f"spell {sid}")
        if keep_refined:
            ctx.magic_expected[sid] = total
            logger.info(f"Refined magic kept: +{excess} {name} "
                        f"(cap now {total})")
        else:
            # Whoever's stock rose since the last tick drew it; take it back
            # from them first (biggest rise first), not from Squall.
            prefer: tuple[int, ...] = ()
            if prev_by_char is not None:
                rises = [(by_char[c].get(sid, 0) - prev_by_char[c].get(sid, 0), c)
                         for c in range(len(by_char))]
                prefer = tuple(c for rise, c in sorted(rises, key=lambda r: (-r[0], r[1]))
                               if rise > 0)
            ctx.ff8.remove_magic(sid, excess, prefer=prefer)
            logger.info(f"Checks-only magic: repossessed {excess} "
                        f"{name} (stock {total} > cap {total - excess})")


def track_battle(ctx: FF8Context):
    """Runs every tick. in_battle() spans real combat (module 3) plus the
    victory/results phase (POST_BATTLE pulse). Confirmed live 2026-08-28:
    combat = module 3 / POST_BATTLE 0; a win passes through module 100 -> 4
    with POST_BATTLE=1; a wipe or escape never raises POST_BATTLE. So a win
    is credited only when the results flag was seen and the party was not
    wiped — an escape ends the battle with neither, and gets no credit.
    `party_alive_seen` guards against stale battle memory at start."""
    # A battle STARTS only in module 3; POST_BATTLE alone merely extends one
    # already in progress through the 100 -> 4 results phase. The results byte
    # also pulses outside combat (a Triple Triad game logged "Battle won:
    # encounter 514" — the stale world-map id — over and over, 2026-09-25),
    # which would credit a stale boss id and arm DeathLink/assist for a card game.
    # Once active, the battle continues through every battle module (a win
    # can pass 3 -> 5 -> 100 -> 4 with the results flag still down on the
    # 5 tick: live 2026-09-30, a real win was logged "escaped" and lost its
    # credit) as well as through the results flag.
    module = ctx.ff8.read_u16(memory.MODULE_DISPATCH)
    fighting = (module == memory.MODULE_BATTLE
                or (ctx.battle_active and (module in MOMENT_BATTLE_MODULES
                                           or ctx.ff8.read_u8(memory.POST_BATTLE) != 0)))
    if fighting:
        ctx.battle_since_safe = True
        if not ctx.battle_active:
            # FIELD_ID keeps the screen a fight was started from (as it does
            # through a card game); read once, at the start
            ctx.battle_field = ctx.ff8.field_id()
        ctx.last_encounter = ctx.ff8.encounter_id()
        if ctx.ff8.battle_results():
            ctx.results_seen = True
        present = [(cur, mx) for cur, mx in ctx.ff8.ally_hps() if mx > 0]
        if any(cur > 0 for cur, _ in present):
            ctx.party_alive_seen = True
            ctx.battle_wiped = False
        elif present and ctx.party_alive_seen and not ctx.ff8.battle_won_phase():
            # Zero HP in the victory phase is not a wipe: the engine already
            # decided the fight (a DeathLink landing on the killing blow
            # zeroes the party but the win still plays out).
            ctx.battle_wiped = True
    elif ctx.battle_active:
        if ctx.battle_wiped:
            ctx.last_battle_outcome = "lost"
            logger.info(f"Battle lost: encounter {ctx.last_encounter} (no win credit)")
        elif ctx.results_seen:
            ctx.last_battle_outcome = "won"
            ctx.won_encounters.add(ctx.last_encounter)
            ctx.won_fights.add((ctx.last_encounter, ctx.battle_field))
            logger.info(f"Battle won: encounter {ctx.last_encounter}")
        else:
            ctx.last_battle_outcome = "escaped"
            logger.info(f"Battle exited without results (escaped?): "
                        f"encounter {ctx.last_encounter} (no win credit)")
        ctx.party_alive_seen = False
        ctx.battle_wiped = False
        ctx.results_seen = False
    ctx.battle_active = fighting


async def handle_deathlink(ctx: FF8Context):
    """Runs every tick after track_battle (which maintains battle_wiped). Sends a
    DeathLink on a party wipe and applies received DeathLinks by zeroing party
    HP. A received death is retired ONLY once a wipe was actually observed: a
    battle that ends any other way (the last enemy dies first, an escape, the
    death arriving in the results screen) leaves it pending for the next fight,
    so it cannot be dodged by winning fast or by Phoenix Downs on the field
    (both reported live, 2026-09-10). A wipe we caused ourselves is not echoed
    back."""
    if "DeathLink" not in ctx.tags:
        return
    if not ctx.battle_active:
        if ctx.deathlink_battle_seen and ctx.pending_deathlink:
            if ctx.deathlink_received_this_battle and ctx.last_battle_outcome != "won":
                # Armed (we were zeroing HP) and the battle ended as anything
                # but a win: that is the game over, even if no tick caught
                # the all-zero party before the module left combat.
                ctx.pending_deathlink = False
                logger.info("DeathLink: delivered (battle ended in a loss)")
            else:
                # Not wiped: the enemy died first, or the death arrived in
                # the victory phase. It applies to the next fight.
                logger.info("DeathLink: pending; applies to the next battle")
        ctx.deathlink_battle_seen = False
        ctx.death_sent_this_battle = False
        ctx.deathlink_received_this_battle = False
        return
    ctx.deathlink_battle_seen = True

    if ctx.pending_deathlink or ctx.deathlink_received_this_battle:
        if ctx.ff8.battle_won_phase():
            # Victory transition/results: the fight is decided. A kill here only
            # sends the party to the field at 0 HP; keep it for the next fight.
            return
        if not ctx.party_alive_seen:
            # Battle intro: the ally structs are stale until init fills them.
            return
        # Re-assert the wipe EVERY tick for the rest of the battle: writes
        # during the intro land in stale structs that battle init overwrites,
        # and reading our own zeros back is no proof the engine saw them
        # (observed live 2026-08-28, twice).
        if not ctx.deathlink_received_this_battle:
            ctx.deathlink_received_this_battle = True
            logger.info("DeathLink: received; wiping party until the battle ends")
        ctx.ff8.kill_party()
        if ctx.pending_deathlink and ctx.battle_wiped:
            ctx.pending_deathlink = False   # track_battle saw the wipe: delivered
            logger.info("DeathLink: delivered (party wiped)")
        return

    if ctx.battle_wiped and not ctx.death_sent_this_battle:
        ctx.death_sent_this_battle = True
        name = ctx.player_names.get(ctx.slot, "The party")
        await ctx.send_death(f"{name}'s party fell in battle.")
        logger.info("DeathLink: party wipe sent")


async def publish_area(ctx: FF8Context):
    """Publish the party's current map area to AP data storage so the tracker
    pack can follow the player (it activates the matching world-map area tab).
    MISC2.location is the save-preview location id; ids that don't pin the
    party to one area (trains, chocobo forests) map to nothing and keep the
    last published area."""
    area = AREA_BY_LOCATION.get(ctx.ff8.location_id())
    if area is not None and area != ctx.sent_area:
        ctx.sent_area = area
        await ctx.send_msgs([{
            "cmd": "Set",
            "key": f"ff8_area_{ctx.team}_{ctx.slot}",
            "default": "",
            "want_reply": False,
            "operations": [{"operation": "replace", "value": area}],
        }])
    await publish_field(ctx)
    await publish_moment(ctx)


async def publish_moment(ctx: FF8Context):
    """Publish the true story moment (data storage keeps the highest) so the
    tracker pack opens story chapters as the game reaches them. It used to
    infer the chapter from checked locations, and a card won early (its
    region errs late) put Winhill in logic on Disc 1 (Discord, 2026-10-20).
    Not while a story jump is held, nor during Laguna's first dream."""
    if ctx.story_hold or not ctx.ff8.is_safe():
        return
    moment = moment_true(ctx)
    if moment == ctx.sent_moment or dream_rewind(ctx.ff8, moment):
        return
    ctx.sent_moment = moment
    await ctx.send_msgs([{
        "cmd": "Set",
        "key": f"ff8_moment_{ctx.team}_{ctx.slot}",
        "default": 0,
        "want_reply": False,
        "operations": [{"operation": "max", "value": moment}],
    }])


def field_token(module: int, field_id: int) -> int | None:
    """What the tracker needs to pick a floor-plan tab: the field id while on
    a field screen, -1 on the world map, nothing elsewhere (battle, menu,
    title) so the last value stands."""
    if module == memory.MODULE_FIELD:
        return field_id
    if module == memory.MODULE_WORLDMAP:
        return -1
    return None


async def publish_field(ctx: FF8Context):
    """Publish the screen the party stands on (see field_token) so the pack
    can open that town's floor-plan tab, or the area map on the world map."""
    token = field_token(ctx.ff8.read_u16(memory.MODULE_DISPATCH), ctx.ff8.field_id())
    if token is None or token == ctx.sent_field:
        return
    ctx.sent_field = token
    await ctx.send_msgs([{
        "cmd": "Set",
        "key": f"ff8_field_{ctx.team}_{ctx.slot}",
        "default": -1,
        "want_reply": False,
        "operations": [{"operation": "replace", "value": token}],
    }])


async def send_goal(ctx: FF8Context):
    await ctx.send_msgs([{"cmd": "StatusUpdate", "status": ClientStatus.CLIENT_GOAL}])
    ctx.finished_game = True
    ctx.goal_sent = True


async def track_goal(ctx: FF8Context):
    """Goal detection. Omega goal: Omega Weapon (enc 462) victory via the
    standard battle tracker. Ultimecia goal: the endgame state machine ported
    from FF8Autosplitter.asl — on the final-battle field (573), phases advance
    via her three HP pools; FINAL_BLOW 0->1 in the last phase is the kill.
    (The edea goal is story-state-based and lives in track_story_goal, behind
    detect_checks' foreign-save guards.)"""
    if ctx.goal_sent:
        return
    if ctx.slot_data.get("goal") == GOAL_EDEA:
        return
    if ctx.slot_data.get("goal") == GOAL_OMEGA:
        if ENC_OMEGA in ctx.won_encounters:
            logger.info("Omega Weapon defeated — sending goal!")
            await send_goal(ctx)
        return
    field = ctx.ff8.field_id()
    p1m = ctx.ff8.read_u32(memory.ENEMY_HP_P1M)
    final = ctx.ff8.read_u8(memory.FINAL_BLOW)
    try:
        if field == memory.ULTIMECIA_FIELD:
            if ctx.prev_field != memory.ULTIMECIA_FIELD:
                ctx.ult_phase = 0
            if ctx.ult_phase == 0 and p1m > 0 and ctx.prev_p1m == 0:
                ctx.ult_phase = 1
                logger.info("Final battle: phase 1")
            if ctx.ult_phase == 1 and ctx.ff8.read_u32(memory.ENEMY_HP_P2) > 1000:
                ctx.ult_phase = 2
                logger.info("Final battle: phase 2")
            if ctx.ult_phase == 2 and ctx.ff8.read_u32(memory.ENEMY_HP_P3) > 1000:
                ctx.ult_phase = 3
                logger.info("Final battle: phase 3")
            if ctx.ult_phase == 3 and final == 1 and ctx.prev_final == 0:
                logger.info("Ultimecia defeated (killing blow) — sending goal!")
                await send_goal(ctx)
        if ctx.ult_phase == 3 and not ctx.goal_sent and not ctx.ff8.in_battle():
            # The final battle cannot be escaped, so leaving it alive == won.
            # FINAL_BLOW proved unreliable live 2026-08-28 (reads garbage,
            # missed the kill); battle-exit-alive is poll-rate-proof. Post-
            # battle ally structs keep end-of-battle HPs: zeros mean a wipe.
            if any(cur > 0 for cur, mx in ctx.ff8.ally_hps() if mx > 0):
                logger.info("Ultimecia defeated (final battle exited alive) "
                            "— sending goal!")
                await send_goal(ctx)
            else:
                logger.info("Final battle ended in a wipe; goal not sent.")
            ctx.ult_phase = -1
    finally:
        ctx.prev_field = field
        ctx.prev_p1m = p1m
        ctx.prev_final = final


async def track_story_goal(ctx: FF8Context):
    """Edea goal: won the moment the game moment reaches 392 (stamped right
    after the parade battle; a lost fight is a game over, so the counter never
    advances without the win). State-based like the story checks — offline
    catch-up counts. Must only run on a tick detect_checks has vetted: the
    same story read from a foreign library save past Disc 1 would fake a win,
    and the freeze guards live there."""
    if ctx.goal_sent or ctx.slot_data.get("goal") != GOAL_EDEA or ctx.save_frozen:
        return
    if ctx.story_hold:
        return      # a later-disc scene wrote the moment, not the parade win
    if moment_true(ctx) >= EDEA_GOAL_MOMENT:
        logger.info("Sorceress Edea defeated at the parade — sending goal!")
        await send_goal(ctx)


def trigger_satisfied(ctx: FF8Context, kind: str, value, snap: memory.SavemapSnapshot,
                      gf_flags: list[bool], item_counts: dict[int, int]) -> bool:
    if kind == "story":
        if ctx.story_hold and value > ctx.story_hold[0]:
            return False            # past a held story jump (check_story_jump)
        return snap.game_moment() >= value
    if kind == "boss":
        return value in ctx.won_encounters
    if kind == "boss_at":
        # a boss whose encounter id is reused on several screens: the win
        # counts only on one of FIELDS
        enc, fields = value
        return any((enc, f) in ctx.won_fights for f in fields)
    if kind == "gf_flag":
        # rising edge not caused by our own write = the vanilla game granted it
        return (gf_flags[value] and not ctx.prev_gf_flags[value]
                and value not in ctx.ap_set_gf_flags)
    if kind == "item":
        count = item_counts.setdefault(value, snap.count_item(value))
        return count > ctx.prev_item_counts.get(value, 0)
    if kind == "item_gone":
        # Count fell without us removing it = the player used the item. Our own
        # interceptions update prev via item_counts in the same tick, so they
        # never look like a use.
        count = item_counts.setdefault(value, snap.count_item(value))
        return count < ctx.prev_item_counts.get(value, 0)
    if kind == "item_used_in_battle":
        # The count fell across a battle: the item was used in the fight
        # (refining or selling it happens in a menu, with no battle between
        # two check passes). Phoenix: the dream bit cannot rise for a player
        # who already holds the multiworld's GF Phoenix.
        count = item_counts.setdefault(value, snap.count_item(value))
        return ctx.battle_since_safe and count < ctx.prev_item_counts.get(value, 0)
    if kind == "boss_after":
        # ENC won this session with another check already credited:
        # Gilgamesh only turns up at the Disc 3 Seifer fight for a party that
        # earned Odin, and the vanilla Odin behind that check is taken back.
        enc, id_offset = value
        other = BASE_ID + id_offset
        return (enc in ctx.won_encounters
                and (other in ctx.checked_locations or other in ctx.locations_checked))
    if kind == "draw":
        # Nonzero state = drawn (possibly while offline; states start 0 at new
        # game). A point that refilled to Full before we ever saw it nonzero is
        # simply caught the next time the player draws it.
        return snap.draw_states()[value] != 0
    if kind == "tt_wins":
        return snap.read_u16(memory.TT_WINS) >= value
    if kind == "cc_win":
        # a card game won (TT_WINS rose since the last safe tick) in this CC
        # member's field, after their reveal dialogue set the flag. Card games
        # are unsafe ticks, so the field is checked before and after the game.
        fields, offset, mask = value
        prev = ctx.prev_tt_wins
        return (prev is not None and snap.read_u16(memory.TT_WINS) > prev
                and (snap.read_u8(offset) & mask) == mask
                and (ctx.ff8.field_id() in fields or ctx.prev_tt_field in fields))
    if kind == "flag_bit":
        offset, mask = value
        return (snap.read_u8(offset) & mask) == mask
    if kind == "popcount16_ge":
        offset, n = value
        return snap.read_u16(offset).bit_count() >= n
    if kind == "dream_flag":
        # Per-bit rising edge on the cameo-GF byte, ignoring bits we set
        # ourselves. Evaluated bit by bit (not mask-wide) so a multi-bit mask
        # like Odin's (Odin|Gilgamesh: Gilgamesh replaces Odin and clears his
        # bit, but implies he was earned) still fires on the vanilla bit even
        # when the multiworld granted the other one.
        byte = snap.read_u8(memory.DREAM_FLAGS)
        rising = byte & ~ctx.prev_dream_flags & value & ~ctx.ap_set_dream_bits
        return rising != 0
    if kind == "item_own":
        # non-intercepting: the magazine stays in the inventory
        return snap.count_item(value) > 0
    if kind == "u8_ge":
        offset, n = value
        return snap.read_u8(offset) >= n
    if kind == "u16_ge":
        offset, n = value
        return snap.read_u16(offset) >= n
    if kind == "u32_ge":
        offset, n = value
        return snap.read_u32(offset) >= n
    if kind == "kills_ge":
        return snap.kills_total() >= value
    if kind == "popcount_ge":
        # total set bits across LEN bytes: magics-drawn / enemies-scanned
        # ladders (bit-order agnostic, like popcount16_ge but arbitrary width)
        offset, length, n = value
        return sum(b.bit_count() for b in snap.read_bytes(offset, length)) >= n
    if kind == "byteflag_ge":
        # count of bytes in [OFF, OFF+LEN) with all MASK bits set >= n:
        # chocobo-forests solved ladder (7 quest vars, 0x80 = solved)
        offset, length, mask, n = value
        return sum(1 for b in snap.read_bytes(offset, length)
                   if b & mask == mask) >= n
    if kind == "bits_ge":
        # popcount of (u32 at offset & mask) >= n: castle-seal ladder (u8
        # bitmask, mask 0xFF)
        offset, mask, n = value
        return (snap.read_u32(offset) & mask).bit_count() >= n
    if kind == "weapon":
        # the character holds a weapon in lo..hi: weapon remodels
        char, lo, hi = value
        return lo <= snap.char_weapon(char) <= hi
    if kind == "bits_clear":
        # every one of LEN bytes has all MASK bits clear: TT Random-rule
        # abolition (virgin rule bytes carry the bit; spreading only adds
        # bits, so clear == abolished). The moment gate is insurance against
        # a hypothetically not-yet-initialized savemap reading as all-zero
        # right at New Game — no abolition is possible before Fire Cavern.
        offset, length, mask = value
        if snap.game_moment() < 20:
            return False
        return all((b & mask) == 0 for b in snap.read_bytes(offset, length))
    if kind == "cards_seen_range":
        # >= n of the COUNT common-card bytes from TTCARDS+START carry the
        # bit-7 "obtained once" flag (card-level sets; refining-proof)
        start, count, n = value
        raw = snap.read_bytes(memory.TT_CARDS + start, count)
        return sum(1 for b in raw if b & memory.TT_CARD_SEEN) >= n
    if kind == "cards_owned":
        return snap.unique_cards_owned() >= value
    if kind == "bits_all":
        # every bit of MASK set across LEN bytes (little-endian): a GF's full
        # 22-ability learn list in its completeAbilities mask
        offset, length, mask = value
        raw = int.from_bytes(snap.read_bytes(offset, length), "little")
        return (raw & mask) == mask
    if kind == "gf_abilities_ge":
        # abilities learned beyond each GF's new-game default, summed
        return snap.gf_abilities_learned_total() >= value
    return False


BULK_GATE = 8   # >= this many checks in one tick from an unstamped save = held


def _freeze(ctx: FF8Context, reason: str) -> None:
    ctx.save_frozen = reason
    if ctx.last_freeze_log != reason:
        ctx.last_freeze_log = reason
        logger.warning(f"HOLDING this save: {reason}")


def _thaw(ctx: FF8Context) -> None:
    if ctx.last_freeze_log:
        logger.info("Campaign save active again — resuming normal tracking.")
        ctx.last_freeze_log = None


# Trigger kinds read straight from save state (they can fire for progress
# made while the client was closed), as opposed to edges the client must see.
STATE_TRIGGER_KINDS = ("story", "draw", "tt_wins", "flag_bit", "popcount16_ge",
                       "item_own", "u8_ge", "u16_ge", "u32_ge", "kills_ge", "bits_ge",
                       "weapon", "popcount_ge", "byteflag_ge", "bits_clear",
                       "cards_seen_range", "cards_owned", "bits_all",
                       "gf_abilities_ge")


def _bulk_gated(ctx: FF8Context, count: int, header_ours: bool) -> bool:
    """Hold a suspicious mass of checks: >= BULK_GATE at once from a save this
    campaign never stamped is a foreign/library save until the player says
    otherwise. Genuine offline catch-up (hours played without the client)
    trips this exactly once — /ff8adopt sends the held checks."""
    if count < BULK_GATE or header_ours:
        return False
    if ctx.adopt_confirmed:
        ctx.adopt_confirmed = False
        logger.info(f"/ff8adopt: accepting this save — sending {count} "
                    "held catch-up checks.")
        ctx.magic_expected = None   # its stock is the new checks-only baseline
        return False
    _freeze(ctx, f"it would send {count} checks at once but was never part of "
                 "this campaign (no AP header). If this is your real progress "
                 "(played offline), run /ff8adopt to send them; otherwise load "
                 "a campaign save.")
    return True


# A story beat ends by stamping the next beat's start, so normal play crosses
# at most one beat start between two vetted ticks. A field script reached out
# of order (an early-Ragnarok landing in Timber before Dollet, Edea's House
# on Disc 1) writes its own much later moment: 2026-09-29 one Timber scene
# sent Fire Cavern, Dollet, SeeD Graduation and Laguna Dream 1 in one tick,
# and Edea's House, the FH welcome and the Dobe talk each ended an Edea-goal
# game.
STORY_JUMP_BEATS = 2


def beats_crossed(lo: int, hi: int) -> int:
    return sum(1 for start in BEAT_START_MOMENT.values() if lo < start <= hi)


# Laguna's first dream opens in Timber Forest with the moment rewound to 22
# (library saves ecm-kiros/ecm-ward slot2_save08: moment 22, dream bit up,
# gil 3000), and picks up again at 216 on the way into Deling City. Read as
# plain numbers that is 205 -> 22 -> 216, a three-beat "jump": v0.9.0 held the
# story checks and the Edea goal of everyone who played the dream with the
# client attached (reported 2026-10-04). No other dream rewinds the moment
# (290, 395, 1220 and 1750 in the library).
DREAM1_REWIND_MOMENT = 22
DREAM1_TRAIN_MOMENT = 205       # the dream starts on the Timber train
DREAM1_END_MOMENT = 233


def dream_rewind(mem, moment: int) -> bool:
    """The moment is the first dream's rewound value, not a place in the story.
    `mem` is the live game or a snapshot."""
    return (moment < DREAM1_TRAIN_MOMENT
            and bool(mem.read_u8(memory.DREAM_FLAGS) & memory.DREAM_ACTIVE))


def check_story_jump(ctx: FF8Context, moment: int) -> None:
    """Every vetted detect tick, with the TRUE moment. Holds story checks past
    the jump's start (trigger_satisfied) and the Edea goal while a jump is
    held. Only consecutive ticks of one loaded save are compared: attach and
    any save load (track_save_load) reset the baseline, so loading a later
    save or offline catch-up is never a jump. A held jump lifts by itself when
    a save from before it is loaded, or by /ff8keepstory."""
    if dream_rewind(ctx.ff8, moment):
        return      # keep the pre-dream baseline (none, on a load inside the dream)
    prev, ctx.story_prev_moment = ctx.story_prev_moment, moment
    if ctx.story_hold:
        frm, to = ctx.story_hold
        if frm == DREAM1_REWIND_MOMENT and DREAM1_TRAIN_MOMENT < to < DREAM1_END_MOMENT:
            # a hold v0.9.0 recorded for the dream; only its fields write 206..232
            logger.info("Story hold lifted: it came from Laguna's first dream, "
                        "not a real jump. Story checks count normally again.")
        elif moment <= frm:
            logger.info(f"Story jump hold lifted: this save is from before it "
                        f"(moment {moment}); story checks count normally again.")
        elif ctx.story_hold_accept:
            logger.info(f"/ff8keepstory: accepting the story jump {frm} -> {to}.")
        else:
            return
        ctx.story_hold = None
        ctx.story_hold_accept = False
        ctx.save_sidecar()
        return
    if prev is None or moment <= prev or beats_crossed(prev, moment) < STORY_JUMP_BEATS:
        return
    ctx.story_hold = (prev, moment)
    ctx.save_sidecar()
    logger.warning(
        f"Story jumped from moment {prev} to {moment} in one step — a later-disc "
        "scene played out of order (usually a town reached early by Ragnarok). "
        f"Story checks past {prev} and the goal are HELD. Best fix: reload a save "
        "from before you entered. To keep playing from here instead, run "
        "/ff8keepstory.")


def _drawn_bit(snap: memory.SavemapSnapshot, spell_id: int) -> bool:
    return bool(snap.read_u8(memory.MAGIC_DRAWN + (spell_id - 1) // 8)
                >> ((spell_id - 1) % 8) & 1)


def _write_drawn_bit(ctx: FF8Context, snap: memory.SavemapSnapshot, spell_id: int,
                     on: bool) -> None:
    """Set or clear a spell's drawn-once bit in live memory AND in this tick's
    snapshot, so the triggers evaluated below already see the new value."""
    addr = memory.MAGIC_DRAWN + (spell_id - 1) // 8
    mask = 1 << ((spell_id - 1) % 8)
    cur = ctx.ff8.read_u8(addr)
    ctx.ff8.write_u8(addr, cur | mask if on else cur & ~mask)
    buf = bytearray(snap.buf)
    pos = addr - memory.SAVEMAP_BASE
    buf[pos] = buf[pos] | mask if on else buf[pos] & ~mask
    snap.buf = bytes(buf)


def slot_spell(ctx: FF8Context, slot: int) -> int:
    """Spell id a draw-point slot gives, from the exe's live table (Maelstrom
    shuffles it) or the vanilla one."""
    defs = ctx.draw_point_defs or memory.DRAW_POINT_DEFS_VANILLA
    return defs[slot] & memory.DRAW_POINT_SPELL_MASK if slot < len(defs) else 0


def resolve_pending_draws(ctx: FF8Context, snap: memory.SavemapSnapshot) -> None:
    """Keep magic_drawn_once (First Draw, the magic-kinds ladder) in step with
    real draws.

    The game writes that bitmask only in battle (FF8_EN.exe): on Draw -> Cast,
    when anyone casts with the Magic command (enemies too, until
    apply_code_patches stops that), and at battle start and end for every
    spell the active party holds (0x48B7E0, 0x48B8B0). Nothing else references
    it, so a draw point or a refine sets no bit; it appears at the next
    battle, and only if the spell is still in the party's stock then. Under
    checks-only the clamp takes drawn stock above the cap back first, so the
    bit never came.

    So the client sets the bit itself on a real draw, seen on a safe tick:
    a draw point giving the spell was drawn (its state rose), or the party's
    stock of it rose (a draw, a refine). The client's own grants are not
    rises: grant_items moves the baseline past them. Stock that reappears as
    a Laguna dream starts or ends is not a rise either.

    Spells the multiworld granted while their bit was clear are pending: the
    battle sweep sets their bit for our stock, which is housekeeping and is
    cleared. Pending used to resolve only when the bit rose on the same tick
    as the draw, which never happens for a draw point or a refine (Discord,
    2026-10-17: First Draw: Flare could not be earned)."""
    totals = snap.magic_totals()
    states = snap.draw_states()
    dream = bool(snap.read_u8(memory.DREAM_FLAGS) & memory.DREAM_ACTIVE)
    prev_totals = ctx.magic_prev_totals
    prev_states = ctx.draw_states_prev
    prev_dream = ctx.magic_prev_dream
    ctx.magic_prev_totals = totals
    ctx.draw_states_prev = states
    ctx.magic_prev_dream = dream
    drawn: set[int] = set()
    if prev_states is not None:
        drawn |= {slot_spell(ctx, i) for i, (a, b) in enumerate(zip(states, prev_states))
                  if a > b}
    if prev_totals is not None and dream == prev_dream:
        drawn |= {sid for sid, qty in totals.items() if qty > prev_totals.get(sid, 0)}
    if ctx.sweeps_off and ctx.sweep_clean:
        # No sweep runs any more and the leftovers were cleared: a bit that
        # is up on a granted-but-undrawn spell was put there by Draw -> Cast.
        drawn |= {spell for spell in ctx.magic_pending if _drawn_bit(snap, spell)}
    ctx.sweep_clean = ctx.sweeps_off
    drawn = {sid for sid in drawn if 1 <= sid <= memory.MAGIC_DRAWN_LEN * 8}
    resolved = drawn & ctx.magic_pending
    for spell in sorted(drawn):
        if not _drawn_bit(snap, spell):
            _write_drawn_bit(ctx, snap, spell, True)
    for spell in sorted(resolved):
        logger.info(f"{SPELL_NAMES.get(spell, spell)}: drawn for real -> "
                    "First Draw can count")
    for spell in sorted(ctx.magic_pending - resolved):
        if _drawn_bit(snap, spell):
            _write_drawn_bit(ctx, snap, spell, False)
    if resolved:
        ctx.magic_pending -= resolved
        ctx.save_sidecar()


def apply_code_patches(ctx: FF8Context) -> None:
    """On attach: stop the Magic command marking a spell drawn-once when an
    enemy casts it (memory.MAGIC_CAST_DRAWN_CALL). The bytes are checked
    first; a build or a mod that changed them is left alone, and said once."""
    try:
        result = ctx.ff8.patch_code(memory.MAGIC_CAST_DRAWN_CALL,
                                    memory.MAGIC_CAST_DRAWN_CALL_BYTES, memory.NOP5)
    except Exception as e:
        result = f"failed ({type(e).__name__})"
    if result in ("patched", "already"):
        logger.debug("First Draw: enemy casts no longer mark spells drawn (%s)", result)
    else:
        logger.warning("First Draw: could not patch FF8_EN.exe (%s), so a spell an "
                       "enemy casts at you may still count as drawn.", result)
    # The battle sweeps (memory.MAGIC_SWEEP_PATCHES): both or neither.
    ctx.sweeps_off = ctx.sweep_clean = False
    try:
        sites = memory.MAGIC_SWEEP_PATCHES
        current = [ctx.ff8.read_bytes(offset, len(vanilla)) for offset, vanilla, _ in sites]
        if all(cur in (vanilla, patched)
               for cur, (_, vanilla, patched) in zip(current, sites)):
            for offset, vanilla, patched in sites:
                ctx.ff8.patch_code(offset, vanilla, patched)
            ctx.sweeps_off = True
            result = "patched"
        else:
            result = "mismatch"
    except Exception as e:
        result = f"failed ({type(e).__name__})"
    if ctx.sweeps_off:
        logger.debug("First Draw: battle sweeps off (%s)", result)
    else:
        logger.warning("First Draw: could not patch FF8_EN.exe (%s). Spells sent by "
                       "the multiworld count as drawn only once you stock more "
                       "of them or empty a draw point; Draw -> Cast will not "
                       "count for those.", result)


def maintain_draw_point_patches(ctx: FF8Context) -> None:
    """Runs every connected tick; acts once per attach and slot. With field
    draw point checks on, anyone holding the Draw command can take a field
    draw point even when they can't stock another copy of its spell
    (memory.DRAW_POINT_PATCHES): they get 0 copies, the point drains and the
    check sends. A slot without those checks gets the vanilla bytes back (a
    second seed in the same game process). Both sites are checked before
    either is written, so a mod that owns one leaves the game vanilla."""
    want = bool(ctx.slot_data.get("draw_point_checks"))
    if ctx.draw_patches_on == want:
        return
    ctx.draw_patches_on = want
    sites = memory.DRAW_POINT_PATCHES
    try:
        current = [ctx.ff8.read_bytes(offset, len(vanilla))
                   for offset, vanilla, _ in sites]
        if any(cur not in (vanilla, patched)
               for cur, (_, vanilla, patched) in zip(current, sites)):
            result = "mismatch"
        else:
            for offset, vanilla, patched in sites:
                old, new = (vanilla, patched) if want else (patched, vanilla)
                ctx.ff8.patch_code(offset, old, new)
            result = "patched" if want else "restored"
    except Exception as e:
        result = f"failed ({type(e).__name__})"
    if result in ("patched", "restored"):
        logger.debug("Draw points: full party members can drain a point (%s)", result)
    elif want:
        logger.warning("Draw points: could not patch FF8_EN.exe (%s). A party member "
                       "who already holds 100 of a draw point's spell can't take its "
                       "check; give Draw to someone with room for it.", result)


def _remember_tt(ctx: FF8Context, snap: memory.SavemapSnapshot) -> None:
    ctx.prev_tt_wins = snap.read_u16(memory.TT_WINS)
    ctx.prev_tt_field = ctx.ff8.field_id()


async def detect_checks(ctx: FF8Context) -> list[int]:
    """Read the savemap (one snapshot per tick — every trigger sees the same
    instant) and return newly completed location IDs, suppressing vanilla
    rewards as we go."""
    new_checks: list[int] = []
    snap = snapshot_true(ctx)
    moment = snap.game_moment()
    expected = expected_gf_indices(ctx)
    gf_flags = [snap.gf_unlocked(i) for i in range(len(GF_ORDER))]
    item_counts: dict[int, int] = {}

    # --- Foreign-save guard #1: a save stamped by a DIFFERENT seed+slot
    # (test seeds, other campaigns). The 2026-08-31 incident: the fresh
    # campaign's client connected while the previous seed's test save was
    # still loaded and fired 6 checks + revoked 4 GFs before the player ever
    # played. A wrong fingerprint is definitive — freeze, touch nothing.
    hdr_magic = snap.read_u16(memory.AP_STATE_MAGIC_OFF) == memory.AP_STATE_MAGIC
    ctx.save_frozen = None
    if hdr_magic and not fingerprint_ok(ctx, snap.read_u32(memory.AP_STATE_FINGERPRINT_OFF)):
        if ctx.adopt_confirmed:
            ctx.adopt_confirmed = False
            logger.info("/ff8adopt: claiming this save for the campaign — its "
                        "old AP header is discarded; delivery restarts from 0.")
            ctx.ff8.write_u16(memory.AP_STATE_MAGIC_OFF, 0)
            ctx.prev_gf_flags = None   # re-baseline as an adopted save
            ctx.magic_expected = None
            return []
        _freeze(ctx, "it belongs to a DIFFERENT AP campaign (header fingerprint "
                     f"0x{snap.read_u32(memory.AP_STATE_FINGERPRINT_OFF):08X} != "
                     f"ours 0x{ctx.save_fingerprint:08X}). No checks sent, no "
                     "items granted. Load a campaign save, or /ff8adopt to "
                     "claim this one.")
        return []
    resolve_pending_draws(ctx, snap)   # after the guard: it may write a bit
    check_story_jump(ctx, moment)      # before any story trigger is evaluated

    if ctx.prev_gf_flags is None:
        # First safe tick after (re)attach: record a baseline. Offline catch-up: an
        # unchecked GF location whose flag is set without the multiworld having sent
        # that GF means the vanilla game granted it while we weren't watching.
        if ctx.applied_item_count > 0 and moment + 200 < ctx.max_moment:
            logger.warning(
                f"This save (moment {moment}) is well behind the furthest point this "
                f"slot has reached (moment {ctx.max_moment}). GFs and key items will "
                "self-heal, but already-applied consumables (gil/item packs) are not "
                "re-granted on an older or fresh save.")
        ctx.prev_gf_flags = gf_flags
        ctx.prev_dream_flags = snap.read_u8(memory.DREAM_FLAGS)
        _remember_tt(ctx, snap)
        ctx.prev_item_counts = {
            v: snap.count_item(v)
            for loc in LOCATION_TABLE for k, v in loc.triggers
            if k in ("item", "item_gone", "item_used_in_battle")
        }
        # Offline catch-up for cameo-GF checks: bit set, unchecked, not granted
        # by the multiworld -> the vanilla game granted it while we were away.
        expected_dream = expected_dream_mask(ctx)
        for loc in LOCATION_TABLE:
            loc_id = BASE_ID + loc.id_offset
            for k, v in loc.triggers:
                if (k == "dream_flag" and loc_id in ctx.missing_locations
                        and loc_id not in ctx.locations_checked
                        and (ctx.prev_dream_flags & v & ~expected_dream
                             & ~ctx.ap_set_dream_bits)):
                    new_checks.append(loc_id)
        # Any gf_flag trigger counts (not just the location's own GF): the
        # study panels fire on their sibling's vanilla flag, so a panel read
        # with one of the pair precollected still credits both while offline.
        gf_catchup = [
            (BASE_ID + loc.id_offset, loc.gf) for loc in LOCATION_TABLE
            if (loc.gf is not None
                and BASE_ID + loc.id_offset in ctx.missing_locations
                and BASE_ID + loc.id_offset not in ctx.locations_checked
                and any(k == "gf_flag" and gf_flags[v] and v not in expected
                        and v not in ctx.ap_set_gf_flags
                        for k, v in loc.triggers))
        ]
        # Foreign-save guard #2 (baseline): a headerless save that would
        # catch-up a pile of checks at first sight is held for /ff8adopt.
        # Count the state checks the NEXT tick would send too: this tick's
        # item grant stamps our header, after which the mid-session gate sees
        # "our" save and waves them all through (live 2026-10-02: an
        # unstamped Disc 1 save sent 4 GF checks here, then ~30 the tick after).
        pending_state = 0
        if not hdr_magic:
            pending_state = sum(
                1 for loc in LOCATION_TABLE
                if BASE_ID + loc.id_offset in ctx.missing_locations
                and BASE_ID + loc.id_offset not in ctx.locations_checked
                and any(k in STATE_TRIGGER_KINDS
                        and trigger_satisfied(ctx, k, v, snap, gf_flags, {})
                        for k, v in loc.triggers))
        if _bulk_gated(ctx, len(new_checks) + len(gf_catchup) + pending_state, hdr_magic):
            ctx.prev_gf_flags = None   # keep re-baselining until adopted
            return []
        for loc_id, gf in gf_catchup:
            new_checks.append(loc_id)
            if gf in expected or gf in ctx.ap_set_gf_flags or not gf_flags[gf]:
                continue   # sibling-triggered: this GF is ours, keep it
            ctx.ff8.set_gf_unlocked(gf, False)
            ctx.prev_gf_flags[gf] = False
            logger.info(f"Offline catch-up: vanilla GF {GF_ORDER[gf]} "
                        "intercepted -> check sent")
        ctx.battle_since_safe = False
        _thaw(ctx)
        return new_checks

    satisfied: list[tuple] = []
    # RETIRED_LOCATIONS: only an older seed still lists them as missing
    for loc in (*LOCATION_TABLE, *RETIRED_LOCATIONS):
        loc_id = BASE_ID + loc.id_offset
        if loc_id in ctx.locations_checked or loc_id not in ctx.missing_locations:
            continue
        if any(trigger_satisfied(ctx, k, v, snap, gf_flags, item_counts)
               for k, v in loc.triggers):
            satisfied.append((loc, loc_id))

    # Foreign-save guard #2 (mid-session): a load-menu switch to a headerless
    # library save fires state triggers on the very next tick — gather first,
    # gate, and only then touch the game, so a held tick has no side effects
    # and prev_* baselines stay those of the real campaign save.
    if _bulk_gated(ctx, len(satisfied), hdr_magic):
        return []

    for loc, loc_id in satisfied:
        new_checks.append(loc_id)
        if loc in RETIRED_LOCATIONS:
            logger.info(f"{loc.name} cannot be reached in the game and newer seeds "
                        "no longer have it: its item is sent now")
        if loc.gf is not None and loc.gf not in expected and gf_flags[loc.gf]:
            ctx.ff8.set_gf_unlocked(loc.gf, False)
            gf_flags[loc.gf] = False
            logger.info(f"Vanilla GF {GF_ORDER[loc.gf]} intercepted -> check sent")
        for k, v in loc.triggers:
            if k == "item":
                ctx.ff8.remove_item(v)
                item_counts[v] = 0
                logger.info(f"Vanilla item {v} intercepted -> check sent")

    ctx.prev_gf_flags = gf_flags
    ctx.prev_item_counts.update(item_counts)
    ctx.prev_dream_flags = snap.read_u8(memory.DREAM_FLAGS)
    ctx.battle_since_safe = False
    _remember_tt(ctx, snap)
    ctx.max_moment = max(ctx.max_moment, moment)
    _thaw(ctx)
    return new_checks


async def send_checks(ctx: FF8Context, new_checks: list[int]) -> None:
    """Send the tick's checks, remembered as sent before the server answers.
    The passes that follow in the same tick must already see them (a used
    Magical Lamp was handed straight back, 2026-10-10), and core re-sends
    locations_checked on every reconnect, so a check that goes out as the
    connection drops is not lost."""
    ctx.locations_checked.update(new_checks)
    await ctx.check_locations(new_checks)


def notify_item(ctx: FF8Context, data, sender: str):
    # Plain text on purpose: the GUI log escapes all markup from logger records
    # (kvui UILog.on_log), so kivy [color]/[b] tags would show up literally.
    # Colored item names still come through AP's own ItemSend line in the log.
    logger.info(f"Received {data.name} from {sender}")


def read_save_state(ctx: FF8Context) -> int | None:
    """Items-applied count stored inside the loaded save's free field vars
    (vars 1000+, verified script/EXE-free and inside the save's checksummed
    span — they persist through the game's own save/load). None = this save
    has no valid AP header for this seed+slot."""
    if ctx.ff8.read_u16(memory.AP_STATE_MAGIC_OFF) != memory.AP_STATE_MAGIC:
        return None
    if not fingerprint_ok(ctx, ctx.ff8.read_u32(memory.AP_STATE_FINGERPRINT_OFF)):
        return None
    return ctx.ff8.read_u16(memory.AP_STATE_APPLIED_OFF)


def fingerprint_ok(ctx: FF8Context, stamped: int) -> bool:
    """Is a save's AP header ours? The seed-keyed fingerprint, or the legacy
    slot-only one that pre-0.8.0 clients wrote (see legacy_fingerprint)."""
    return stamped == ctx.save_fingerprint or (
        ctx.legacy_fingerprint != 0 and stamped == ctx.legacy_fingerprint)


def write_save_state(ctx: FF8Context, applied: int) -> None:
    ctx.ff8.write_u16(memory.AP_STATE_MAGIC_OFF, memory.AP_STATE_MAGIC)
    ctx.ff8.write_u32(memory.AP_STATE_FINGERPRINT_OFF, ctx.save_fingerprint)
    ctx.ff8.write_u16(memory.AP_STATE_APPLIED_OFF, applied)


def drop_spent_key_item(ctx: FF8Context, data) -> None:
    """A multiworld key item whose check is sent has nothing left to do. A
    copy still in the inventory is one the client handed back while the item
    was in use (v0.9.0 and earlier did that every time), and using it again
    only replays the fight for nothing. It is taken away once no vanilla copy
    can still be on its way: while the handout check for the same item is
    open, the copy stays, so that handout still shows up as one more."""
    item_id = data.grant[1]
    if any(loc in ctx.missing_locations and loc not in ctx.locations_checked
           for loc in ITEM_HANDOUT_LOCS.get(item_id, ())):
        return
    held = ctx.ff8.count_item(item_id)
    if held <= 0:
        return
    ctx.ff8.remove_item(item_id, held)
    if item_id in ctx.prev_item_counts:
        ctx.prev_item_counts[item_id] = 0
    if item_id not in ctx.key_items_dropped:
        ctx.key_items_dropped.add(item_id)
        logger.info(f"{data.name}: its check is already done, so the spare copy "
                    "in your inventory has been removed.")


def magic_grants(ctx: FF8Context, upto: int | None = None
                 ) -> dict[int, tuple[int, int, str]]:
    """What each magic-bearing item among the first UPTO received stocks:
    position in items_received -> (spell id, amount, log note).

    Everything is decided by position, so redelivery to an older save replays
    the same spells and the same rolled amounts:
      - the Nth copy of a progressive family delivers its Nth stage;
      - under progressive magic a "<Spell> Stock" of a family spell tops the
        family up instead of jumping the chain: it gives the highest stage
        the copies BEFORE it had unlocked, never above its own spell and
        never below the first stage."""
    out: dict[int, tuple[int, int, str]] = {}
    seen: dict[int, int] = {}       # progressive item id -> copies so far
    progressive = bool(ctx.slot_data.get("progressive_magic"))
    for idx, net_item in enumerate(ctx.items_received[:upto]):
        data = ITEM_DATA_BY_ID.get(net_item.item)
        if data is None:
            continue
        kind = data.grant[0]
        if kind == "magic":
            out[idx] = (data.grant[1], data.grant[2], "")
        elif kind == "stock":
            spell = data.grant[1]
            qty = rolled_magic_qty(ctx, net_item, data.grant[2])
            family = PROGRESSIVE_STAGE_OF.get(spell) if progressive else None
            if family is not None:
                name, own_stage = family
                unlocked = seen.get(PROGRESSIVE_ITEM_IDS[name], 0)
                stage = max(0, min(own_stage, unlocked - 1))
                spell = PROGRESSIVE_MAGIC_STAGES[name][stage][0]
            note = f"{data.name}: {SPELL_NAMES.get(spell)} x{qty}"
            if spell != data.grant[1]:
                note += (f" ({name} is at stage {min(unlocked, own_stage + 1)}: "
                         "the stock tops up what you have unlocked)")
            out[idx] = (spell, qty, note)
        elif kind == "prog_magic":
            stages = PROGRESSIVE_MAGIC_STAGES[data.grant[1]]
            stage = min(seen.get(net_item.item, 0), len(stages) - 1)
            seen[net_item.item] = seen.get(net_item.item, 0) + 1
            spell, qty = stages[stage]
            qty = rolled_magic_qty(ctx, net_item, qty)
            out[idx] = (spell, qty, f"{data.name} stage {stage + 1}: "
                                    f"{SPELL_NAMES.get(spell)} x{qty}")
    return out


def granted_magic_floor(ctx: FF8Context) -> dict[int, int]:
    """Per spell, everything the multiworld has delivered to the save now
    loaded (its own cursor). The draw cap never sits below this: a ledger
    carried over from another save, or one baselined on a half-read savemap,
    took granted stock back ("repossessed 6 Thunder (stock 6 > cap 0)" after
    a load, Discord 2026-11). Granted stock is the player's whatever the
    ledger thinks."""
    cursor = read_save_state(ctx) or 0
    floor: dict[int, int] = {}
    for spell, qty, _note in magic_grants(ctx, cursor).values():
        floor[spell] = floor.get(spell, 0) + qty
    return floor


def rolled_magic_qty(ctx: FF8Context, net_item, default: int) -> int:
    """The amount the generator rolled for this copy of a spell stock or
    progressive magic (slot_data "magic_quantities", keyed by where it was
    found), or `default` for a copy with no roll: start inventory, !getitem,
    a seed from before the rolls."""
    rolls = ctx.slot_data.get("magic_quantities") or {}
    return int(rolls.get(f"{net_item.player}:{net_item.location}", default))


async def grant_items(ctx: FF8Context):
    """Apply received items this save hasn't gotten yet; re-assert
    non-consumables (self-heals reloads).

    The delivery cursor lives IN the save (read_save_state), so reloading an
    older save — or starting a new game on the same slot — re-delivers
    exactly the items that save is missing. The sidecar keeps a machine-local
    high-water mark for the save-regression warning."""
    if ctx.save_frozen:
        return
    if (ctx.ff8.read_u16(memory.AP_STATE_MAGIC_OFF) == memory.AP_STATE_MAGIC
            and not fingerprint_ok(ctx, ctx.ff8.read_u32(memory.AP_STATE_FINGERPRINT_OFF))):
        # Another campaign's save: granting would dump our whole item list
        # into it and stamp our header over theirs. detect_checks owns the
        # messaging; independently hard-stop here in case of ordering.
        return
    saved = read_save_state(ctx)
    header_missing = saved is None
    if (not header_missing
            and ctx.ff8.read_u32(memory.AP_STATE_FINGERPRINT_OFF) != ctx.save_fingerprint):
        # Legacy slot-only header from a pre-0.8.0 client: re-stamp it with
        # the seed-keyed fingerprint so this save is tied to THIS seed.
        write_save_state(ctx, saved)
    if header_missing:
        # No header = a save this campaign has never touched (fresh file,
        # library save, new game): deliver from item 0. Non-consumables are
        # idempotent and consumables are exactly what such a save lacks. The
        # old "migrate from the sidecar high-water" path mis-fired on every
        # foreign save once the session had granted anything (2026-08-31,
        # skipped the starting GFs); no real campaign save predates the
        # in-save header, so headerless always means start from zero.
        saved = 0
    start = min(saved, len(ctx.items_received))
    applied = start
    applied_this_tick = 0
    magic_written = False
    grants = magic_grants(ctx) if start < len(ctx.items_received) else {}
    for idx, net_item in enumerate(ctx.items_received[start:], start=start):
        data = ITEM_DATA_BY_ID.get(net_item.item)
        if data is None:
            logger.warning(f"Received unknown item id {net_item.item}")
        else:
            kind = data.grant[0]
            magic_grant = None
            if idx in grants:
                spell, qty, note = grants[idx]
                magic_grant = (spell, qty)
                if note:
                    logger.info(note)
            if kind == "gf":
                ctx.ap_set_gf_flags.add(data.grant[1])
                ctx.ff8.set_gf_unlocked(data.grant[1], True)
            elif kind == "item":
                ctx.ff8.add_item(data.grant[1], data.grant[2])
                # Attribute the inventory rise to ourselves so the item trigger
                # doesn't mistake our grant for a vanilla handout and intercept it.
                if data.grant[1] in ctx.prev_item_counts:
                    ctx.prev_item_counts[data.grant[1]] += data.grant[2]
            elif kind == "gil":
                ctx.ff8.add_gil(data.grant[1])
            elif magic_grant is not None:
                spell_id, spell_qty = magic_grant
                if (1 <= spell_id <= memory.MAGIC_DRAWN_LEN * 8
                        and not _drawn_bit(ctx.ff8.snapshot(), spell_id)):
                    # not drawn yet: the game will mark it drawn once it sees
                    # our stock — resolve_pending_draws tells that apart from
                    # a real draw
                    ctx.magic_pending.add(spell_id)
                if ctx.magic_expected is not None:
                    # Raise the cap by the full grant even if stocking fell
                    # short: under checks_only an unstocked remainder stays
                    # drawable, so nothing is ever lost.
                    ctx.magic_expected[spell_id] = (
                        ctx.magic_expected.get(spell_id, 0) + spell_qty)
                magic_written = True
                if not ctx.ff8.add_magic(spell_id, spell_qty):
                    if magic_checks_only(ctx):
                        logger.warning(
                            f"Magic inventory full; {data.name} raised your draw "
                            "cap instead — cast to make room, then draw it back")
                    else:
                        logger.warning(f"Magic inventory full; could not stock {data.name}")
            elif kind == "bit":
                if data.grant[1] == memory.DREAM_FLAGS:
                    ctx.ap_set_dream_bits |= data.grant[2]
                ctx.ff8.set_bits(data.grant[1], data.grant[2])
            elif kind == "char":
                # Nothing to write: the unlock is client state — the junction
                # enforcement below simply stops stripping this character.
                pass
            elif kind in ("ability", "junction", "command"):
                # Client state too: enforce_gf_locks stops revoking the bit(s)
                # — and for junction/command items restores the GFs' default
                # bits — on the next safe tick.
                pass
            elif kind == "vehicle":
                # Client state: the moment-window + seeder (watcher loop) make it
                # appear. It spawns when the world map rebuilds on returning from
                # a BATTLE (the only rebuild we fake through — never a field/door,
                # whose scripts read the moment), so tell the player to fight one.
                # Say so only when it will: a !getitem Ragnarok on a slot
                # without Vehicle Unlocks promised a ship that never came
                # (Discord, 2026-10-17).
                vname = VEHICLE_GRANTS.get(data.grant[1], (0, 0, data.name))[2]
                threshold = VEHICLE_GRANTS.get(data.grant[1], (0, 0, "", 0))[3]
                if not ctx.slot_data.get("vehicle_unlocks"):
                    logger.info(f"{vname} received, but Vehicle Unlocks is off "
                                "for this slot: the item does nothing here, and "
                                "the story hands the ship over on Disc 3.")
                elif (data.grant[1] == "ragnarok"
                      and moment_true(ctx) < RAGNAROK_EARLIEST_MOMENT):
                    logger.info(f"{vname} received: it is held until you leave "
                                "the Garden for the Timber mission (the story keeps "
                                "the world map on rails until then). From there, "
                                "win or flee a random battle on the world map and "
                                "it will appear beside you.")
                elif moment_true(ctx) >= threshold and not vehicle_gates_active(ctx):
                    logger.info(f"{vname} received: the story's ship is already "
                                "yours and stays where you left it. After a "
                                "/ff8warp it follows you: win or flee a battle.")
                else:
                    logger.info(f"{vname} unlocked! On the world map, win or flee a "
                                "random battle and it will appear beside you to board.")
            elif kind == "warp":
                # Client state: the destination is now available to /ff8warp.
                pass
            elif kind == "trap_gil":
                # No floor on purpose: being snatched to 0 gil right before the
                # Timber train (2026-09-25) is the kind of goofy interaction the
                # trap exists for (design call 2026-09-30).
                taken = ctx.ff8.take_gil(data.grant[1])
                logger.info(f"Trap: {taken} gil snatched")
            elif kind == "trap_hp":
                hit = ctx.ff8.ambush_party(data.grant[1])
                logger.info(f"Trap: ambushed — {hit} party members at {data.grant[1]} HP")
            elif kind == "trap_magic":
                leaked = ctx.ff8.leak_magic(data.grant[1])
                if leaked:
                    sid, taken = leaked
                    logger.info(f"Trap: {taken} {SPELL_NAMES.get(sid, f'spell {sid}')} leaked away")
            elif kind == "trap_music":
                song = memory.pick_jukebox_song(ctx.ff8.current_song())
                if ctx.ff8.play_song(song):
                    logger.info(f"Trap: the jukebox put on "
                                f"{memory.SONG_NAMES.get(song, f'song {song}')}")
                else:
                    logger.info("Trap: the jukebox jammed (music engine not recognised)")
            sender = ctx.player_names.get(net_item.player, f"slot {net_item.player}")
            notify_item(ctx, data, sender)
            applied_this_tick += 1
        applied += 1
    if magic_written and ctx.magic_prev_totals is not None:
        # Our own stock writes are not draws: move resolve_pending_draws'
        # baseline past them, or the next tick would set drawn-once bits.
        ctx.magic_prev_totals = ctx.ff8.snapshot().magic_totals()
    if header_missing or applied != saved:
        write_save_state(ctx, applied)
    if applied_this_tick > 5:
        logger.info(f"Applied {applied_this_tick} multiworld items "
                    f"({applied}/{len(ctx.items_received)} total in this save)")
    if applied > ctx.applied_item_count:
        ctx.applied_item_count = applied
        ctx.save_sidecar()
    elif applied_this_tick and ctx.magic_pending:
        ctx.save_sidecar()   # pending First Draw attributions survive a restart

    # Re-assert GFs and unique key items every tick (KH2 verifyItems pattern).
    gf_flags = ctx.ff8.gf_flags_all()
    expected_gfs = expected_gf_indices(ctx)
    for gf in expected_gfs:
        if gf == DIABLOS_GF and ctx.lamp_window:
            continue   # hidden on purpose so the Magical Lamp works (see maintain_lamp_window)
        if gf == CACTUAR_GF and ctx.cactuar_window:
            continue   # hidden so the Jumbo Cactuar shows up (maintain_cactuar_window)
        if not gf_flags[gf]:
            ctx.ap_set_gf_flags.add(gf)
            ctx.ff8.set_gf_unlocked(gf, True)
    # Continuous vanilla-GF revocation: a GF that is owned, whose acquisition
    # check is already sent, but which the multiworld never granted is a
    # credited vanilla reward and must not linger (GFs are progression). The
    # one-shot revoke in detect_checks fires the instant the check does, but a
    # `boss` trigger credits the win a tick or two BEFORE the game sets the GF
    # flag, so that flag slips through and the already-sent gf_flag trigger
    # can never re-fire it. This pass catches the late flag. (Requires the
    # check to be sent first, so the location's item is always credited before
    # the GF is taken.)
    for gf, loc_ids in GF_ACQUISITION_LOCS.items():
        if (gf_flags[gf] and gf not in expected_gfs
                and gf not in ctx.ap_set_gf_flags
                and any(lid in ctx.checked_locations or lid in ctx.locations_checked
                        for lid in loc_ids)):
            ctx.ff8.set_gf_unlocked(gf, False)
            gf_flags[gf] = False
            logger.info(f"Vanilla GF {GF_ORDER[gf]} revoked "
                        "(its check was already credited)")
    # Cameo GFs self-heal too, except Odin once Gilgamesh exists — the game
    # converts one into the other at the Disc 3 Seifer fight, and re-asserting
    # Odin past that point is an untested double-summon state.
    expected_dream = expected_dream_mask(ctx)
    if expected_dream:
        cur = ctx.ff8.read_u8(memory.DREAM_FLAGS)
        if (cur & memory.DREAM_GILGAMESH
                and moment_true(ctx) >= BEAT_START_MOMENT["Lunatic Pandora"]):
            # Only once the story could have made the swap: before the Seifer
            # fight a multiworld Gilgamesh must not silently cancel a
            # multiworld Odin (2026-09-25 question).
            expected_dream &= ~memory.DREAM_ODIN
        if (cur & expected_dream) != expected_dream:
            ctx.ap_set_dream_bits |= expected_dream
            ctx.ff8.set_bits(memory.DREAM_FLAGS, expected_dream)
    # The vanilla cameo GFs are taken back like any other GF once their check
    # has paid out: until 2026-12 they were additive, so beating Odin gave
    # the location's item AND Odin, with "GF Odin" still sitting in someone's
    # world (Discord 2026-11). Only where the check exists in this slot and is
    # credited; a bit the multiworld granted is never touched. With Odin
    # gone the Disc 3 Seifer fight plays its no-Odin version, which is why
    # "Gilgamesh Arrives" also fires on that win (boss_after).
    owned = expected_dream_mask(ctx)
    cur = ctx.ff8.read_u8(memory.DREAM_FLAGS)
    for bit, lid in CAMEO_CHECKS.items():
        if (cur & bit and not owned & bit
                and (lid in ctx.checked_locations or lid in ctx.locations_checked)):
            ctx.ff8.write_u8(memory.DREAM_FLAGS, ctx.ff8.read_u8(memory.DREAM_FLAGS) & ~bit)
            ctx.ap_set_dream_bits &= ~bit
            ctx.prev_dream_flags &= ~bit
            logger.info(f"Vanilla {CAMEO_NAMES[bit]} taken back (its check was "
                        f"already credited; the multiworld item GF "
                        f"{CAMEO_NAMES[bit]} is how you keep it)")
    # The item menu has safe ticks of its own (module 6 with IN_MENU down). A
    # key item used there is gone until its fight or scene has played out, and
    # handing it back in between left the player holding a second Magical
    # Lamp after beating Diablos (Discord, 2026-10-10).
    in_menu = ctx.ff8.read_u16(memory.MODULE_DISPATCH) == memory.MODULE_MENU
    for net_item in ctx.items_received[:ctx.applied_item_count]:
        data = ITEM_DATA_BY_ID.get(net_item.item)
        if (data and data.grant[0] == "item"
                and ItemClassification.progression in data.classification):
            gate = KEY_ITEM_GATES.get(data.grant[1])
            if gate is not None and (gate in ctx.checked_locations
                                     or gate in ctx.locations_checked):
                drop_spent_key_item(ctx, data)
                continue  # spent on purpose (its check is sent); stay gone
            if ctx.ff8.count_item(data.grant[1]) == 0 and not in_menu:
                ctx.ff8.add_item(data.grant[1], data.grant[2])
                if data.grant[1] in ctx.prev_item_counts:
                    ctx.prev_item_counts[data.grant[1]] += data.grant[2]


    # Character junction locks: strip junctions from characters whose unlock
    # item hasn't arrived. Only runs on safe ticks (never mid-battle, so a
    # fight in progress is never destabilized; the cleared state applies from
    # the next battle) and only touches the junction block — magic stock, HP,
    # EXP, and costumes stay. A GF freed this way is unjunctioned, not lost.
    # items_received guard: right after connect, slot_data can be set before
    # the ReceivedItems sync lands; enforcing then would strip characters the
    # player has legitimately unlocked. This slot always has precollected
    # items (one character unlock at minimum), so an empty list means unsynced.
    # Battle Assist `enc` keeps Enc-None in an ability slot of every main
    # character, locked ones included (the party-wide effect must hold when
    # the whole party is locked, e.g. Selphie's Missile Base team). That
    # client-owned ability is not junction state: it is neither counted nor
    # stripped here, otherwise the two passes would fight every tick (seen
    # live 2026-09-15: "Selphie is locked" spammed once per tick).
    if ctx.slot_data.get("character_locks") and ctx.items_received:
        unlocked = unlocked_char_indices(ctx)
        keep = (memory.ENC_NONE_ABILITY,) if ctx.assist.enc else ()
        stripped: set[int] = set()
        for ci in memory.LOCKABLE_CHARS:
            if ci in unlocked:
                continue
            if ctx.ff8.char_junctions_active(ci, keep_abilities=keep):
                ctx.ff8.clear_char_junctions(ci, keep_abilities=keep)
                stripped.add(ci)
                name = memory.CHAR_NAMES[ci]
                msg = (f"{name} is locked — junctions removed "
                       f"(find {name}'s Junctions to unlock)")
                # Say it once per streak: something re-junctioning a locked
                # character every tick must not flood the client.
                if ci in ctx.char_lock_stripped:
                    logger.debug(msg)
                else:
                    logger.info(msg)
        ctx.char_lock_stripped = stripped


# (gf, signature ability) -> its "<GF> Learns <ability>" check.
_LOCATION_ID_BY_NAME = {loc.name: BASE_ID + loc.id_offset for loc in LOCATION_TABLE}
# cameo-GF dream bit -> the check that stands in for earning it
CAMEO_NAMES = {memory.DREAM_ODIN: "Odin", memory.DREAM_PHOENIX: "Phoenix",
               memory.DREAM_GILGAMESH: "Gilgamesh"}
CAMEO_CHECKS: dict[int, int] = {
    memory.DREAM_ODIN: _LOCATION_ID_BY_NAME["Centra Ruins: Odin Defeated"],
    memory.DREAM_PHOENIX: _LOCATION_ID_BY_NAME["Phoenix Summoned"],
    memory.DREAM_GILGAMESH: _LOCATION_ID_BY_NAME["Gilgamesh Arrives"],
}
SIGNATURE_LEARN_LOCATION: dict[tuple[int, int], int] = {
    (gf, aid): _LOCATION_ID_BY_NAME[f"{GF_ORDER[gf]} Learns {GF_ABILITY_NAMES[aid]}"]
    for gf, ids in GF_SIGNATURE_ABILITIES.items() for aid in ids}

# Char-record junction byte -> the junction-lock item that powers it, and
# command id -> name, for the strip log ("Squall: removed the ST-Atk-J ...").
JUNCTION_BYTE_ITEM: dict[int, str] = {
    off: GF_ABILITY_NAMES[primary]
    for primary, offs in memory.JUNCTION_CHAR_BYTES.items() for off in offs}
COMMAND_NAME_BY_ID: dict[int, str] = {cid: name for name, cid in COMMAND_ABILITY_IDS.items()}


def enforce_gf_locks(ctx: FF8Context):
    """ability_locks / junction_locks / command_locks enforcement, run every
    safe tick AFTER detect_checks (detect first, revoke second — a learn edge
    always sends its check before the bit is taken back).

    Three lock families share one write pattern on each GF record's
    completeAbilities mask:
      - ability_locks: per-GF signature bits stay cleared until that exact
        "GF: Ability" item arrives. Once permitted, the bit is given back only
        if the GF already learned it (its learn check went out); otherwise
        the player learns it, keeping every mask-derived trigger honest.
      - junction_locks / command_locks: party-wide bits (a stat junction or a
        battle command) stay cleared on ALL GFs until the item arrives; then
        the GFs' DEFAULT bits are re-asserted every tick (vanilla state,
        self-heals reloads). Restores touch only option-governed bits, so
        nothing else is ever force-set.
    Char-record leftovers (magic junctioned to a now-locked stat, an equipped
    locked command) are stripped in the same pass. Waits for items_synced so a
    reconnect race can never revoke a permitted ability."""
    o = ctx.slot_data
    ability = o.get("ability_locks")
    junction = o.get("junction_locks")
    command = o.get("command_locks")
    if not (ability or junction or command):
        return
    if ctx.save_frozen or not ctx.items_synced:
        return

    governed = 0        # bits a lock option owns (restore domain)
    shared_locked = 0   # bits locked on every GF
    locked_junction_bytes: list[int] = []
    locked_command_ids: list[int] = []
    if junction:
        have = received_junction_primaries(ctx)
        for primary, bits in JUNCTION_LOCK_GROUPS.items():
            group = ability_mask(bits)
            governed |= group
            if primary not in have:
                shared_locked |= group
                locked_junction_bytes += memory.JUNCTION_CHAR_BYTES[primary]
    if command:
        have = received_command_ids(ctx)
        for cid in COMMAND_ABILITY_IDS.values():
            governed |= 1 << cid
            if cid not in have:
                shared_locked |= 1 << cid
                locked_command_ids.append(cid)
    signature_locked: dict[int, int] = {}
    # Signature abilities the GF learned while locked (their learn check went
    # out, then the bit was revoked): once the item arrives they come straight
    # back. Making the player relearn them read as "the item did nothing"
    # (Discord, 2026-10-11: "not receiving cards") and kept Card Mod hidden
    # behind a Card the GF had already learned.
    learned_back: dict[int, int] = {}
    if ability:
        permitted = permitted_signature_bits(ctx)
        checked = ctx.checked_locations | ctx.locations_checked
        for gf, ids in GF_SIGNATURE_ABILITIES.items():
            locked = ability_mask(ids) & ~permitted.get(gf, 0)
            if locked:
                signature_locked[gf] = locked
            back = ability_mask(aid for aid in ids
                                if permitted.get(gf, 0) >> aid & 1
                                and SIGNATURE_LEARN_LOCATION[(gf, aid)] in checked)
            if back:
                learned_back[gf] = back

    masks = ctx.ff8.gf_ability_masks_all()
    owned = ctx.ff8.gf_flags_all()
    for gf in range(memory.GF_COUNT):
        locked = shared_locked | signature_locked.get(gf, 0)
        restore = memory.GF_ABILITY_DEFAULTS[gf] & governed & ~locked
        want = (masks[gf] & ~locked) | restore | learned_back.get(gf, 0)
        if want == masks[gf]:
            continue
        revoked = masks[gf] & ~want
        returned = want & ~masks[gf] & learned_back.get(gf, 0)
        ctx.ff8.write_gf_abilities(gf, want)
        # Unowned GF records carry their default bits too; revoking those is
        # silent (it read as a wall of "locked" noise on connect).
        if revoked and owned[gf]:
            names = [GF_ABILITY_NAMES[i] for i in range(revoked.bit_length())
                     if revoked >> i & 1]
            logger.info(f"{GF_ORDER[gf]}: locked — {', '.join(names)} revoked "
                        "(the matching multiworld item unlocks it)")
        if returned:
            names = [GF_ABILITY_NAMES[i] for i in range(returned.bit_length())
                     if returned >> i & 1]
            logger.info(f"{GF_ORDER[gf]}: {', '.join(names)} back (learned "
                        "before its item arrived)")

    stripped = ctx.ff8.strip_locked_char_state(
        tuple(locked_junction_bytes), tuple(locked_command_ids))
    for char_index, offs, cmds in stripped:
        lost = sorted({JUNCTION_BYTE_ITEM[o] for o in offs}
                      | {f"{COMMAND_NAME_BY_ID[c]} Command" for c in cmds})
        logger.info(f"{memory.CHAR_NAMES[char_index]}: removed the "
                    f"{', '.join(lost)} junction/command — still locked "
                    "(that multiworld item unlocks it)")


# Save loads. The title screen (MODULE_TITLE) was meant to mark them, but a
# Ctrl+R reset never shows module 0: the reset, title and load screens all
# read module 1 with the menu flag up (live 2026-10-02). Every per-save
# baseline then survived a load: a moment-750 save loaded over a 205 one
# logged "Story jumped", the Potion count difference between the two saves
# warped the player and "refunded" Potions, item and AP baselines carried
# over. The play-time counter is the reliable mark: within one save it
# advances with real time; a load moves it backwards or far ahead. Factor and
# slack leave room for FFNx's speed-up modes.
LOAD_TIME_FACTOR = 10
LOAD_TIME_SLACK = 10
# A suspected load is confirmed on this many ticks outside a menu (a borrowed
# savemap is given one extra tick to come back), and "the same save" may have
# walked this many steps since the suspicion began.
LOAD_SETTLE_TICKS = 2
LOAD_STEP_ALLOWANCE = 400


def save_loaded(ctx: FF8Context, log: bool = True) -> None:
    """Another save is (about to be) in memory: drop every per-save baseline,
    the same set an attach starts without."""
    ctx.prev_gf_flags = None         # detect_checks baselines (and gates) again
    ctx.magic_expected = None
    ctx.magic_prev_items = None
    ctx.magic_prev_by_char = None
    ctx.magic_prev_totals = None     # First Draw attribution: a stock "rise"
    ctx.draw_states_prev = None      # across two saves is not a draw
    ctx.magic_prev_dream = None
    ctx.gf_ap_prev = None
    ctx.story_prev_moment = None
    ctx.prev_tt_wins = None
    ctx.prev_warp_crystal = None
    ctx.pending_warp = None
    ctx.vehicle_follow = False       # that save's ship is where it saved it
    ctx.warp_gap_map_menu = ctx.warp_gap_battle = False
    ctx.warp_gap_gil = None
    if log:
        logger.info("Another save was loaded — re-reading its state from scratch.")


def _play_time_jumped(prev: tuple[int, float], play: int, now: float) -> bool:
    played, waited = play - prev[0], now - prev[1]
    return played < 0 or played > LOAD_TIME_FACTOR * waited + LOAD_TIME_SLACK


def _save_signature(ctx: FF8Context) -> tuple[int, int, int, int]:
    """Counters that tell two saves apart where the play time cannot: steps
    walked, battles won, battles fled (none ever falls within one save) and
    the AP delivery cursor in the save's own header (-1 = no header)."""
    ff8 = ctx.ff8
    cursor = (ff8.read_u16(memory.AP_STATE_APPLIED_OFF)
              if ff8.read_u16(memory.AP_STATE_MAGIC_OFF) == memory.AP_STATE_MAGIC else -1)
    return (ff8.read_u32(memory.STEPS), ff8.read_u32(memory.BATTLES_WON),
            ff8.read_u16(memory.BATTLES_ESCAPED), cursor)


def _signature_regressed(prev: tuple[int, int, int, int],
                         sig: tuple[int, int, int, int]) -> bool:
    return any(now < before for before, now in zip(prev[:3], sig[:3]))


def _same_save(before: tuple[int, int, int, int], sig: tuple[int, int, int, int]) -> bool:
    """Is SIG the save BEFORE was read from, a moment later? No battle can
    finish and no item can be delivered while a load is suspected; a few
    steps can be walked on the way out of a menu."""
    return (0 <= sig[0] - before[0] <= LOAD_STEP_ALLOWANCE and sig[1:] == before[1:])


def track_save_load(ctx: FF8Context, now: float | None = None) -> None:
    """Every tick: notice a save load from the play-time counter and the
    save's own counters (or the title screen, where one is visible).

    Any jump is first a suspicion (ctx.load_suspect, the clock and signature
    from before it), and the watcher treats the ticks until it is settled as
    unsafe. It is settled outside menus only:
      - back on the old clock AND the old counters: the savemap was borrowed
        and returned (the game's tutorials swap in their own data; players
        saw "Another save was loaded" there, Discord 2026-10-07/08 and again
        on v0.10.0, where a swap that began a tick before the menu flag was
        still taken for a load on the spot);
      - anything else, LOAD_SETTLE_TICKS in a row: a load.
    The counters matter because the clock alone is forgiving: after a minute
    in the load screen a save up to ten minutes AHEAD passed for the same
    timeline, and the previous save's baselines were applied to it (the
    magic ledger took back a granted stock, "repossessed 6 Thunder (stock 6
    > cap 0)", Discord 2026-11)."""
    module = ctx.ff8.read_u16(memory.MODULE_DISPATCH)
    if module == memory.MODULE_TITLE:
        save_loaded(ctx, log=False)
        ctx.load_clock = ctx.load_suspect = None
        return
    now = time.monotonic() if now is None else now
    play = ctx.ff8.read_u32(memory.GAME_TIME)
    sig = _save_signature(ctx)
    in_menu = module == memory.MODULE_MENU or ctx.ff8.read_u8(memory.IN_MENU) != 0
    if ctx.load_suspect is not None:
        if in_menu:
            ctx.load_settle = 0
            return
        before_sig = ctx.load_suspect_sig
        back = (not _play_time_jumped(ctx.load_suspect, play, now)
                and (before_sig is None or _same_save(before_sig, sig)))
        ctx.load_settle += 1
        if not back and ctx.load_settle < LOAD_SETTLE_TICKS:
            return
        ctx.load_suspect = None
        ctx.load_clock, ctx.load_sig = (play, now), sig
        if not back:
            save_loaded(ctx)
        return
    prev, prev_sig = ctx.load_clock, ctx.load_sig
    ctx.load_clock, ctx.load_sig = (play, now), sig
    if prev is None:
        return
    if not (_play_time_jumped(prev, play, now)
            or (prev_sig is not None and _signature_regressed(prev_sig, sig))):
        return
    ctx.load_suspect, ctx.load_suspect_sig = prev, prev_sig
    ctx.load_settle = 0 if in_menu else 1


def _instance_lock_path() -> str:
    folder = user_path("FF8AP")
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, "client.lock")


def maintain_single_instance(ctx: FF8Context) -> bool:
    """Guard against two game clients writing the one FF8 process at once.

    Each attached client keeps a heartbeat lock (PID + timestamp). A client
    that finds a FRESH lock owned by a different process stands down — it does
    no reads, writes, or check-sends until that client goes away — because two
    writers keep independent magic-cap ledgers and lock states and corrupt each
    other (one grants a spell, the other repossesses it; observed live). The
    lock is machine-local and PID-keyed; there is only ever one FF8_EN.exe, so
    one lock guards the one game. Returns True if this client may act."""
    path = _instance_lock_path()
    now = time.time()
    mine = os.getpid()
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        foreign = (data.get("pid") != mine
                   and (now - data.get("hb", 0)) < INSTANCE_STALE_SECONDS)
    except (FileNotFoundError, ValueError, OSError):
        foreign = False
    if foreign:
        ctx.owns_instance_lock = False
        if not ctx.stood_down_logged:
            ctx.stood_down_logged = True
            logger.warning(
                "Another FF8 client is already attached to the game. Running "
                "two clients corrupts item delivery and the magic ledger, so "
                "this one is standing down (no reads or writes). Close the other "
                "client to hand control to this one.")
        return False
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"pid": mine, "hb": now}, f)
    except OSError:
        return True   # can't write the lock (permissions?): never block play
    ctx.owns_instance_lock = True
    if ctx.stood_down_logged:
        ctx.stood_down_logged = False
        logger.info("The other FF8 client is gone — resuming control here.")
    return True


def release_instance_lock(ctx: FF8Context) -> None:
    """Drop our heartbeat lock so another client can take over immediately
    (on shutdown or when the game process goes away)."""
    if not ctx.owns_instance_lock:
        return
    ctx.owns_instance_lock = False
    try:
        path = _instance_lock_path()
        with open(path, encoding="utf-8") as f:
            owned = json.load(f).get("pid") == os.getpid()
        if owned:
            os.remove(path)
    except (FileNotFoundError, ValueError, OSError):
        pass


MOMENT_WINDOW_HZ = 30           # fast-loop rate: restores the fake within ~33ms
                                # of a menu/field/boarding — well before a human
                                # can navigate to a save and confirm it


async def moment_window_loop(ctx: FF8Context):
    """High-frequency guardian for the vehicle moment-window. The 2 Hz watcher
    is too slow to yank the faked moment back out before a save could capture
    it, so this dedicated loop runs the same state machine ~30x/second while a
    window is active. When nothing is faked and no vehicle is owned it idles
    cheaply. Always restores the true moment on exit."""
    try:
        while not ctx.exit_event.is_set():
            active = False
            try:
                if (ctx.ff8.attached and ctx.server and ctx.slot
                        and ctx.owns_instance_lock):
                    update_moment_window(ctx)
                    seed_vehicles(ctx)
                    withhold_vehicles(ctx)
                    active = ctx.moment_faked or vehicle_window_target(ctx) is not None
                elif ctx.moment_faked and ctx.ff8.attached:
                    # disconnected or stood down mid-fake: the game is still
                    # running and could be saved — put the truth back now
                    restore_true_moment(ctx)
            except Exception:
                # a lost process / transient read error: never let the guardian
                # die (it owns un-faking); the watcher handles re-hooking. Put
                # the true value back first if the process is still there —
                # dropping the state alone left 3167 in a player's save.
                abandon_fake(ctx)
            await asyncio.sleep(1.0 / MOMENT_WINDOW_HZ if active else 0.25)
    finally:
        try:
            restore_true_moment(ctx)
        except Exception:
            pass

# --- In-game text: kernel names show what checks hold in this multiworld ---
# Item names are a per-item table, so item checks are expressible only where
# the vanilla handout is a distinct item id: the magazines and the two unique
# handouts (Magical Lamp, Solomon Ring). Their menu / shop / battle-results
# name becomes the multiworld item ("Hookshot", description "For Bob -
# Hookshot"). Draw points are scoped by the CURRENT field screen instead: while
# the party stands where an unchecked draw point is, that point's spell is
# renamed to the item it holds (description keeps the spell: "Cure - for
# Bob"), so the draw message reads the multiworld item; leave, or draw
# it, and the spell name returns. Field pickup messages ("Received [Occult
# Fan I]!", "Found an old issue of [Timber Maniacs]!") are literal per-field
# text: those lines are rewritten in the field's resident message table
# (ff8/pickups.py knows which line on which screen) to "Sent [Hookshot]
# to Bob!" within the vanilla byte length.
TEXT_TRIGGER_KINDS = ("item", "item_own")

# The two key items are also multiworld items that land in this same inventory
# slot, so their check rename applies only while the check is unchecked and no
# real one has arrived: after that the resident item IS the Magical Lamp /
# Solomon Ring, keeps its vanilla name, and its description says what using it
# does (a player used a "Lute Tablet" and got Diablos).
REAL_ITEM_DESCRIPTIONS = {
    MAGICAL_LAMP_GAME_ID: "Use to fight Diablos (a check). Save first!",
    SOLOMON_RING_GAME_ID: "Doomtrain check: 6 Pipe/Tentacle/Remedy+",
}


def text_check_items() -> dict[int, int]:
    """location id -> game item id, for every location whose trigger is a
    single item handout and whose item id no other location uses."""
    by_item: dict[int, list[int]] = {}
    for loc in LOCATION_TABLE:
        if len(loc.triggers) != 1 or loc.triggers[0][0] not in TEXT_TRIGGER_KINDS:
            continue
        by_item.setdefault(loc.triggers[0][1], []).append(BASE_ID + loc.id_offset)
    return {locs[0]: item for item, locs in by_item.items() if len(locs) == 1}


def text_draw_points() -> dict[int, tuple[int, tuple[int, ...]]]:
    """location id -> (kernel magic index, field ids whose script places that
    draw point on screen). Field draw points only: world-map points live in
    the world-map module, which has no per-screen id to key on."""
    spell_index = {ingame_text.MAGIC_NAMES[k]: k
                   for k in range(1, len(ingame_text.MAGIC_NAMES))}
    out = {}
    for slot, spell, _place, _region, _missable in DRAW_POINT_TABLE:
        fields = DRAW_POINT_FIELDS.get(slot)
        if fields and spell in spell_index:
            out[BASE_ID + 300 + slot] = (spell_index[spell], fields)
    return out


TEXT_CHECK_ITEMS = text_check_items()
TEXT_DRAW_POINTS = text_draw_points()
TEXT_DRAW_POINT_SLOTS = {BASE_ID + 300 + slot: slot
                         for slot, *_ in DRAW_POINT_TABLE}     # location id -> slot


def read_draw_point_defs(ctx: FF8Context) -> bytes | None:
    """The exe's draw point table, read once per attach. Logged when it
    isn't vanilla (Maelstrom's draw point shuffle patches it): checks still
    fire per slot and the in-game spell renames follow the live table, but
    location names keep their vanilla spell."""
    try:
        defs = ctx.ff8.draw_point_defs()
    except Exception as e:                  # a read failing right after attach
        logger.warning(f"Draw point table unreadable ({type(e).__name__}); "
                       "spell renames assume vanilla draw points")
        return None
    if len(defs) != memory.DRAW_POINT_DEFS_LEN:
        return None
    if defs != memory.DRAW_POINT_DEFS_VANILLA:
        changed = sum(1 for a, b in zip(defs, memory.DRAW_POINT_DEFS_VANILLA)
                      if (a ^ b) & memory.DRAW_POINT_SPELL_MASK)
        logger.warning(
            f"The draw point table in FF8_EN.exe isn't vanilla: {changed} slots give a "
            "different spell (Maelstrom draw point shuffle?). Draw point checks still "
            "fire per point and in-game spell names follow the live table, but the "
            "location names keep the vanilla spell.")
    return defs


def live_draw_spell(ctx, slot: int, vanilla: int) -> int:
    """The kernel magic index a draw point slot gives in this install."""
    defs = getattr(ctx, "draw_point_defs", None)
    if isinstance(defs, (bytes, bytearray)) and len(defs) == memory.DRAW_POINT_DEFS_LEN:
        return defs[slot] & memory.DRAW_POINT_SPELL_MASK
    return vanilla
TM_ISSUE_OFFSET = 900           # locations: per-issue Timber Maniacs = 900 + bit


def text_pickup_lines() -> dict[int, tuple[tuple[int, int, bytes], ...]]:
    """location id -> the field message lines shown when it is collected:
    (field id, message index, vanilla bytes)."""
    loc_by_item = {item: loc for loc, item in TEXT_CHECK_ITEMS.items()}
    out = {}
    for (kind, ident), lines in PICKUP_LINES.items():
        loc = loc_by_item.get(ident) if kind == "item" else BASE_ID + TM_ISSUE_OFFSET + ident
        if loc is not None:
            out[loc] = tuple((fid, idx, bytes.fromhex(hx)) for fid, idx, hx in lines)
    return out


TEXT_PICKUP_LINES = text_pickup_lines()


def _text_for(ctx: FF8Context, info) -> tuple[str, str, str]:
    """(multiworld item name, provenance with the name, short provenance)
    for a scouted location."""
    name = ctx.item_names.lookup_in_slot(info.item, info.player)
    if info.player == ctx.slot:
        return name, f"Your {name}", "yours"
    who = ctx.player_names.get(info.player, "?")
    return name, f"For {who} - {name}", f"for {who}"


def text_overrides(ctx: FF8Context) -> dict[str, dict[int, tuple[str, str]]]:
    """Per kernel table: record index -> (name, description) for the item
    checks this slot has, once their contents are known (LocationInfo)."""
    out: dict[str, dict[int, tuple[str | None, str]]] = {}
    known = ctx.missing_locations | ctx.checked_locations
    received = received_game_items(ctx)
    for loc_id, item_id in TEXT_CHECK_ITEMS.items():
        info = ctx.locations_info.get(loc_id)
        if loc_id not in known:
            continue
        table, index = ingame_text.item_slot(item_id)
        real_desc = REAL_ITEM_DESCRIPTIONS.get(item_id)
        if real_desc is not None and (loc_id not in ctx.missing_locations
                                      or item_id in received):
            out.setdefault(table, {})[index] = (None, real_desc)
            continue
        if loc_id not in ctx.missing_locations:
            # Check sent: the real item (a magazine stays in the inventory
            # and keeps teaching) gets its vanilla name back. A Weapons
            # Monthly kept saying "Dragon Fang" for the rest of the game
            # (2026-09-27).
            continue
        if info is None:
            continue
        name, desc, _ = _text_for(ctx, info)
        out.setdefault(table, {})[index] = (name, desc)
    return out


def text_spell_overrides(ctx: FF8Context, field_id: int
                         ) -> dict[int, tuple[str, str]]:
    """magic index -> (name, description) for the unchecked draw points on
    screen in field `field_id`. A spell two on-screen points share stays
    vanilla (the rename could not say which one the player is about to draw)."""
    per_spell: dict[int, list] = {}
    for loc_id, (spell, fields) in TEXT_DRAW_POINTS.items():
        if field_id in fields and loc_id in ctx.missing_locations:
            spell = live_draw_spell(ctx, TEXT_DRAW_POINT_SLOTS[loc_id], spell)
            if not 0 < spell < len(ingame_text.MAGIC_NAMES):
                continue                    # a shuffled-in id the kernel has no name for
            per_spell.setdefault(spell, []).append(ctx.locations_info.get(loc_id))
    out = {}
    for spell, infos in per_spell.items():
        if len(infos) != 1 or infos[0] is None:
            continue
        name, _, short = _text_for(ctx, infos[0])
        out[spell] = (name, f"{ingame_text.MAGIC_NAMES[spell]} - {short}")
    return out


def pickup_message(ctx: FF8Context, loc_id: int, info, budget: int,
                   timber: bool) -> bytes:
    """The replacement pickup line for a scouted location, within budget."""
    name = ctx.item_names.lookup_in_slot(info.item, info.player)
    if info.player == ctx.slot:
        who = ""
        named = [lambda item, who: f"Received [{item}]!",
                 lambda item, who: f"Got {item}!"]
        fallbacks = [lambda item, who: "Received an item!"]
    else:
        who = ctx.player_names.get(info.player, "?")
        named = [lambda item, who: f"Sent [{item}]\nto {who}!",
                 lambda item, who: f"{item}\nto {who}!"]
        fallbacks = [lambda item, who: f"Sent to {who}!",
                     lambda item, who: "Sent an item away!"]
    if timber:
        head = "Found an old issue of\n[Timber Maniacs]!\n"
        wrap = lambda inner: (lambda item, who: head + inner(item, who))
        named = [wrap(f) for f in named]
        fallbacks = [wrap(f) for f in fallbacks]
    return ingame_text.fit_message(named, fallbacks, name, who, budget)


def maintain_pickup_text(ctx: FF8Context, field_id: int) -> None:
    """Rewrite this field's pickup lines for its unchecked, scouted checks in
    the resident message table (the game reloads it vanilla on every field
    load, so this simply re-applies each tick it finds vanilla text)."""
    ff8 = ctx.ff8
    wanted = [(loc, idx, vanilla) for loc, lines in TEXT_PICKUP_LINES.items()
              if loc in ctx.missing_locations and loc in ctx.locations_info
              for fid, idx, vanilla in lines if fid == field_id]
    if not wanted:
        return
    table = ff8.read_u32(memory.FIELD_MSD_PTR)
    if not table:
        return
    count = int.from_bytes(ff8.read_abs(table, 4), "little") // 4
    for loc, idx, vanilla in wanted:
        if idx >= count:
            continue
        off = int.from_bytes(ff8.read_abs(table + 4 * idx, 4), "little")
        current = ff8.read_abs(table + off, len(vanilla) + 1)
        if current != vanilla + b"\x00":
            continue                      # already ours, or not this table
        timber = loc >= BASE_ID + TM_ISSUE_OFFSET
        raw = pickup_message(ctx, loc, ctx.locations_info[loc], len(vanilla), timber)
        ff8.write_abs(table + off, raw.ljust(len(vanilla) + 1, b"\x00"))


def _text_log(ctx: FF8Context, msg: str, warn: bool = False) -> None:
    if ctx.text_logged != msg:
        (logger.warning if warn else logger.info)(msg)
        ctx.text_logged = msg


DIABLOS_GF = 5
DIABLOS_LOCATION = BASE_ID + 5      # "Magical Lamp: Diablos"


def maintain_lamp_window(ctx: FF8Context) -> None:
    """Every tick. The game refuses the Magical Lamp ("Nothing happened...")
    while GF Diablos is owned — confirmed live 2026-09-30: with the unlock
    byte cleared the same Lamp started the fight at once. A player who got
    Diablos from the multiworld could therefore never do the Lamp check.
    While a real Lamp is held, the check is still open and Diablos came from
    the multiworld, the client hides Diablos for as long as the menu is open
    (and through a battle started from it) and gives him back afterwards. The
    fight's win credits the check through its boss trigger, and the game's
    own hand-over sets the byte again."""
    if not ctx.slot or not ctx.ff8.attached:
        return
    module = ctx.ff8.read_u16(memory.MODULE_DISPATCH)
    in_menu = ctx.ff8.read_u8(memory.IN_MENU) != 0 or module == memory.MODULE_MENU
    in_battle = module in MOMENT_BATTLE_MODULES
    if ctx.lamp_window:
        if in_menu or in_battle:
            return                       # keep him hidden until this is over
        ctx.lamp_window = False
        if DIABLOS_LOCATION in ctx.missing_locations:
            ctx.ff8.set_gf_unlocked(DIABLOS_GF, True)   # menu closed, no fight: give him back
            # Our write, not the game's hand-over: the menu has safe ticks
            # (module 6 with IN_MENU down) that saw him hidden, so his return
            # read as a vanilla grant and sent the check with no fight (live
            # 2026-10-02). A real Lamp fight credits it through its boss trigger.
            ctx.ap_set_gf_flags.add(DIABLOS_GF)
        return
    if not in_menu or DIABLOS_LOCATION not in ctx.missing_locations:
        return
    if DIABLOS_GF not in expected_gf_indices(ctx) or not ctx.ff8.gf_unlocked(DIABLOS_GF):
        return
    if ctx.ff8.count_item(MAGICAL_LAMP_GAME_ID) <= 0:
        return
    ctx.lamp_window = True
    ctx.ff8.set_gf_unlocked(DIABLOS_GF, False)
    if not ctx.lamp_window_logged:
        ctx.lamp_window_logged = True
        logger.info("Magical Lamp: Diablos is set aside while the menu is open so the "
                    "Lamp can be used; he comes back when you close it")


CACTUAR_GF = 13
CACTUAR_ISLAND_SEGMENT = 630    # the island's one world-map segment (wmx region
                                # "Esthar- Cactuar Island", tools/mapgen)
JUMBO_CACTUAR_LOCATIONS = (BASE_ID + 13,       # "Cactuar Island: Jumbo Cactuar"
                           _LOCATION_ID_BY_NAME["Jumbo Cactuar Defeated"])


def maintain_cactuar_window(ctx: FF8Context) -> None:
    """Every tick. The Jumbo Cactuar does not come up out of the sand for a
    party that already owns GF Cactuar, so a player who got the GF from the
    multiworld first lost both of its checks (Discord 2026-11). Same cure as
    the Magical Lamp: while the party stands on Cactuar Island with one of
    those checks open and a multiworld Cactuar, the GF is set aside (through
    a battle started there too) and handed back on leaving. The fight's win
    credits the checks through their boss trigger; the game's own hand-over
    then sets the byte again."""
    if not ctx.slot or not ctx.ff8.attached or not ctx.items_synced:
        return
    module = ctx.ff8.read_u16(memory.MODULE_DISPATCH)
    in_battle = module in MOMENT_BATTLE_MODULES
    on_island = False
    if module == memory.MODULE_WORLDMAP:
        x, y, _z = ctx.ff8.world_pos()
        on_island = world_segment(x, y) == CACTUAR_ISLAND_SEGMENT
    open_checks = any(lid in ctx.missing_locations and lid not in ctx.locations_checked
                      for lid in JUMBO_CACTUAR_LOCATIONS)
    if ctx.cactuar_window:
        if open_checks and (on_island or in_battle):
            return                       # keep him hidden until this is over
        ctx.cactuar_window = False
        if not ctx.ff8.gf_unlocked(CACTUAR_GF):
            # left the island (or opened a menu off it) without the fight:
            # our write, not a vanilla hand-over (see maintain_lamp_window)
            ctx.ff8.set_gf_unlocked(CACTUAR_GF, True)
            ctx.ap_set_gf_flags.add(CACTUAR_GF)
        return
    if not on_island or not open_checks:
        return
    if CACTUAR_GF not in expected_gf_indices(ctx) or not ctx.ff8.gf_unlocked(CACTUAR_GF):
        return
    ctx.cactuar_window = True
    ctx.ff8.set_gf_unlocked(CACTUAR_GF, False)
    if not ctx.cactuar_window_logged:
        ctx.cactuar_window_logged = True
        logger.info("Cactuar Island: GF Cactuar is set aside while you are on the "
                    "island so the Jumbo Cactuar can appear; he comes back when "
                    "you leave. If the giant is not there yet, win or flee one "
                    "battle on the island.")


# --- Phase 4 options: card rules, enemy power, AP multiplier ----------------
TT_RULES_NO_RANDOM = 1          # options.TripleTriadRules
TT_RULES_OPEN_NO_RANDOM = 2


def enforce_tt_rules(ctx: FF8Context) -> None:
    """Safe ticks: keep the region rule bytes at the chosen set. Spreading
    only ever adds bits, so this is re-applied whenever a game changed
    them (triple_triad_rules option; Loto's request, 2026-09-23)."""
    mode = ctx.slot_data.get("triple_triad_rules", 0)
    if not mode:
        return
    changed = ctx.ff8.enforce_tt_rules(clear_random=True,
                                       set_open=(mode == TT_RULES_OPEN_NO_RANDOM))
    if changed and not ctx.tt_rules_logged:
        ctx.tt_rules_logged = True
        logger.info("Triple Triad: the Random rule is kept off everywhere"
                    + (" and Open is kept on" if mode == TT_RULES_OPEN_NO_RANDOM else ""))


def apply_enemy_power(ctx: FF8Context) -> None:
    """Every tick. In combat, scale each freshly loaded enemy slot once to
    enemy_power % (HP, Str, Vit, Mag, Spr). A slot is "fresh" when its max HP
    is not the value we last wrote for it: battle init, a phase change, or a
    replacement enemy (the Tonberry King joining) all re-scale. Out of
    combat the bookkeeping resets. Bosses included — the option is a global
    difficulty dial, not an assist."""
    pct = ctx.slot_data.get("enemy_power", 100) or 100
    if pct >= 100:
        return
    in_combat = (ctx.ff8.read_u16(memory.MODULE_DISPATCH) == memory.MODULE_BATTLE
                 and ctx.ff8.read_u8(memory.POST_BATTLE) == 0)
    if not in_combat:
        if ctx.enemy_power_written:
            ctx.enemy_power_written = {}
        return
    for slot, max_hp in enumerate(ctx.ff8.enemy_max_hps()):
        if max_hp <= 0:
            ctx.enemy_power_written.pop(slot, None)
            continue
        if ctx.enemy_power_written.get(slot) == max_hp:
            continue
        new_max = ctx.ff8.scale_enemy_slot(slot, pct)
        if new_max is not None:
            ctx.enemy_power_written[slot] = new_max
            if not ctx.enemy_power_logged:
                ctx.enemy_power_logged = True
                logger.info(f"Enemy Power: enemies fight at {pct}% (HP, Str, Vit, Mag, Spr)")


def next_gf_ability(gf: int, mask: int, aps: bytes) -> int:
    """The ability a GF moves on to after finishing one: the first in its
    learn list that is neither learned nor already paid for (a full counter
    with the bit down is an ability the lock options are holding back), with
    its prerequisite learned. 0 = nothing left."""
    pre = GF_ABILITY_PREREQ.get(gf, {})
    open_ = [aid for i, aid in enumerate(GF_LEARN_LISTS[gf])
             if not mask >> aid & 1 and aps[i] < GF_ABILITY_AP[aid]]
    for aid in open_:
        if aid not in pre or mask >> pre[aid] & 1:
            return aid
    return open_[0] if open_ else 0


def apply_ap_multiplier(ctx: FF8Context) -> None:
    """Safe ticks. Diff every GF's per-ability AP counters against the last
    safe tick; a counter that rose is this battle's award (the game credits
    the one ability each junctioned GF is learning), and the GF gets
    (mult-1) times that again on the ability it is learning NOW:
      - the same counter when nothing was finished;
      - the next ability's when the award itself finished one (until
        2026-12 that GF got no bonus at all for the battle).
    The game only looks at a counter when it awards AP, so a bonus that
    reaches the ability's cost used to leave it "40/40" and unlearned until
    the next fight (Discord 2026-11). The client now finishes it the way the
    game does: learned bit up, counter at cost, and the GF moves on to its
    next ability (next_gf_ability). AP past the cost is dropped, as in the
    game."""
    mult = ctx.slot_data.get("ap_multiplier", 1) or 1
    if mult <= 1:
        return
    cur = ctx.ff8.gf_ap_arrays()
    masks = [ctx.ff8.gf_abilities(i) for i in range(memory.GF_COUNT)]
    prev, prev_masks = ctx.gf_ap_prev, ctx.gf_mask_prev
    ctx.gf_ap_prev, ctx.gf_mask_prev = cur, masks
    if prev is None or prev_masks is None:
        return
    award, boosted, learned = 0, 0, []
    for gf in range(memory.GF_COUNT):
        gains = [(cur[gf][slot] - prev[gf][slot], slot) for slot in range(memory.GF_AP_LEN)
                 if cur[gf][slot] > prev[gf][slot]]
        if not gains:
            continue
        gain, slot = max(gains)
        lst = GF_LEARN_LISTS[gf]
        if masks[gf] != prev_masks[gf]:
            # the award finished an ability: the bonus goes to its successor
            now = ctx.ff8.gf_learning(gf)
            if now not in lst:
                continue
            slot = lst.index(now)
        if slot >= len(lst) or masks[gf] >> lst[slot] & 1:
            continue                # not a learnable slot, or already learned
        aid = lst[slot]
        cost = GF_ABILITY_AP[aid] or 255
        have = cur[gf][slot]
        if have >= cost:
            continue                # paid for and held back by a lock option
        total = min(cost, have + gain * (mult - 1))
        ctx.ff8.write_gf_ap(gf, slot, total)
        award, boosted = max(award, gain), boosted + 1
        if total >= cost:
            mask = masks[gf] | 1 << aid
            ctx.ff8.write_gf_abilities(gf, mask)
            aps = bytearray(cur[gf])
            aps[slot] = total
            ctx.ff8.set_gf_learning(gf, next_gf_ability(gf, mask, bytes(aps)))
            learned.append(f"{GF_ORDER[gf]} learned {GF_ABILITY_NAMES[aid]}")
    if boosted:
        # keep the baselines in step with our own writes
        ctx.gf_ap_prev = ctx.ff8.gf_ap_arrays()
        ctx.gf_mask_prev = [ctx.ff8.gf_abilities(i) for i in range(memory.GF_COUNT)]
        logger.info(f"AP x{mult}: the battle's {award} AP counted as {award * mult} "
                    f"for {boosted} GF{'s' if boosted != 1 else ''}"
                    + ("; " + ", ".join(learned) if learned else ""))


def restore_spell_names_in_battle(ctx: FF8Context) -> None:
    """A field's draw-point spell renames must not follow the party into
    battle: the enemy Draw list uses the same kernel names, so a soldier
    offered "Meltdown x5" where it had Cure (2026-09-27). Nor into the main
    menu, where the Magic list showed Esuna as "Giant's Tonic" for as long as
    the party stood near that draw point (2026-10-10). maintain_in_game_text
    only runs on safe ticks, which battle never is, so this runs every tick;
    the names come back on the first field tick after the menu closes."""
    kt = ctx.kernel_text
    if kt is None or "magic" not in kt.rendered:
        return
    module = ctx.ff8.read_u16(memory.MODULE_DISPATCH)
    if module in MOMENT_BATTLE_MODULES or module == memory.MODULE_MENU:
        kt.restore(["magic"])


async def maintain_in_game_text(ctx: FF8Context) -> None:
    """Scout the text-bearing checks once per connection, then keep the
    resident kernel names matching (re-applied after a game restart, which
    reloads vanilla; draw-point spells follow the current location). Leaves
    a modded kernel alone. Runs on safe ticks only (field, no menu)."""
    kt = ctx.kernel_text
    if kt is None or not ctx.slot:
        return
    known = ctx.missing_locations | ctx.checked_locations
    if not ctx.text_scouted:
        ctx.text_scouted = True
        wanted = [loc for loc in (list(TEXT_CHECK_ITEMS) + list(TEXT_DRAW_POINTS)
                                  + list(TEXT_PICKUP_LINES))
                  if loc in known and loc not in ctx.locations_info]
        if wanted:
            await ctx.send_msgs([{"cmd": "LocationScouts",
                                  "locations": wanted, "create_as_hint": 0}])
    module = ctx.ff8.read_u16(memory.MODULE_DISPATCH)
    if module == memory.MODULE_MENU:
        return          # the menu is reading the block right now: leave it be
    overrides = text_overrides(ctx)
    if module == memory.MODULE_FIELD:
        field_id = ctx.ff8.field_id()
        overrides["magic"] = text_spell_overrides(ctx, field_id)
        maintain_pickup_text(ctx, field_id)
    for table in ingame_text.TABLES:
        ov = overrides.get(table, {})
        if not ov and table not in kt.rendered:
            continue                        # vanilla and nothing wanted
        if not ov:
            kt.restore([table])             # e.g. walked away from a draw point
            continue
        try:
            ok = kt.apply(table, ov)
        except ValueError as e:             # would not fit: never write a partial
            _text_log(ctx, f"In-game text: {table} names don't fit ({e}); left vanilla", True)
            continue
        if not ok and kt.foreign:
            _text_log(ctx, "In-game text: kernel.bin in this install has a different "
                           "section layout (modded?); names left alone")
        elif ok and kt.modded:
            _text_log(ctx, "In-game text: check names now show their multiworld contents "
                           "(kernel.bin is modded; its record data is kept under our names)")
        elif ok:
            _text_log(ctx, "In-game text: check names now show their multiworld contents")


async def game_watcher(ctx: FF8Context):
    logger.info("FF8 watcher started; waiting for FF8_EN.exe...")
    while not ctx.exit_event.is_set():
        try:
            if not ctx.ff8.attached:
                if ctx.ff8.attach():
                    ctx.attach_hint_logged = None
                    ctx.prev_gf_flags = None  # fresh baseline; no false edges
                    ctx.magic_expected = None
                    ctx.magic_prev_items = None
                    ctx.magic_prev_totals = None     # First Draw baselines
                    ctx.draw_states_prev = None
                    ctx.magic_prev_dream = None
                    ctx.refine_menu_seen = False
                    ctx.refine_battle_seen = False
                    ctx.battle_active = False
                    ctx.party_alive_seen = False
                    ctx.battle_wiped = False
                    ctx.results_seen = False
                    ctx.moment_faked = False  # never restore a fake into a
                    ctx.true_moment = None    # freshly re-attached process
                    ctx.doors_applied = None  # doors are re-applied on the map
                    ctx.early_applied = None
                    ctx.story_prev_moment = None   # any save may be loaded now
                    ctx.load_clock = ctx.load_suspect = None
                    ctx.kernel_text = ingame_text.KernelText(ctx.ff8)
                    ctx.draw_point_defs = read_draw_point_defs(ctx)
                    apply_code_patches(ctx)
                    ctx.draw_patches_on = None
                else:
                    # Say WHY, once per distinct cause: FF8_EN.exe present but
                    # unopenable, or a near-miss exe (Remastered, non-English,
                    # launcher-only) running instead.
                    hint = ctx.ff8.last_attach_error or memory.find_wrong_process()
                    if hint and hint != ctx.attach_hint_logged:
                        logger.warning(hint)
                        ctx.attach_hint_logged = hint
                    await asyncio.sleep(REHOOK_SECONDS)
                    continue

            # Every tick, connected or not: a game closed and started again
            # leaves a dead handle, and nothing below reads until a slot is
            # connected. The client then sat "attached" to the old process
            # and /ff8 answered "reads are failing" (Discord, 2026-10-09).
            ctx.ff8.read_u16(memory.MODULE_DISPATCH)
            if ctx.server and ctx.slot and maintain_single_instance(ctx):
                track_save_load(ctx)
                maintain_draw_point_patches(ctx)
                # Vehicle moment-window + seeding runs every tick, on AND off
                # the world map (seeding must happen off-map), before any moment
                # reader — so track_goal etc. below see the stashed true value.
                update_moment_window(ctx)
                seed_vehicles(ctx)
                withhold_vehicles(ctx)
                enforce_story_keys(ctx)
                track_battle(ctx)
                restore_spell_names_in_battle(ctx)
                apply_enemy_power(ctx)
                maintain_lamp_window(ctx)
                maintain_cactuar_window(ctx)
                track_refine_window(ctx)
                if ctx.slot_data.get("fast_travel"):
                    track_warp_window(ctx)
                await handle_deathlink(ctx)
                # After DeathLink so a death armed this tick stands the assist
                # down at once (no instant win, no HP top-up over a wipe).
                apply_assist(ctx.ff8, ctx.assist, ctx.last_encounter,
                             stand_down=(ctx.pending_deathlink
                                         or ctx.deathlink_received_this_battle))
                apply_enc_none(ctx.ff8, ctx.assist, ctx.ff8.is_safe(),
                               stand_down=ctx.pending_deathlink)
                await track_goal(ctx)
                await publish_area(ctx)
                if ctx.ff8.is_safe() and ctx.items_synced and ctx.load_suspect is None:
                    # items_synced: never baseline or grant against an empty
                    # items_received (a GF the multiworld gave us would read
                    # as a vanilla handout and be intercepted).
                    # load_suspect: the savemap may not be the player's own
                    # right now (track_save_load).
                    new_checks = await detect_checks(ctx)
                    await track_story_goal(ctx)   # after the foreign-save vetting
                    enforce_magic(ctx)
                    if new_checks:
                        await send_checks(ctx, new_checks)
                    await grant_items(ctx)
                    enforce_gf_locks(ctx)
                    enforce_tt_rules(ctx)
                    apply_ap_multiplier(ctx)
                    if ctx.slot_data.get("fast_travel"):
                        maintain_warp_crystal(ctx)   # keys unlock /ff8warp only
                    await maintain_in_game_text(ctx)
            else:
                ctx.door_guard_words = ()    # not ours to enforce right now
        except Exception as e:
            logger.info(f"Lost FF8 process ({type(e).__name__}); re-hooking...")
            ctx.door_guard_words = ()
            abandon_fake(ctx)            # restore if the process is still there;
            ctx.ff8.detach()             # never carry the fake state across a
            release_instance_lock(ctx)   # re-attach. Hand the lock off promptly.
        await asyncio.sleep(POLL_SECONDS)


def launch(*launch_args):
    async def main(args):
        ctx = FF8Context(args.connect, args.password)
        if args.name:
            ctx.auth = args.name
        ctx.server_task = asyncio.create_task(server_loop(ctx), name="server loop")
        # get_base_parser only defines --nogui when the process has a console
        # (sys.stdout); under the windowed ArchipelagoLauncher.exe it doesn't
        # exist, so args.nogui would raise AttributeError and kill the client
        # before its window opens.
        if gui_enabled and not getattr(args, "nogui", False):
            ctx.run_gui()
        ctx.run_cli()
        watcher = asyncio.create_task(game_watcher(ctx), name="FF8Watcher")
        window = asyncio.create_task(moment_window_loop(ctx), name="FF8MomentWindow")
        threading.Thread(target=door_guard, args=(ctx,), name="FF8DoorGuard",
                         daemon=True).start()
        await ctx.exit_event.wait()
        watcher.cancel()
        window.cancel()
        await ctx.shutdown()

    import colorama
    import Utils
    Utils.init_logging("FF8Client")
    parser = get_base_parser(description="Final Fantasy VIII Archipelago Client")
    parser.add_argument("--name", default=None, help="slot name (skips the prompt)")
    # The Launcher passes the WebHost room page's archipelago://slot:pass@host:port
    # link as a positional arg (Component.supports_uri); handle_url_arg turns it
    # into --connect / --name / --password so the client opens pre-connected.
    parser.add_argument("url", nargs="?", help="archipelago:// connection link (from the room page)")
    args = handle_url_arg(parser.parse_args(launch_args), parser=parser)  # base parser provides --nogui
    colorama.init()
    asyncio.run(main(args))
    colorama.deinit()


if __name__ == "__main__":
    launch()
