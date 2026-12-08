"""Regression tests for the Discord reports of 26 Oct - 6 Dec 2026 (round 7).

 1. Propagator checks: the Ragnarok's eight fights share encounter ids (two
    reds are both 85, two greens both 815), so one win credited two checks
    and others never fired. The win now counts per screen (boss_at).
 2. The Ultimecia Castle "Master Room (Life)" draw point (slot 108) cannot be
    reached in the game; it is gone (a newer client sends it for an older
    seed), and the castle's Triple point is in.
 3. "Adel Defeated" fired on arriving at her room (story 3860), before the
    fight.
 4. Phoenix / Gilgamesh checks could not fire for a player who already held
    the multiworld's cameo GF, and a vanilla cameo GF stayed with a player
    whose check for it was sent.
 5. "repossessed 6 Thunder (stock 6 > cap 0)" after a load, and "Another save
    was loaded" in a tutorial.
 6. First Draw / Magic Collection for spells the multiworld sent first.
 7. AP multiplier: "40/40" and not learned until the next battle.
 8. The Ragnarok before the Timber mission; Jumbo Cactuar with GF Cactuar
    owned; a stock of a progressive family's top spell skipping the chain;
    tracker Extras panels drawn over each other.
"""

import asyncio
import json
import os
import struct
import unittest
from unittest import mock

from .. import memory
from ..abilities import GF_ABILITY_AP, GF_ABILITY_PREREQ, GF_LEARN_LISTS
from ..client import (CACTUAR_GF, CACTUAR_ISLAND_SEGMENT, CAMEO_CHECKS,
                      JUMBO_CACTUAR_LOCATIONS, LOAD_STEP_ALLOWANCE,
                      MAGIC_CHECKS_ONLY, RAGNAROK_EARLIEST_MOMENT, FF8Context,
                      apply_ap_multiplier, apply_code_patches, detect_checks,
                      enforce_magic, grant_items, granted_magic_floor,
                      magic_grants, maintain_cactuar_window, next_gf_ability,
                      slot_spell, track_battle, trigger_satisfied,
                      vehicle_blacked_out, world_segment)
from ..items import BASE_ID, ITEM_TABLE, MAGIC_QTY_MAX
from ..locations import (ENC_ADEL, ENC_SEIFER_LP, LOCATION_DATA_BY_NAME,
                         LOCATION_TABLE, PHOENIX_PINION_ITEM, RETIRED_LOCATIONS)
from ..memory import (ALLY_CUR_HP, ALLY_MAX_HP, BATTLE_ALLIES, DREAM_FLAGS,
                      DREAM_GILGAMESH, DREAM_ODIN, DREAM_PHOENIX, ENCOUNTER_ID,
                      FIELD_ID, GAME_MOMENT, MODULE_DISPATCH, POST_BATTLE)
from ..options import MagicAbundance
from ..version import WORLD_VERSION, minor
from . import ALL_TOGGLES_ON, FF8TestBase
from .test_feedback_fixes import DrawCtx
from .test_oct_feedback_round4 import real_ctx
from .test_oct_feedback_round5 import CodeProc
from .test_phase4_options import Ctx as OptionCtx
from .test_story_jump import LoadCtx
from .test_vehicle_window import FakeProc

FLARE, TRIPLE = 15, 34
MASTER_ROOM = "Draw Point: Ultimecia Castle Master Room (Life)"
ITEM_ID = {d.name: BASE_ID + d.id_offset for d in ITEM_TABLE}
LOC_ID = {loc.name: BASE_ID + loc.id_offset for loc in LOCATION_TABLE}


class Trig:
    """Just what trigger_satisfied reads from the context."""

    def __init__(self, moment=0):
        self.ff8 = FakeProc()
        self.ff8.write_u16(GAME_MOMENT, moment)
        self.story_hold = None
        self.won_encounters = set()
        self.won_fights = set()
        self.checked_locations = set()
        self.locations_checked = set()
        self.battle_since_safe = False
        self.prev_item_counts = {}
        self.prev_dream_flags = 0
        self.ap_set_dream_bits = 0

    def fires(self, name):
        snap = self.ff8.snapshot()
        return any(trigger_satisfied(self, k, v, snap, [False] * 16, {})
                   for k, v in LOCATION_DATA_BY_NAME[name].triggers)


def win(ctx, encounter, field):
    """One won battle, started from FIELD, as track_battle sees it."""
    ff8 = ctx.ff8
    ff8.write_u16(FIELD_ID, field)
    ff8.write_u16(ENCOUNTER_ID, encounter)
    ff8.write_u16(BATTLE_ALLIES + ALLY_CUR_HP, 500)
    ff8.write_u16(BATTLE_ALLIES + ALLY_MAX_HP, 500)
    for module, results in ((3, 0), (100, 1), (4, 1), (1, 0)):
        ff8.write_u16(MODULE_DISPATCH, module)
        ff8.write_u8(POST_BATTLE, results)
        track_battle(ctx)


