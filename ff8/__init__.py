"""Final Fantasy VIII Archipelago world (Steam 2013 PC version).

The story plays out vanilla; the game's reward moments (GF acquisitions, story/boss
beats, unique item handouts) become multiworld checks, and the bundled memory-hook
client suppresses vanilla rewards and delivers the multiworld's items instead.
"""

import json
import pkgutil
from typing import Any, ClassVar

from BaseClasses import ItemClassification, LocationProgressType, Region, Tutorial
from Options import OptionError
from worlds.AutoWorld import WebWorld, World
from worlds.generic.Rules import add_item_rule, add_rule, set_rule
from worlds.LauncherComponents import Component, Type, components, launch_subprocess

from .abilities import (COMMAND_ABILITY_IDS, GF_ABILITY_NAMES,
                        GF_LEARN_LISTS, GF_SIGNATURE_ABILITIES,
                        JUNCTION_LOCK_GROUPS, prereq_chain)
from .items import (ABILITY_LOCK_TABLE, COMMAND_LOCK_TABLE, DEFAULT_FILLER,
                    FILLER_TABLE, FILLER_WEIGHTS, FILLER_WEIGHTS_CHECKS_ONLY,
                    FILLER_WEIGHTS_PROGRESSIVE, GAME_NAME, GF_ORDER,
                    ITEM_DATA_BY_NAME, ITEM_TABLE, JUNCTION_LOCK_TABLE, KEY_TABLE,
                    MAGIC_PARTY_CAPACITY, MAGIC_QTY_MAX, MAGIC_QTY_MIN,
                    MAGIC_TIERS, PROGRESSIVE_MAGIC_COUNTS, PROGRESSIVE_TABLE,
                    STOCK_TABLE, TRAP_TABLE, TRAP_WEIGHTS, VEHICLE_TABLE, WARP_TABLE,
                    FF8Item, item_name_groups, item_name_to_id,
                    starter_magic_kit)
from .locations import (LOCATION_DATA_BY_NAME, LOCATIONS_BY_GROUP, RANDOM_ABOLITION_LOCATIONS,
                        FF8Location, location_name_groups, location_name_to_id)
from .options import FF8Options, OPTION_GROUPS, OPTION_PRESETS
from .regions import (EARLY_ENTRY_AREAS, EDEA_GOAL_LAST_BEAT, HUBS, HUB_SHIP_FROM, RAGNAROK_ITEM,
                      REGION_CHAIN, SHIP_EARLIEST_BEAT, STORY_KEY_AREAS, STORY_KEY_BEATS,
                      STORY_KEY_PREFIX,
                      STORY_KEY_PRECOLLECTED, VEHICLE_BEATS, key_areas_of_location,
                      early_area_gated, early_region_name, gate_requirements,
                      logic_region, story_key_name, story_pass_windows)
from . import memory
from .version import WORLD_VERSION
from .warp import WARP_BY_KEY


# tiered_magic: share of magic copies that sort one tier early or late.
MAGIC_TIER_SHIFT_CHANCE = 1 / 3


def _reads_magic_drawn(kind: str, value) -> bool:
    """True when a trigger reads the magic_drawn_once bitmask — i.e. the check
    can only be satisfied by drawing magic (First Draw marquees are flag_bit
    on its bytes, the magic-collection ladder is popcount_ge over it)."""
    if kind == "flag_bit":
        return (memory.MAGIC_DRAWN <= value[0]
                < memory.MAGIC_DRAWN + memory.MAGIC_DRAWN_LEN)
    if kind == "popcount_ge":
        return value[0] == memory.MAGIC_DRAWN
    return False


def _notify_client_starting():
    """Tell the Launcher user the click worked. The spawned client re-imports
    every installed world before its window appears (tens of seconds on a cold
    antivirus cache), and the WebHost link's client-picker dialog gives no
    feedback of its own, so a silent gap here reads as "nothing happened".
    Best-effort: purely cosmetic, must never block or fail the launch."""
    try:
        from Utils import is_kivy_running
        if not is_kivy_running():
            return
        from kivy.metrics import dp
        from kivymd.uix.snackbar import MDSnackbar, MDSnackbarText
        MDSnackbar(
            MDSnackbarText(text="FF8 Client is starting — its window can take a minute to appear."),
            y=dp(24), pos_hint={"center_x": 0.5}, size_hint_x=0.8,
        ).open()
    except Exception:
        pass