class TestPropagators(unittest.TestCase):
    RED_A = "Ragnarok: Red Propagator (Cargo Bay)"
    RED_B = "Ragnarok: Red Propagator (Cargo Bay Door)"
    GREEN_A = "Ragnarok: Green Propagator"
    GREEN_B = "Ragnarok: Green Propagator (Cargo)"

    def test_a_shared_encounter_counts_on_its_own_screen_only(self):
        ctx = Trig()
        ctx.won_encounters.add(85)
        ctx.won_fights.add((85, 842))
        self.assertTrue(ctx.fires(self.RED_A))
        self.assertFalse(ctx.fires(self.RED_B))
        ctx.won_fights.add((85, 844))
        self.assertTrue(ctx.fires(self.RED_B))

    def test_the_greens_are_told_apart_too(self):
        ctx = Trig()
        ctx.won_fights.add((815, 840))
        self.assertFalse(ctx.fires(self.GREEN_A))
        self.assertTrue(ctx.fires(self.GREEN_B))

    def test_every_propagator_has_its_own_trigger(self):
        props = [loc for loc in LOCATION_TABLE if "Propagator" in loc.name]
        self.assertEqual(len(props), 8)
        self.assertEqual(len({loc.triggers[0] for loc in props}), 8)

    def test_leaving_the_ship_catches_all_eight_up(self):
        ctx = Trig(moment=3150)
        for loc in LOCATION_TABLE:
            if "Propagator" in loc.name:
                self.assertTrue(ctx.fires(loc.name), loc.name)

    def test_the_battle_tracker_records_the_screen(self):
        ctx = DrawCtx()
        with self.assertLogs("Client", level="INFO"):
            win(ctx, 85, 844)
        self.assertIn((85, 844), ctx.won_fights)
        self.assertNotIn((85, 842), ctx.won_fights)
        self.assertIn(85, ctx.won_encounters)

    def test_the_screen_is_the_one_the_fight_started_on(self):
        ctx = DrawCtx()
        ff8 = ctx.ff8
        ff8.write_u16(FIELD_ID, 838)
        ff8.write_u16(ENCOUNTER_ID, 815)
        ff8.write_u16(BATTLE_ALLIES + ALLY_CUR_HP, 500)
        ff8.write_u16(BATTLE_ALLIES + ALLY_MAX_HP, 500)
        ff8.write_u16(MODULE_DISPATCH, 3)
        track_battle(ctx)
        ff8.write_u16(FIELD_ID, 840)             # the game moved on mid-fight
        ff8.write_u16(MODULE_DISPATCH, 4)
        ff8.write_u8(POST_BATTLE, 1)
        track_battle(ctx)
        ff8.write_u16(MODULE_DISPATCH, 1)
        ff8.write_u8(POST_BATTLE, 0)
        with self.assertLogs("Client", level="INFO"):
            track_battle(ctx)
        self.assertEqual(ctx.won_fights, {(815, 838)})


class TestDrawPointTable(unittest.TestCase):
    def test_the_unreachable_master_room_point_is_gone(self):
        self.assertNotIn(MASTER_ROOM, LOC_ID)
        self.assertNotIn(BASE_ID + 408, LOC_ID.values())
        self.assertFalse(any(("draw", 108) in loc.triggers for loc in LOCATION_TABLE))

    def test_the_castle_triple_point_is_a_check(self):
        loc = LOCATION_DATA_BY_NAME["Draw Point: Ultimecia Castle Wilderness (Triple)"]
        self.assertEqual(loc.id_offset, 399)
        self.assertEqual(loc.triggers, (("draw", 99),))
        self.assertEqual(slot_spell(DrawCtx(), 99), TRIPLE)


class TestAdel(unittest.TestCase):
    NAME = "Lunatic Pandora: Adel Defeated"

    def test_reaching_her_room_is_not_the_win(self):
        self.assertFalse(Trig(moment=3860).fires(self.NAME))
        self.assertFalse(Trig(moment=4004).fires(self.NAME))

    def test_the_fight_or_time_compression_is(self):
        ctx = Trig(moment=3860)
        ctx.won_encounters.add(ENC_ADEL)
        self.assertTrue(ctx.fires(self.NAME))
        self.assertTrue(Trig(moment=4005).fires(self.NAME))


class TestCameoChecks(unittest.TestCase):
    def test_gilgamesh_needs_the_seifer_win_and_the_odin_check(self):
        ctx = Trig()
        ctx.won_encounters.add(ENC_SEIFER_LP)
        self.assertFalse(ctx.fires("Gilgamesh Arrives"))
        ctx.locations_checked.add(LOC_ID["Centra Ruins: Odin Defeated"])
        self.assertTrue(ctx.fires("Gilgamesh Arrives"))
        ctx.won_encounters.clear()
        self.assertFalse(ctx.fires("Gilgamesh Arrives"))

    @staticmethod
    def run_ticks(steps, items=()):
        async def go():
            ctx = FF8Context(None, None)
            ctx.ff8 = FakeProc()
            ctx.slot = 1
            ctx.slot_data = {}
            ctx.send_msgs = mock.AsyncMock()
            ctx.missing_locations = set(LOC_ID.values())
            ctx.locations_checked = set()
            ctx.save_fingerprint = 0x1234
            ctx.items_received = [mock.Mock(item=i, player=1) for i in items]
            ctx.ff8.write_u16(GAME_MOMENT, 5)
            ctx.ff8.write_u16(MODULE_DISPATCH, memory.MODULE_FIELD)
            try:
                return ctx, await steps(ctx)
            finally:
                await ctx.shutdown()
        return asyncio.run(go())

    def test_a_pinion_used_in_battle_is_the_phoenix_check(self):
        async def steps(ctx):
            ctx.ff8.add_item(PHOENIX_PINION_ITEM, 2)
            await detect_checks(ctx)                     # baseline
            ctx.ff8.write_u8(DREAM_FLAGS, DREAM_PHOENIX)  # the multiworld's own GF
            ctx.ap_set_dream_bits = DREAM_PHOENIX
            ctx.battle_since_safe = True                 # a battle ran...
            ctx.ff8.remove_item(PHOENIX_PINION_ITEM)     # ...and a Pinion went
            return await detect_checks(ctx)
        ctx, sent = self.run_ticks(steps)
        self.assertEqual(sent, [LOC_ID["Phoenix Summoned"]])
        self.assertFalse(ctx.battle_since_safe)

    def test_a_pinion_refined_or_sold_is_not(self):
        async def steps(ctx):
            ctx.ff8.add_item(PHOENIX_PINION_ITEM, 2)
            await detect_checks(ctx)
            ctx.ff8.remove_item(PHOENIX_PINION_ITEM)     # in a menu: no battle
            first = await detect_checks(ctx)
            ctx.battle_since_safe = True                 # a later fight, no Pinion
            return first + await detect_checks(ctx)
        _ctx, sent = self.run_ticks(steps)
        self.assertEqual(sent, [])

    def test_a_vanilla_cameo_is_taken_back_once_its_check_is_in(self):
        async def steps(ctx):
            ctx.ff8.write_u8(DREAM_FLAGS, DREAM_ODIN | DREAM_GILGAMESH | DREAM_PHOENIX)
            ctx.locations_checked = {CAMEO_CHECKS[DREAM_ODIN], CAMEO_CHECKS[DREAM_PHOENIX]}
            with self.assertLogs("Client", level="INFO") as logs:
                await grant_items(ctx)
            return logs.output
        ctx, logs = self.run_ticks(steps)
        # Odin and Phoenix go; Gilgamesh's check is still open, so he stays
        # until detect_checks has sent it
        self.assertEqual(ctx.ff8.read_u8(DREAM_FLAGS), DREAM_GILGAMESH)
        self.assertEqual(sum("taken back" in line for line in logs), 2)

    def test_an_older_seed_gets_the_unreachable_draw_point_at_the_castle(self):
        retired = BASE_ID + 408
        self.assertEqual([d.name for d in RETIRED_LOCATIONS], [MASTER_ROOM])

        async def steps(ctx):
            ctx.missing_locations = {retired}        # the old seed still has it
            await detect_checks(ctx)                 # baseline
            early = await detect_checks(ctx)
            ctx.ff8.write_u16(GAME_MOMENT, 4020)     # inside the castle
            ctx.story_prev_moment = 4020
            with self.assertLogs("Client", level="INFO"):
                return early, await detect_checks(ctx)
        _ctx, (early, sent) = self.run_ticks(steps)
        self.assertEqual(early, [])
        self.assertEqual(sent, [retired])

    def test_a_new_seed_never_sees_the_retired_point(self):
        async def steps(ctx):
            ctx.missing_locations.discard(BASE_ID + 408)
            ctx.ff8.write_u16(GAME_MOMENT, 4020)
            await detect_checks(ctx)
            return await detect_checks(ctx)
        _ctx, sent = self.run_ticks(steps)
        self.assertNotIn(BASE_ID + 408, sent)

    def test_the_multiworlds_own_cameo_is_kept(self):
        async def steps(ctx):
            ctx.locations_checked = {CAMEO_CHECKS[DREAM_PHOENIX]}
            await grant_items(ctx)
            await grant_items(ctx)
        ctx, _ = self.run_ticks(steps, items=[ITEM_ID["GF Phoenix"]])
        self.assertTrue(ctx.ff8.read_u8(DREAM_FLAGS) & DREAM_PHOENIX)