def launch_client(*args):
    _notify_client_starting()
    try:
        from .client import launch
        launch_subprocess(launch, name="FF8Client", args=args)
    except Exception:
        # A failure here is otherwise invisible: the Launcher swallows it and
        # the click just "does nothing". Surface it and keep it in the log.
        import logging
        import traceback
        logging.exception("FF8 Client failed to start")
        try:
            from Utils import messagebox
            messagebox("FF8 Client failed to start", traceback.format_exc(), error=True)
        except Exception:
            pass
        raise


components.append(Component(
    "FF8 Client", func=launch_client, component_type=Type.CLIENT,
    game_name=GAME_NAME, supports_uri=True,
    description="Client for Final Fantasy VIII (Steam 2013)",
))


class FF8Web(WebWorld):
    theme = "ocean"
    option_groups = OPTION_GROUPS
    options_presets = OPTION_PRESETS
    tutorials = [Tutorial(
        "Setup Guide",
        "A guide to setting up Final Fantasy VIII for Archipelago.",
        "English", "setup_en.md", "setup/en", ["ff8_arch"],
    )]


def _ut_name_mapping() -> dict[str, int]:
    """Universal Tracker node/section -> AP location id (generated alongside
    the PopTracker pack by tools/gen_tracker_pack.py)."""
    try:
        raw = pkgutil.get_data(__name__, "tracker/ut_name_mapping.json")
    except (OSError, ImportError):
        raw = None
    return json.loads(raw.decode("utf-8")) if raw else {}