class TestMagicLedgerFloor(unittest.TestCase):
    CHECKS_ONLY = {"magic_mode": MAGIC_CHECKS_ONLY}

    def test_granted_stock_survives_a_stale_ledger(self):
        async def steps(ctx):
            await grant_items(ctx)                  # Flare x5 delivered, header stamped
            self.assertEqual(granted_magic_floor(ctx), {FLARE: 5})
            ctx.magic_expected = {}                 # another save's ledger: cap 0
            ctx.magic_last_moment = 1400
            enforce_magic(ctx)
        ctx = real_ctx(steps, [ITEM_ID["Flare x5"]], slot_data=self.CHECKS_ONLY)
        self.assertEqual(ctx.ff8.snapshot().magic_totals().get(FLARE), 5)
        self.assertEqual(ctx.magic_expected[FLARE], 5)

    def test_the_baseline_is_never_below_what_was_granted(self):
        async def steps(ctx):
            await grant_items(ctx)
            ctx.ff8.remove_magic(FLARE, 5)          # a half-read savemap: no stock yet
            ctx.magic_expected = None
            enforce_magic(ctx)                      # baseline
            ctx.ff8.add_magic(FLARE, 5)             # the real save arrives
            enforce_magic(ctx)
        ctx = real_ctx(steps, [ITEM_ID["Flare x5"]], slot_data=self.CHECKS_ONLY)
        self.assertEqual(ctx.ff8.snapshot().magic_totals().get(FLARE), 5)

    def test_a_draw_past_the_grant_is_still_taken_back(self):
        async def steps(ctx):
            await grant_items(ctx)
            enforce_magic(ctx)
            ctx.ff8.add_magic(FLARE, 3)             # drawn
            with self.assertLogs("Client", level="INFO"):
                enforce_magic(ctx)
        ctx = real_ctx(steps, [ITEM_ID["Flare x5"]], slot_data=self.CHECKS_ONLY)
        self.assertEqual(ctx.ff8.snapshot().magic_totals().get(FLARE), 5)

    def test_the_floor_counts_only_what_this_save_was_given(self):
        async def steps(ctx):
            await grant_items(ctx)
            ctx.items_received.append(mock.Mock(item=ITEM_ID["Flare x5"], player=1))
            self.assertEqual(granted_magic_floor(ctx), {FLARE: 5})   # cursor still 1
        real_ctx(steps, [ITEM_ID["Flare x5"]], slot_data=self.CHECKS_ONLY)


class TestSaveSignature(unittest.TestCase):
    @staticmethod
    def counters(ctx, steps, won, fled=0):
        ctx.ff8.write_u32(memory.STEPS, steps)
        ctx.ff8.write_u32(memory.BATTLES_WON, won)
        ctx.ff8.write_u16(memory.BATTLES_ESCAPED, fled)

    def test_a_save_inside_the_clock_window_is_still_a_load(self):
        # a minute in the load screen, then a save five minutes "ahead": the
        # clock alone called it the same timeline
        ctx = LoadCtx()
        self.counters(ctx, 5000, 50)
        ctx.at(7000, 100.0)
        ctx.at(7001, 100.5)
        self.counters(ctx, 4200, 41)                   # an older branch
        with self.assertLogs("Client", level="INFO") as logs:
            ctx.at(7300, 160.0)
            self.assertEqual(ctx.magic_expected, "kept")   # a suspicion first
            self.assertIsNotNone(ctx.load_suspect)
            ctx.at(7301, 160.5)
        self.assertIsNone(ctx.magic_expected)
        self.assertIsNone(ctx.load_suspect)
        self.assertTrue(any("Another save was loaded" in line for line in logs.output))

    def test_walking_and_fighting_is_not_a_load(self):
        ctx = LoadCtx()
        self.counters(ctx, 5000, 50)
        ctx.at(7000, 100.0)
        with self.assertNoLogs("Client", level="INFO"):
            for i in range(1, 6):
                self.counters(ctx, 5000 + 40 * i, 50 + i // 3, i // 4)
                ctx.at(7000 + i, 100.0 + i / 2)
                self.assertIsNone(ctx.load_suspect)
        self.assertEqual(ctx.magic_expected, "kept")

    def test_a_tutorial_swap_that_starts_before_the_menu_flag(self):
        # v0.10.0 took this for a load on the spot: the tutorial's own data
        # is in the savemap one tick before the menu flag goes up
        ctx = LoadCtx()
        self.counters(ctx, 5000, 50)
        ctx.at(7000, 100.0)
        with self.assertNoLogs("Client", level="INFO"):
            self.counters(ctx, 0, 0)
            ctx.at(12, 100.5)                          # swapped, flag still down
            self.assertIsNotNone(ctx.load_suspect)
            for i in range(4):
                ctx.at(12 + i, 101.0 + i / 2, in_menu=True)
            self.counters(ctx, 5000 + LOAD_STEP_ALLOWANCE, 50)
            ctx.at(7004, 103.5)                        # the real save is back
        self.assertIsNone(ctx.load_suspect)
        self.assertEqual(ctx.magic_expected, "kept")

    def test_the_old_clock_with_other_counters_is_a_load(self):
        ctx = LoadCtx()
        self.counters(ctx, 5000, 50)
        ctx.at(7000, 100.0)
        with self.assertLogs("Client", level="INFO"):
            self.counters(ctx, 0, 0)
            ctx.at(12, 100.5)
            ctx.at(13, 101.0, in_menu=True)
            self.counters(ctx, 4990, 49)               # same clock, a battle fewer
            ctx.at(7003, 103.0)
            ctx.at(7004, 103.5)
        self.assertIsNone(ctx.magic_expected)


class TestBattleSweeps(unittest.TestCase):
    @staticmethod
    def proc():
        ff8 = CodeProc()
        ff8.write_bytes(memory.MAGIC_CAST_DRAWN_CALL, memory.MAGIC_CAST_DRAWN_CALL_BYTES)
        for offset, vanilla, _ in memory.MAGIC_SWEEP_PATCHES:
            ff8.write_bytes(offset, vanilla)
        return ff8

    def test_the_two_sites_are_the_mask_writes(self):
        # or [eax + 0x1CFE95C], dl in the battle-start and battle-end sweeps
        self.assertEqual([offset + 0x400000 for offset, _, _ in memory.MAGIC_SWEEP_PATCHES],
                         [0x48B84E, 0x48B93B])
        for _, vanilla, patched in memory.MAGIC_SWEEP_PATCHES:
            self.assertEqual(vanilla[:3], bytes.fromhex("091485"))
            self.assertEqual(struct.unpack_from("<I", vanilla, 3)[0],
                             memory.MAGIC_DRAWN + 0x400000)
            self.assertEqual(patched, memory.NOP7)
            self.assertEqual(len(memory.NOP7), 7)

    def test_both_sweeps_are_switched_off(self):
        ctx = mock.Mock(ff8=self.proc())
        apply_code_patches(ctx)
        self.assertTrue(ctx.sweeps_off)
        self.assertFalse(ctx.sweep_clean)        # one clean tick first
        for offset, _, patched in memory.MAGIC_SWEEP_PATCHES:
            self.assertEqual(ctx.ff8.read_bytes(offset, 7), patched)
        apply_code_patches(ctx)                  # a second attach
        self.assertTrue(ctx.sweeps_off)

    def test_one_foreign_site_leaves_both_alone(self):
        ff8 = self.proc()
        last = memory.MAGIC_SWEEP_PATCHES[1][0]
        ff8.write_bytes(last, bytes.fromhex("e9aabbccdd9090"))
        ctx = mock.Mock(ff8=ff8)
        with self.assertLogs("Client", level="WARNING"):
            apply_code_patches(ctx)
        self.assertFalse(ctx.sweeps_off)
        first, vanilla, _ = memory.MAGIC_SWEEP_PATCHES[0]
        self.assertEqual(ff8.read_bytes(first, 7), vanilla)

    @staticmethod
    def granted(sweeps_off):
        ctx = DrawCtx()
        ctx.sweeps_off = sweeps_off
        ctx.set_stock(0, 0, FLARE, 5)
        ctx.magic_pending.add(FLARE)
        ctx.tick()
        return ctx

    def test_draw_cast_counts_once_the_sweeps_are_off(self):
        ctx = self.granted(sweeps_off=True)
        ctx.tick()
        ctx.set_drawn(FLARE)                     # only Draw -> Cast writes it now
        ctx.tick()
        self.assertTrue(ctx.drawn(FLARE))
        self.assertNotIn(FLARE, ctx.magic_pending)

    def test_a_bit_from_before_the_patch_is_housekeeping(self):
        ctx = DrawCtx()
        ctx.sweeps_off = True                    # patched this tick
        ctx.set_stock(0, 0, FLARE, 5)
        ctx.set_drawn(FLARE)                     # the sweep of an earlier battle
        ctx.magic_pending.add(FLARE)
        ctx.tick()
        self.assertFalse(ctx.drawn(FLARE))
        self.assertIn(FLARE, ctx.magic_pending)

    def test_with_the_sweeps_running_the_bit_means_nothing(self):
        ctx = self.granted(sweeps_off=False)
        ctx.set_drawn(FLARE)
        ctx.tick()
        self.assertFalse(ctx.drawn(FLARE))
        self.assertIn(FLARE, ctx.magic_pending)


class TestProgressiveStocks(unittest.TestCase):
    @staticmethod
    def ctx(names, progressive=True):
        return mock.Mock(slot_data={"progressive_magic": int(progressive)},
                         items_received=[mock.Mock(item=ITEM_ID[n], player=1, location=i)
                                         for i, n in enumerate(names)])

    def test_a_stock_tops_up_the_stage_already_unlocked(self):
        prog, stock = "Progressive Fire", "Firaga Stock"
        grants = magic_grants(self.ctx([stock, prog, stock, prog, stock, prog, stock]))
        spells = [grants[i][0] for i in sorted(grants)]
        #         stock  prog  stock  prog  stock  prog  stock
        self.assertEqual(spells, [1, 1, 1, 2, 2, 3, 3])
        self.assertIn("tops up", grants[0][2])
        self.assertNotIn("tops up", grants[6][2])

    def test_a_stock_never_gives_more_than_its_own_spell(self):
        names = ["Progressive Fire"] * 3 + ["Fire Stock", "Fira Stock"]
        grants = magic_grants(self.ctx(names))
        self.assertEqual((grants[3][0], grants[4][0]), (1, 2))

    def test_without_progressive_magic_a_stock_is_itself(self):
        grants = magic_grants(self.ctx(["Firaga Stock"], progressive=False))
        self.assertEqual(grants[0][0], 3)

    def test_other_spells_are_not_touched(self):
        grants = magic_grants(self.ctx(["Flare Stock", "Flare x5"]))
        self.assertEqual((grants[0][0], grants[1][:2]), (FLARE, (FLARE, 5)))

    def test_the_answer_depends_on_position_only(self):
        names = ["Firaga Stock", "Progressive Fire", "Progressive Fire", "Firaga Stock"]
        ctx = self.ctx(names)
        whole = magic_grants(ctx)
        self.assertEqual(magic_grants(ctx, 1), {0: whole[0]})
        self.assertEqual(magic_grants(ctx, 3), {i: whole[i] for i in range(3)})

    def test_the_family_stocks_are_in_the_progressive_pool(self):
        from ..items import FILLER_WEIGHTS_PROGRESSIVE, PROGRESSIVE_SUBSUMED
        self.assertIn("Firaga Stock", FILLER_WEIGHTS_PROGRESSIVE)
        self.assertNotIn("Firaga Stock", PROGRESSIVE_SUBSUMED)


class TestApMultiplierFinishesAbilities(unittest.TestCase):
    GF = 0

    def setUp(self):
        lst = GF_LEARN_LISTS[self.GF]
        pre = GF_ABILITY_PREREQ.get(self.GF, {})
        # an ability with no prerequisite and a cost worth multiplying
        self.slot = next(i for i, aid in enumerate(lst)
                         if aid not in pre and GF_ABILITY_AP[aid] >= 20)
        self.aid = lst[self.slot]
        self.cost = GF_ABILITY_AP[self.aid]

    def ap(self, ctx, slot):
        return ctx.ff8.gf_ap_arrays()[self.GF][slot]

    def test_a_bonus_that_pays_the_cost_teaches_the_ability(self):
        ctx = OptionCtx(ap_multiplier=4)
        ctx.ff8.write_gf_ap(self.GF, self.slot, self.cost - 6)
        ctx.ff8.set_gf_learning(self.GF, self.aid)
        apply_ap_multiplier(ctx)                                 # baseline
        ctx.ff8.write_gf_ap(self.GF, self.slot, self.cost - 4)   # +2, x4 = +8
        with self.assertLogs("Client", level="INFO") as logs:
            apply_ap_multiplier(ctx)
        mask = ctx.ff8.gf_abilities(self.GF)
        self.assertTrue(mask >> self.aid & 1)
        self.assertEqual(self.ap(ctx, self.slot), self.cost)
        nxt = ctx.ff8.gf_learning(self.GF)
        self.assertNotEqual(nxt, self.aid)
        self.assertEqual(nxt, next_gf_ability(self.GF, mask, ctx.ff8.gf_ap_arrays()[self.GF]))
        self.assertIn("learned", logs.output[0])
        self.assertIn("2 AP counted as 8", logs.output[0])
        with self.assertNoLogs("Client", level="INFO"):
            apply_ap_multiplier(ctx)                             # our own writes

    def test_an_award_that_finishes_one_carries_the_bonus_on(self):
        ctx = OptionCtx(ap_multiplier=4)
        ctx.ff8.write_gf_ap(self.GF, self.slot, self.cost - 2)
        ctx.ff8.set_gf_learning(self.GF, self.aid)
        apply_ap_multiplier(ctx)
        # the game: +2 finishes it, the bit goes up, the GF moves on
        mask = ctx.ff8.gf_abilities(self.GF) | 1 << self.aid
        ctx.ff8.write_gf_ap(self.GF, self.slot, self.cost)
        ctx.ff8.write_gf_abilities(self.GF, mask)
        succ = next_gf_ability(self.GF, mask, ctx.ff8.gf_ap_arrays()[self.GF])
        ctx.ff8.set_gf_learning(self.GF, succ)
        with self.assertLogs("Client", level="INFO"):
            apply_ap_multiplier(ctx)
        succ_slot = GF_LEARN_LISTS[self.GF].index(succ)
        self.assertEqual(self.ap(ctx, succ_slot), min(GF_ABILITY_AP[succ], 6))
        self.assertEqual(self.ap(ctx, self.slot), self.cost)

    def test_the_next_ability_respects_prerequisites_and_held_ones(self):
        lst = GF_LEARN_LISTS[self.GF]
        pre = GF_ABILITY_PREREQ.get(self.GF, {})
        aps = bytearray(memory.GF_AP_LEN)
        nxt = next_gf_ability(self.GF, 0, bytes(aps))
        self.assertIn(nxt, lst)
        self.assertNotIn(nxt, pre)
        # paid for but held back by a lock option: skipped
        aps[lst.index(nxt)] = GF_ABILITY_AP[nxt]
        self.assertNotEqual(next_gf_ability(self.GF, 0, bytes(aps)), nxt)
        # everything learned: nothing
        full = 0
        for aid in lst:
            full |= 1 << aid
        self.assertEqual(next_gf_ability(self.GF, full, bytes(aps)), 0)


class TestRagnarokHold(unittest.TestCase):
    def test_held_until_the_timber_mission(self):
        self.assertEqual(RAGNAROK_EARLIEST_MOMENT, 205)
        for moment in (0, 30, 204):
            self.assertTrue(vehicle_blacked_out("ragnarok", moment), moment)
        for moment in (205, 300, 2000):
            self.assertFalse(vehicle_blacked_out("ragnarok", moment), moment)


def island_xy():
    col, row = CACTUAR_ISLAND_SEGMENT % 32, CACTUAR_ISLAND_SEGMENT // 32
    return (col * 8192 + 100 - 0x60000 + 0x40000, row * 8192 + 100 - 0x48000 + 0x30000)


class CactuarCtx:
    def __init__(self, owned=True):
        self.ff8 = FakeProc()
        self.slot = 1
        self.items_synced = True
        self.items_received = ([mock.Mock(item=ITEM_ID["GF Cactuar"])] if owned else [])
        self.missing_locations = set(JUMBO_CACTUAR_LOCATIONS)
        self.locations_checked = set()
        self.ap_set_gf_flags = set()
        self.cactuar_window = False
        self.cactuar_window_logged = False
        self.ff8.set_gf_unlocked(CACTUAR_GF, True)
        self.go(0, 0)

    def go(self, x, y, module=memory.MODULE_WORLDMAP):
        self.ff8.write_bytes(memory.WORLD_POS, struct.pack("<3i", x, y, 0))
        self.ff8.write_u16(MODULE_DISPATCH, module)
        maintain_cactuar_window(self)

    @property
    def has_gf(self):
        return self.ff8.gf_unlocked(CACTUAR_GF)


class TestCactuarWindow(unittest.TestCase):
    def test_the_island_is_where_the_map_says(self):
        self.assertEqual(world_segment(*island_xy()), CACTUAR_ISLAND_SEGMENT)
        self.assertNotEqual(world_segment(0, 0), CACTUAR_ISLAND_SEGMENT)

    def test_the_gf_is_set_aside_on_the_island_and_through_the_fight(self):
        ctx = CactuarCtx()
        self.assertTrue(ctx.has_gf)                  # elsewhere: untouched
        with self.assertLogs("Client", level="INFO"):
            ctx.go(*island_xy())
        self.assertFalse(ctx.has_gf)
        ctx.go(*island_xy(), module=memory.MODULE_BATTLE)
        self.assertFalse(ctx.has_gf)
        # the win: both checks go out and the game hands its own Cactuar over
        ctx.locations_checked |= set(JUMBO_CACTUAR_LOCATIONS)
        ctx.ff8.set_gf_unlocked(CACTUAR_GF, True)
        ctx.go(*island_xy())
        self.assertTrue(ctx.has_gf)
        self.assertFalse(ctx.cactuar_window)
        self.assertEqual(ctx.ap_set_gf_flags, set())

    def test_leaving_without_the_fight_hands_him_back(self):
        ctx = CactuarCtx()
        with self.assertLogs("Client", level="INFO"):
            ctx.go(*island_xy())
        ctx.go(0, 0)
        self.assertTrue(ctx.has_gf)
        self.assertIn(CACTUAR_GF, ctx.ap_set_gf_flags)   # our write, not a check

    def test_nothing_happens_once_the_checks_are_in(self):
        ctx = CactuarCtx()
        ctx.locations_checked |= set(JUMBO_CACTUAR_LOCATIONS)
        ctx.go(*island_xy())
        self.assertTrue(ctx.has_gf)

    def test_a_party_without_the_multiworld_gf_is_left_alone(self):
        ctx = CactuarCtx(owned=False)
        ctx.go(*island_xy())
        self.assertTrue(ctx.has_gf)
        self.assertFalse(ctx.cactuar_window)


class TestPoolAndOptions(unittest.TestCase):
    def test_the_new_filler_packs(self):
        grants = {d.name: d.grant for d in ITEM_TABLE}
        self.assertEqual(grants["Energy Crystal Pack"], ("item", 68, 2))
        self.assertEqual(grants["Dragon Fang Pack"], ("item", 126, 4))
        self.assertEqual(grants["Remedy+ Pack"], ("item", 17, 3))
        self.assertEqual(grants["Steel Pipe Pack"], ("item", 66, 3))
        self.assertEqual(grants["Malboro Tentacle Pack"], ("item", 136, 3))

    def test_magic_abundance_is_gentler_by_default(self):
        self.assertEqual(MagicAbundance.default, 75)
        self.assertEqual(MAGIC_QTY_MAX, 100)

    def test_selphies_first_remodel_is_a_fishermans_horizon_check(self):
        self.assertEqual(LOCATION_DATA_BY_NAME["Weapon Remodel: Selphie"].region,
                         "Fisherman's Horizon")

    def test_version_helper(self):
        self.assertEqual(minor("0.10.3"), (0, 10))
        self.assertEqual(minor("0.11.0"), minor("0.11.7"))
        self.assertNotEqual(minor("0.10.0"), minor("0.11.0"))
        self.assertEqual(len(minor(WORLD_VERSION)), 2)


class TestTrackerExtras(unittest.TestCase):
    def test_no_two_extras_pins_share_a_spot(self):
        path = os.path.join(os.path.dirname(os.path.dirname(__file__)),
                            "tracker", "locations", "locations.json")
        with open(path, encoding="utf-8") as f:
            tree = json.load(f)
        pins = []

        def walk(node):
            pins.extend((m["x"], m["y"]) for m in node.get("map_locations", [])
                        if m["map"] == "extras")
            for child in node.get("children", []):
                walk(child)
        for node in tree:
            walk(node)
        self.assertGreater(len(pins), 100)
        self.assertEqual(len(pins), len(set(pins)))


class TestWorldSide(FF8TestBase):
    options = ALL_TOGGLES_ON | {"vehicle_unlocks": True, "story_keys": "off"}

    def test_the_seed_carries_its_version(self):
        self.assertEqual(self.world.fill_slot_data()["world_version"], WORLD_VERSION)

    def test_the_draw_point_swap_reaches_the_world(self):
        names = {loc.name for loc in self.multiworld.get_locations(self.player)}
        self.assertNotIn(MASTER_ROOM, names)
        self.assertIn("Draw Point: Ultimecia Castle Wilderness (Triple)", names)

    def test_the_ragnarok_alone_opens_nothing_before_timber(self):
        from BaseClasses import CollectionState
        state = CollectionState(self.multiworld)
        before = {loc.name for loc in self.multiworld.get_reachable_locations(state, self.player)}
        state.collect(self.get_item_by_name("Ragnarok"), prevent_sweep=True)
        after = {loc.name for loc in self.multiworld.get_reachable_locations(state, self.player)}
        self.assertEqual(after, before)


if __name__ == "__main__":
    unittest.main()