class FF8World(World):
    """Final Fantasy VIII follows SeeD mercenary Squall Leonhart against the sorceress
    Ultimecia. Guardian Forces, key items, and story rewards are shuffled into the
    multiworld; junction what the multiworld gives you and finish the war."""

    game = GAME_NAME
    web = FF8Web()
    options_dataclass = FF8Options
    options: FF8Options
    topology_present = True

    # --- Universal Tracker (FarisTheAncient) integration ---
    # Regenerates from slot data alone (every option that shapes the world is
    # in fill_slot_data and re-applied in generate_early), and shows the
    # PopTracker pack's three maps (world / region board / GF abilities) as
    # UT map pages straight from the apworld package.
    ut_can_gen_without_yaml = True
    tracker_world: ClassVar[dict[str, Any]] = {
        "map_page_folder": "tracker",
        "map_page_maps": "maps/maps.json",
        "map_page_locations": "locations/locations.json",
        "poptracker_name_mapping": _ut_name_mapping(),
    }

    @staticmethod
    def interpret_slot_data(slot_data: dict[str, Any]) -> dict[str, Any]:
        return slot_data

    def generate_early(self) -> None:
        passthrough = getattr(self.multiworld, "re_gen_passthrough", None)
        if passthrough and self.game in passthrough:
            # UT regeneration: our slot data IS the option dict.
            for key, value in passthrough[self.game].items():
                option = getattr(self.options, key, None)
                if option is not None and hasattr(type(option), "from_any"):
                    setattr(self.options, key, type(option).from_any(value))

    item_name_to_id = item_name_to_id
    location_name_to_id = location_name_to_id
    item_name_groups = item_name_groups
    location_name_groups = location_name_groups

    def create_item(self, name: str) -> FF8Item:
        data = ITEM_DATA_BY_NAME[name]
        classification = data.classification
        if name in item_name_groups["Vehicles"] and self.options.vehicle_unlocks:
            # Logic routes the travel hubs (and, under vehicle_gates, the
            # piloting beats) through the vehicle items, so they must count.
            classification = ItemClassification.progression
        return FF8Item(name, classification, item_name_to_id[name], self.player)

    def create_event(self, name: str) -> FF8Item:
        return FF8Item(name, ItemClassification.progression, None, self.player)

    def beat_chain(self) -> list[str]:
        """The story beats that exist in this seed's world. The edea goal ends
        the game at the Deling City parade, so the chain stops at Galbadia and
        nothing (locations, hubs, warps) past it is created."""
        if self.options.goal == "edea":
            return REGION_CHAIN[:REGION_CHAIN.index(EDEA_GOAL_LAST_BEAT) + 1]
        return list(REGION_CHAIN)

    def create_regions(self) -> None:
        menu = Region("Menu", self.player, self.multiworld)
        self.multiworld.regions.append(menu)

        enabled_groups = ["core"]
        if self.options.draw_point_checks:
            enabled_groups.append("draw")
        if self.options.world_draw_point_checks:
            enabled_groups.append("world_draw")
        if self.options.triple_triad_checks:
            enabled_groups.append("tt")
            if self.options.triple_triad_rule_checks:
                enabled_groups.append("tt_rules")
        # A fixed rule set (Random removed by the client) would complete the
        # abolition checks by itself: leave them out of the game.
        dropped = (set(RANDOM_ABOLITION_LOCATIONS)
                   if self.options.triple_triad_rules != "vanilla" else set())
        if self.options.optional_boss_checks:
            enabled_groups.append("boss_extra")
        if self.options.rare_card_checks:
            enabled_groups.append("cards")
        if self.options.sidequest_checks:
            enabled_groups.append("sidequest")
        if self.options.magazine_checks:
            enabled_groups.append("magazine")
        if self.options.stat_checks:
            enabled_groups.append("stats")
        if self.options.gf_ability_checks:
            enabled_groups.append("abilities")

        # The edea goal ends the game at the Deling City parade, so the world
        # simply stops after the Galbadia arc: later beats (and every check
        # in them) are never created, and nothing references them.
        chain = self.beat_chain()
        # Travel hubs: vehicle-only world-map content. A hub whose vanilla
        # grant beat was truncated away (edea goal) goes with it, like every
        # other post-Disc-1 location.
        hubs = [hub for hub, (grant_beat, _v) in HUBS.items() if grant_beat in chain]
        # Early-entry areas (regions.EARLY_REGIONS): the same shape as a hub,
        # holding the area's first-opening checks (regions.logic_region).
        early_areas = [a for a in EARLY_ENTRY_AREAS if STORY_KEY_AREAS[a].first_beat in chain]
        region_names = list(chain) + hubs + [early_region_name(a) for a in early_areas]

        regions: dict[str, Region] = {}
        for region_name in region_names:
            region = Region(region_name, self.player, self.multiworld)
            regions[region_name] = region
            self.multiworld.regions.append(region)
        for table_region in list(chain) + hubs:
            loc_names = [name for group in enabled_groups
                         for name in LOCATIONS_BY_GROUP.get(group, {}).get(table_region, [])
                         if name not in dropped]
            for loc_name in loc_names:
                region = regions[logic_region(loc_name, table_region)]
                region.add_locations({loc_name: location_name_to_id[loc_name]}, FF8Location)
                if LOCATION_DATA_BY_NAME[loc_name].missable:
                    # One-window draw points only ever hold filler; a missed
                    # sparkle must never strand another world's progression.
                    self.get_location(loc_name).progress_type = LocationProgressType.EXCLUDED

        # Story-gate events: "Cleared: X" sits in X and unlocks the next beat.
        for region_name in chain[:-1]:
            event = FF8Location(self.player, f"Cleared: {region_name}", None, regions[region_name])
            event.place_locked_item(self.create_event(f"Cleared: {region_name}"))
            regions[region_name].locations.append(event)

        goal_event = {"omega": "Omega Weapon Defeated",
                      "edea": "Edea Defeated"}.get(
            self.options.goal.current_key, "Ultimecia Defeated")
        victory = FF8Location(self.player, goal_event, None, regions[chain[-1]])
        victory.place_locked_item(self.create_event("Victory"))
        regions[chain[-1]].locations.append(victory)

        menu.connect(regions[chain[0]])
        vehicle_gates = bool(self.options.vehicle_unlocks) and bool(self.options.vehicle_gates)
        for prev, nxt in zip(chain, chain[1:]):
            needed = gate_requirements(
                self.options.story_gates.current_key, nxt,
                self.options.gfs_required_for_disc3.value,
                bool(self.options.character_locks), bool(self.options.junction_locks),
                bool(self.options.command_locks))
            vehicle = VEHICLE_BEATS.get(nxt) if vehicle_gates else None
            # story_keys: story makes the doors the main line walks through
            # hard gates: the beat needs its keys (fill places them earlier).
            keys = (STORY_KEY_BEATS.get(nxt, ())
                    if self.options.story_keys == "story" else ())
            regions[prev].connect(regions[nxt],
                                  rule=self._beat_rule(prev, needed, vehicle, keys))

        # Hubs: from the vanilla grant beat (free), and with the vehicle item
        # from the first beat a ship can be flown in (SHIP_EARLIEST_BEAT, or
        # the hub's own later beat) when vehicles are in the pool. Under vehicle_gates the
        # grant beat already requires the item, so both edges agree.
        for hub in hubs:
            grant_beat, vehicle = HUBS[hub]
            regions[grant_beat].connect(regions[hub])
            if self.options.vehicle_unlocks:
                # HUB_SHIP_FROM: the ship edge may start at a later beat (the
                # islands need a Disc 3 party, not just the ship).
                origin = regions[HUB_SHIP_FROM.get(hub, SHIP_EARLIEST_BEAT)]
                origin.connect(regions[hub], rule=lambda state, v=vehicle:
                               state.has(v, self.player))

        # Early-entry areas: from the door's first-opening beat (vanilla), and
        # from SHIP_EARLIEST_BEAT with the ship. A door the entrance script gates on the
        # story moment needs story keys on as well (the client lowers the gate
        # only when it holds the door table); each check's own key rule
        # (set_rules) then asks for the key.
        key_areas = set(self.story_key_areas())
        ship_from = chain.index(SHIP_EARLIEST_BEAT)
        for area in early_areas:
            region = regions[early_region_name(area)]
            first_beat = STORY_KEY_AREAS[area].first_beat
            regions[first_beat].connect(region)
            if (self.options.vehicle_unlocks and chain.index(first_beat) > ship_from
                    and (not early_area_gated(area) or area in key_areas)):
                regions[SHIP_EARLIEST_BEAT].connect(
                    region, rule=lambda state: state.has(RAGNAROK_ITEM, self.player))

        self.multiworld.completion_condition[self.player] = \
            lambda state: state.has("Victory", self.player)

    def _beat_rule(self, prev: str, needed: dict[str, int], vehicle: str | None,
                   keys: tuple[str, ...] = ()):
        """Entry rule for the beat after `prev`: its Cleared event, the ladder
        counts (item group -> minimum count, precollected included), the
        vehicle item when vehicle_gates withholds the vanilla one, and the
        story keys whose doors the beat walks through (story_keys: story)."""
        event = f"Cleared: {prev}"
        groups = tuple(needed.items())

        def rule(state) -> bool:
            if not state.has(event, self.player):
                return False
            for group, count in groups:
                if not state.has_group(group, self.player, count):
                    return False
            if vehicle is not None and not state.has(vehicle, self.player):
                return False
            return state.has_all(keys, self.player)
        return rule

    def story_key_areas(self) -> list[str]:
        """Areas whose key exists in this seed: story_keys on and the door's
        first beat inside the (possibly truncated) chain."""
        if self.options.story_keys == "off":
            return []
        chain = self.beat_chain()
        return [area for area, data in STORY_KEY_AREAS.items()
                if data.first_beat in chain]

    def _progressive_magic_active(self) -> bool:
        # Progressive magic only means something where granted caps are the
        # magic economy; under vanilla draws it would just be worse filler.
        return bool(self.options.progressive_magic) \
            and self.options.magic_mode == "checks_only"

    def create_items(self) -> None:
        # Option-conditional tables stay out of the base pool and join below.
        conditional = ({d.name for d in PROGRESSIVE_TABLE}
                       | {d.name for d in ABILITY_LOCK_TABLE}
                       | {d.name for d in JUNCTION_LOCK_TABLE}
                       | {d.name for d in COMMAND_LOCK_TABLE}
                       | {d.name for d in VEHICLE_TABLE}
                       | {d.name for d in WARP_TABLE}
                       | {d.name for d in KEY_TABLE})
        pool_names = [d.name for d in ITEM_TABLE
                      if d.name not in {f.name for f in FILLER_TABLE}
                      and d.name not in {t.name for t in TRAP_TABLE}
                      and d.name not in conditional]

        gf_names = sorted(item_name_groups["GFs"])
        for gf in self.random.sample(gf_names, self.options.starting_gfs.value):
            pool_names.remove(gf)
            self.multiworld.push_precollected(self.create_item(gf))

        progressive = self._progressive_magic_active()
        if self.options.magic_mode == "checks_only":
            # Starter junction fuel: draws yield nothing in this mode, so
            # without it the early game has no magic at all. starter_magic
            # scales it (none / basic / generous); progressive_magic swaps in
            # the stage-1 chain items.
            starter_kit = starter_magic_kit(self.options.starter_magic.value,
                                            progressive)
            for name in starter_kit:
                self.multiworld.push_precollected(self.create_item(name))
        else:
            starter_kit = []
        if progressive:
            # Fixed copy counts (not filler weights): the pool always carries
            # every not-precollected stage, so full power is always reachable.
            counts = dict(PROGRESSIVE_MAGIC_COUNTS)
            for name in starter_kit:
                if name in counts:
                    counts[name] -= 1
            for name, count in counts.items():
                pool_names += [name] * count

        char_names = sorted(item_name_groups["Character Unlocks"])
        if self.options.character_locks:
            # One random character junctions from the start so the party is
            # never Squall-only power; the other four unlocks are in the pool.
            starter = self.random.choice(char_names)
            pool_names.remove(starter)
            self.multiworld.push_precollected(self.create_item(starter))
        else:
            for name in char_names:
                pool_names.remove(name)

        if self.options.ability_locks:
            pool_names += [d.name for d in ABILITY_LOCK_TABLE]
        if self.options.junction_locks:
            # One random junction right from the start: something is always
            # junctionable once a GF arrives, and the guaranteed precollect
            # keeps the client's lock enforcement armed from the first sync.
            junction_names = [d.name for d in JUNCTION_LOCK_TABLE]
            starter = self.random.choice(junction_names)
            junction_names.remove(starter)
            self.multiworld.push_precollected(self.create_item(starter))
            pool_names += junction_names
        if self.options.vehicle_unlocks:
            pool_names += [d.name for d in VEHICLE_TABLE]
        key_areas = self.story_key_areas()
        for area in key_areas:
            if self.options.story_keys == "story" and area in STORY_KEY_PRECOLLECTED:
                # The opening doors: owned from the start so the first hour
                # never waits on another world (regions.STORY_KEY_PRECOLLECTED).
                self.multiworld.push_precollected(self.create_item(story_key_name(area)))
            else:
                pool_names.append(story_key_name(area))
        if self.options.fast_travel and not key_areas:
            # Only destinations that exist in this seed's world: an edea seed
            # must not ship Disc 2/3 warps that lead to nowhere in logic.
            # Story keys carry their own warps, so the two never coexist.
            chain = self.beat_chain()
            pool_names += [d.name for d in WARP_TABLE
                           if WARP_BY_KEY[d.grant[1]].region in chain]
        if self.options.command_locks:
            # Draw Command comes precollected: drawing gates the draw-point
            # economy (~224 checks all-on) and the magic-drawn/scanned stats,
            # so shipping without it leaves too much of the world dark and
            # makes accidental self-droughts easy. Magic/GF/Item are the pool
            # items; the Draw logic rules stay as belt-and-braces.
            self.multiworld.push_precollected(self.create_item("Draw Command"))
            pool_names += [d.name for d in COMMAND_LOCK_TABLE
                           if d.name != "Draw Command"]

        pool = [self.create_item(name) for name in pool_names]

        total_locations = len(self.multiworld.get_unfilled_locations(self.player))
        if len(pool) > total_locations:
            raise OptionError(
                f"FF8 ({self.player_name}): {len(pool)} non-filler items but "
                f"only {total_locations} locations. The lock options "
                "(ability/junction/command locks) add many items — enable "
                "more check groups (GF ability checks, draw points, ...), "
                "turn a lock option off, or (on the edea goal, which removes "
                "every post-Disc-1 location) both.")
        while len(pool) < total_locations:
            pool.append(self.create_item(self.get_filler_item_name()))
        self.multiworld.itempool += pool

    # id(item) -> the tier post_fill sorted that magic copy at (tests read it)
    magic_sort_tier: dict[int, int]

    def post_fill(self) -> None:
        """Tiered magic: re-sort this world's magic items among the multiworld
        locations fill scattered them to, so lower tiers land in earlier
        logical spheres. Only our own magic moves, and only between locations
        that already held it, so every other placement — and all logic — is
        untouched. (Progression balancing runs after this and can nudge sphere
        boundaries, but it never moves filler, so the ordering keeps.)"""
        if not self.options.tiered_magic:
            return
        sphere_of: dict[Any, int] = {}
        for index, sphere in enumerate(self.multiworld.get_spheres()):
            for location in sphere:
                sphere_of[location] = index
        unreachable = len(sphere_of) + 1

        locations = [loc for loc in self.multiworld.get_filled_locations()
                     if loc.item.player == self.player
                     and loc.item.name in MAGIC_TIERS and not loc.locked]
        # Shuffle before the stable sort so same-sphere order carries no
        # fill-order bias, then selection-sort items by tier along the
        # sphere order. A swap only happens when both locations accept the
        # exchanged items (excluded slots hold filler only, and foreign
        # item_rules are honored), so the result is always as valid as the
        # fill we started from.
        self.random.shuffle(locations)
        locations.sort(key=lambda loc: sphere_of.get(loc, unreachable))
        # Each copy sorts at its own tier, or one tier away for a third of
        # them: the maintainer asked for less predictable spell strength
        # (2026-10-23), and a lucky Firaga in the first hour is part of it.
        tier_of = self.magic_sort_tier = {}
        for loc in locations:
            tier = MAGIC_TIERS[loc.item.name]
            if self.random.random() < MAGIC_TIER_SHIFT_CHANCE:
                tier = self.random.choice([t for t in (tier - 1, tier + 1) if 0 <= t <= 2])
            tier_of[id(loc.item)] = tier

        def accepts(location, item) -> bool:
            if (location.progress_type == LocationProgressType.EXCLUDED
                    and ItemClassification.useful in item.classification):
                return False
            return location.item_rule(item)

        items = [loc.item for loc in locations]
        for i, location in enumerate(locations):
            best = i if accepts(location, items[i]) else None
            for j in range(i + 1, len(items)):
                if (best is not None
                        and tier_of[id(items[j])] >= tier_of[id(items[best])]):
                    continue
                if not accepts(location, items[j]):
                    continue
                if not accepts(locations[j], items[i]):
                    continue
                best = j
                if tier_of[id(items[j])] == 0:
                    break
            if best is not None and best != i:
                items[i], items[best] = items[best], items[i]
                locations[i].item, locations[best].item = items[i], items[best]
                items[i].location, items[best].location = locations[i], locations[best]

    def set_rules(self) -> None:
        # The edea goal truncates the world at Disc 1, so any rule that names
        # a location must first check the location was created at all.
        existing = {loc.name for loc in self.multiworld.get_locations(self.player)}
        if "Magical Lamp: Diablos" in existing:
            set_rule(self.get_location("Magical Lamp: Diablos"),
                     lambda state: state.has("Magical Lamp", self.player))
        if "Solomon Ring: Doomtrain" in existing:
            set_rule(self.get_location("Solomon Ring: Doomtrain"),
                     lambda state: state.has("Solomon Ring", self.player))
        # GF ability checks need the GF itself in hand; draw-dependent checks
        # need someone who can actually draw. Using a draw point (or drawing
        # in battle) requires a party member with the Draw command, i.e. at
        # least one junctioned GF — and under command_locks, the "Draw
        # Command" item too, else fill could bury Draw Command behind a draw
        # point (a genuine soft-lock). The enemies-scanned ladder additionally
        # needs Magic to cast the Scan it draws (Scan Stock is filler, so
        # logic can't count on it).
        command_locks = bool(self.options.command_locks)
        key_areas = set(self.story_key_areas())
        for location in self.multiworld.get_locations(self.player):
            if location.address is None:
                continue
            data = LOCATION_DATA_BY_NAME[location.name]
            # Story keys: a check inside a keyed area needs the door open
            # (the Queen of Cards' cards need every door she can stand behind).
            keys = tuple(story_key_name(a) for a in key_areas_of_location(location.name)
                         if a in key_areas)
            if keys:
                add_rule(location, lambda state, req=keys:
                         state.has_all(req, self.player))
            if data.requires_gf is not None:
                set_rule(location, lambda state, item=f"GF {GF_ORDER[data.requires_gf]}":
                         state.has(item, self.player))
            draw_dep = (data.group in ("draw", "world_draw")
                        or any(_reads_magic_drawn(k, v) for k, v in data.triggers))
            scan_dep = any(k == "popcount_ge" and v[0] == memory.ENEMIES_SCANNED
                           for k, v in data.triggers)
            if draw_dep or scan_dep:
                add_rule(location, lambda state:
                         state.has_group("GFs", self.player, 1))
                if command_locks:
                    needed = (("Draw Command", "Magic Command") if scan_dep
                              else ("Draw Command",))
                    add_rule(location, lambda state, req=needed:
                             state.has_all(req, self.player))
        # Lock options hold completeAbilities bits down, so a "GF Mastered"
        # check (bits_all over the 22-ability learn list) additionally needs
        # every lock item covering a bit in that list. A LEARN check needs no
        # item for its own ability — the learn edge fires before the
        # revocation — but the game only offers an ability once its
        # prerequisite is learned (abilities.GF_ABILITY_PREREQ), and a lock
        # holding that prerequisite down hides it: the learn check needs the
        # lock items along its prerequisite chain. The party ladder keeps
        # enough headroom without items (test_abilities, prerequisites counted).
        if self.options.gf_ability_checks:
            for gf, gf_name in enumerate(GF_ORDER):
                needed = sorted({name for aid in GF_LEARN_LISTS[gf]
                                 for name in self._lock_items_for(gf, aid)})
                if needed and f"{gf_name} Mastered" in existing:
                    add_rule(self.get_location(f"{gf_name} Mastered"),
                             lambda state, req=tuple(needed):
                             state.has_all(req, self.player))
                for aid in GF_SIGNATURE_ABILITIES[gf]:
                    name = f"{gf_name} Learns {GF_ABILITY_NAMES[aid]}"
                    chain = sorted({item for pre in prereq_chain(gf, aid)
                                    for item in self._lock_items_for(gf, pre)})
                    if chain and name in existing:
                        add_rule(self.get_location(name),
                                 lambda state, req=tuple(chain):
                                 state.has_all(req, self.player))
        # Story keys open world-map doors; on Disc 4 there is no world map to
        # use one on, so a key found in Ultimecia's Castle is dead weight
        # (Discord, 2026-09-30: the Lunatic Pandora Laboratory key sat there).
        for location in self.multiworld.get_locations(self.player):
            if (location.address is not None
                    and LOCATION_DATA_BY_NAME[location.name].region == "Ultimecia's Castle"):
                add_item_rule(location, lambda item: not (
                    item.player == self.player and item.name.startswith(STORY_KEY_PREFIX)))

    def _lock_items_for(self, gf: int, aid: int) -> list[str]:
        """The lock items (under this seed's options) that hold GF `gf`'s
        ability `aid` down until they arrive."""
        gf_name = GF_ORDER[gf]
        out: list[str] = []
        if self.options.ability_locks and aid in GF_SIGNATURE_ABILITIES[gf]:
            out.append(f"{gf_name}: {GF_ABILITY_NAMES[aid]}")
        if self.options.junction_locks:
            out += [GF_ABILITY_NAMES[primary]
                    for primary, bits in JUNCTION_LOCK_GROUPS.items() if aid in bits]
        if self.options.command_locks:
            out += [f"{name} Command" for name, cid in COMMAND_ABILITY_IDS.items()
                    if cid == aid]
        return out

    def get_filler_item_name(self) -> str:
        if self.random.randrange(100) < self.options.trap_chance.value:
            names = [t.name for t in TRAP_TABLE]
            return self.random.choices(names, weights=[TRAP_WEIGHTS[n] for n in names])[0]
        if self.options.magic_mode == "checks_only":
            weights = (FILLER_WEIGHTS_PROGRESSIVE
                       if self._progressive_magic_active()
                       else FILLER_WEIGHTS_CHECKS_ONLY)
        else:
            weights = FILLER_WEIGHTS
        names = [f.name for f in FILLER_TABLE if weights[f.name] > 0]
        return self.random.choices(names, weights=[weights[n] for n in names])[0]

    def magic_quantities(self) -> dict[str, int]:
        """Checks-only magic: the amount each placed copy of this world's
        spell stocks and progressive magic grants, keyed "finder:location"
        (what a NetworkItem carries). The copies share magic_abundance % of
        the party's capacity, scaled to the goal's share of the story, each
        give or take half and at most MAGIC_QTY_MAX (a short world with few
        magic slots gets less than its share). Rolled once per seed."""
        if self._magic_quantities is None:
            self._magic_quantities = self._roll_magic_quantities()
        return self._magic_quantities

    _magic_quantities: dict[str, int] | None = None

    def _roll_magic_quantities(self) -> dict[str, int]:
        if self.options.magic_mode != "checks_only":
            return {}
        names = {d.name for d in STOCK_TABLE} | {d.name for d in PROGRESSIVE_TABLE}
        copies = sorted((loc for loc in self.multiworld.get_filled_locations()
                         if loc.address is not None and loc.item.player == self.player
                         and loc.item.name in names),
                        key=lambda loc: (loc.player, loc.address))
        if not copies:
            return {}
        target = (self.options.magic_abundance.value / 100 * MAGIC_PARTY_CAPACITY
                  * len(self.beat_chain()) / len(REGION_CHAIN))
        weights = [self.random.uniform(0.5, 1.5) for _ in copies]
        scale = target / sum(weights)
        return {f"{loc.player}:{loc.address}":
                min(MAGIC_QTY_MAX, max(MAGIC_QTY_MIN, 5 * round(w * scale / 5)))
                for loc, w in zip(copies, weights)}

    def fill_slot_data(self) -> dict:
        data = self.options.as_dict(
            "goal", "starting_gfs", "gfs_required_for_disc3", "magic_mode",
            "magic_abundance",
            "refined_magic", "starter_magic", "progressive_magic", "tiered_magic",
            "character_locks", "ability_locks", "junction_locks",
            "command_locks", "vehicle_unlocks", "vehicle_gates", "fast_travel",
            "story_keys", "story_gates", "trap_chance",
            "draw_point_checks", "world_draw_point_checks",
            "triple_triad_checks", "triple_triad_rule_checks", "triple_triad_rules",
            "enemy_power", "ap_multiplier", "optional_boss_checks", "rare_card_checks",
            "sidequest_checks", "magazine_checks", "stat_checks",
            "gf_ability_checks", "death_link",
        )
        # The door table the client enforces (regions.STORY_KEY_AREAS), so
        # neither the client nor a tracker hard-codes offsets.
        data["story_key_areas"] = {
            area: {"lock": [list(p) for p in STORY_KEY_AREAS[area].lock],
                   "unlock": [list(p) for p in STORY_KEY_AREAS[area].unlock],
                   "story_beats": list(STORY_KEY_AREAS[area].story_beats),
                   "pass": [list(w) for w in story_pass_windows(area)],
                   "warp": STORY_KEY_AREAS[area].warp,
                   "segments": list(STORY_KEY_AREAS[area].segments),
                   "wm_fields": list(STORY_KEY_AREAS[area].wm_fields),
                   "early": STORY_KEY_AREAS[area].early}
            for area in self.story_key_areas()}
        data["magic_quantities"] = self.magic_quantities()
        # Which apworld made the seed: the client says so when its own version
        # differs (a player on an old client with a new seed, or the reverse,
        # is the first thing to rule out in a bug report).
        data["world_version"] = WORLD_VERSION
        return data
