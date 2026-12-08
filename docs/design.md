# FF8 Archipelago — Design Document (v0.1, 2026-08-26)

Target: **Final Fantasy VIII, Steam 2013 (`FF8_EN.exe`)** · Scope: **Core** (GFs, key items, story/boss
beats, draw points later) · Status: scaffold — addresses researched, in-game verification pending.

Companion research: [ff8-internals.md](research/ff8-internals.md), [archipelago-api.md](research/archipelago-api.md).
Post-beta feature set (ability locks, progressive magic, bounties, TrapLink/EnergyLink…):
[feature-spec-v0.2.md](feature-spec-v0.2.md) (2026-09-02, from the FF/KH AP-integration survey).

---

## 1. Architecture

One `.apworld` package (`ff8/`) containing both halves, following the KH2 / FF12 Open World pattern:

```
┌──────────────────┐   generation    ┌──────────────────────┐
│ apworld: World   │ ──────────────► │ AP server (room)     │
│ items/locations/ │                 └─────────▲────────────┘
│ regions/options  │                           │ websocket (AP protocol)
└──────────────────┘                 ┌─────────┴────────────┐
                                     │ FF8Client (Python,   │
                                     │ CommonContext +      │
                                     │ pymem, in apworld)   │
                                     └─────────▲────────────┘
                                               │ Read/WriteProcessMemory
                                     ┌─────────┴────────────┐
                                     │ FF8_EN.exe (2013)    │
                                     │ static savemap in    │
                                     │ module memory        │
                                     └──────────────────────┘
```

**No game-file patching in v1.** The 2013 port keeps the entire live savemap at *static module-relative
offsets* (see research §1), so a pure external memory client can both detect checks and grant/suppress
items. File patching (Deling/Hext, as Maelstrom does) is reserved for v2 features that need it (draw
point spell randomization, per-location pickup text). In-game *item names* are an exception that needs
no file: the resident kernel.bin block is static (research §3), so the client rewrites item-check names
and, per field screen, draw-point spell names in memory to show their multiworld contents
(ff8/text.py, ff8/fields.py) and restores them on exit; the "Received [X]!" pickup lines are
rewritten the same way in the field's resident message table (ff8/pickups.py). The Magical Lamp and
Solomon Ring are also multiworld items that occupy the same inventory slot, so their check rename
lasts only while the check is unchecked and no real one has been received; after that the slot keeps
its vanilla name and gets a description saying what using it does (a beta player used a Lamp renamed
"Lute Tablet" and got Diablos).

## 2. Randomization model

The story itself is **not** randomized — FF8 is linear and progresses vanilla. What's randomized is
*what you get* at the game's reward moments. Every reward moment becomes an AP **location**; the
vanilla reward is suppressed by the client and the AP item pool is distributed across the multiworld.

### Locations (checks), v1

Each location carries one or more **triggers** (any satisfied → check fires):

| Trigger | Mechanism |
|---|---|
| `story` | `game moment` (savemap var 256 @ `+0x18FEAB8`) reaches a threshold — auto-catches-up after offline play |
| `boss` | battle-victory detection: fight flag (`+0x1678CA4`) 1→0 transition credited to the encounter ID (`+0x1996DA8`) seen during the battle — the autosplitter's pattern. Makes boss/draw GF checks fire even when AP already delivered that GF |
| `gf_flag` | GF unlock-flag rising edge not caused by the client = vanilla grant; plus an attach-time catch-up rule (flag set + GF never received + location unchecked → vanilla grant happened offline) |
| `item` | unique item ID appears in inventory array → remove + send check |
| `draw` | draw point slot leaves the Full state: 2-bit fields (0=Full/1=Half/2=Empty/3=Exhausted), 4 per byte from `+0x18FEA2C`, slot N at byte `N//4` bits `(N%4)*2` (ff8-memory README "Field - Draw Points"). Nonzero = drawn → auto-catches-up offline; a point that refills to Full unseen is caught on the next draw |
| `tt_wins` | Triple Triad total-wins u8 (`+0x18FEFAC`) reaches a threshold — state-based, auto-catch-up |
| `flag_bit` | byte at a module offset has given bits set. Used for the CC Group quest bitmasks: Jack/Club/Diamond/Spade/Hearts = bits 0,1,4,2,3 of `+0x18FEB95` (live-verified); Dr. Kadowaki/Joker/King = bits 1/4/5 of `+0x18FEB93` (Hyne `tt_players_bgu_dialogs2`; Joker's bit matches Leviathan-card ownership in 50/50 legit library saves, 2026-08-31) |
| `item_own` | inventory holds ≥ 1 of a game item ID — state-based and **non-intercepting** (magazines stay with the player; Combat King / Pet Pals teach limits when read) |
| `u8_ge` / `u32_ge` | unsigned int at a module offset reaches a threshold (battles-won ladder on MISC2 `victory_count` `+0x18FE934`, SeeD `testLevel` `+0x18FE98B`) |
| `byteflag_ge` | count of bytes in [OFF, OFF+LEN) with all MASK bits set ≥ N: chocobo-forests solved ladder (7 quest vars at `+0x18FEC20`, 0x80 = solved, order-agnostic) |
| `bits_ge` | popcount(u32 at offset & mask) ≥ N: the Ultimecia Castle seal **bitmask** `+0x18FEB06` (one bit per broken seal, order-agnostic ladder), settled offline against the save library 2026-08-31 |
| `weapon` | a character record's equipped `weaponID` (`+0x09`) is in a kernel-id range: weapon remodels. Until v0.9.0 these read MISC1 `unlocked_weapons` `+0x18FE750`, which the exe shows is the junk shop's list (a bit is set when the shop opens and the weapon is affordable with the parts in hand), so the checks went out without a remodel (2026-10-10) |
| `cards_owned` | distinct Triple Triad cards ever obtained ≥ N: commons with the bit-7 "seen" flag (77 bytes at TTCARDS `+0x18FEF38`; low 7 bits = held qty, which refining drains) + set rare bits |
| `bits_all` | every bit of a mask set across LEN bytes: a GF's 22-ability learn list in its `completeAbilities[16]` (record `+20`, bit = Hyne ability id) — "GF Mastered" checks (2026-09-01) |
| `gf_abilities_ge` | abilities learned beyond each GF's new-game default mask, summed over the 16 records (max 244). Default masks are unanimous across the save library (`memory.GF_ABILITY_DEFAULTS`), so a multiworld-granted GF never contributes on receipt |

v1 groups: 16 GF acquisitions (`gf_flag` + `boss` where the source is a battle; study
panels get a `story` 30 fallback), ~13 story/boss beats (`story`/`boss`), 2 key-item
handouts (`item`). Known gaps: Doomtrain (Solomon Ring use) and Tonberry King (no
distinct encounter ID) are `gf_flag`-only — their checks can't fire if AP granted that
GF first. Draw points: **99 named field-screen draw points** behind the
`draw_point_checks` option (`"???"` slots and hidden world-map points excluded); the
15 in one-window areas (D-District Prison, Missile Base, Galbadia Garden, White SeeD
Ship, Lunar Base, Lunatic Pandora Laboratory dream) are `LocationProgressType.EXCLUDED`
so they only ever hold filler. Battle-victory credit is withheld when the party was
wiped (all occupied battle-ally slots `+0x1927B18` stride `0xD0` at 0 HP after being
seen alive) so a loss — including a DeathLink kill — can't fake a boss check.

Location **groups** gate check sets behind options (`LocationData.group`): `core`
(33: GFs, story/boss beats incl. Gerogero 104 + Seifer-LP 795, key items), `draw` (99),
`tt` (15: win ladder 5/15/30/60/100 on the wins u16, unique-card ladder
10/20/35/50/70 via `cards_owned`, + 5 CC members Jack..Heart) behind
`triple_triad_checks`, `boss_extra` (26: Odin 317 — timer-expiry game-over could
false-credit, accepted; Omega 462 EXCLUDED; UFO sightings 745-748 — any battle end
counts, that IS the sighting; UFO?? 749; PuPu 750; 8 castle bosses — Sphinxaur IS in
the reference as "Sphynxaur" 363, gap closed 2026-08-27; Ultima Weapon 354 + Jumbo
Cactuar 712 kill checks split from their GF locations; 8 Ragnarok Propagators —
red pair 85/86, purple/green/yellow 814-819, all mandatory story kills) behind
`optional_boss_checks`, `cards` (33 rare cards via
ownership bits at `+0x18FEFA6`, Hyne TTCARDS+110, name order = Hyne card list 77+i;
Angelo/Shiva/Laguna/Gilgamesh cards missable→EXCLUDED) behind `rare_card_checks`,
`sidequest` (48: 15 blue magics — bits of `+0x18FE76C` CONFIRMED; 6 Angelo tricks —
bits of `+0x18FE773` CONFIRMED; Timber Maniacs popcount ladder on `+0x18FEAE8`,
bit-order agnostic, 9/12 tiers EXCLUDED; Phoenix/Gilgamesh cameo events — edge-based
`dream_flag` on MISC2 dream byte `+0x18FE97A` (bits decoded offline 2026-08-31:
b1 Odin/b2 Phoenix/b3 Gilgamesh — clears Odin —/b4 Angelo disabled/b5 Angel Wing),
both EXCLUDED; battles-won ladder 25/50/100/200 on MISC2 `victory_count`
`+0x18FE934`; SeeD written tests 5/10/20/30 on MISC2 `testLevel` `+0x18FE98B`;
weapon remodels — first remodel per main character + 6 ultimate weapons
EXCLUDED-as-grind, via `weapon` on each character's equipped `weaponID`
(kernel ids grouped per char per Hyne Data.cpp)) behind
`sidequest_checks`, and `magazine` (23 via `item_own`: 7 Weapons Monthly, 5 Combat
King, 6 Pet Pals, 4 Occult Fan, Girl Next Door; one-window issues + uncertain-source
Combat King 003 filler-only; ids from itemId.md — WM 177-183, CK 184-188, PP 189-194,
OF 195-198, GND 163; shop-only PP Vol.3-6 added 2026-09-02 per beta feedback,
at explicit ids 672-675 — the 640+ window is full past 658 — keeping earlier ids stable) behind `magazine_checks`. Tonberry King backup trigger:
`tomberry_sr_vaincu` `+0x18FE944` (confirmed offline: =1 on every legit
GF-Tonberry save). 2026-08-31 stat pass: 5 Zell Duel finishers join `sidequest`
(bits 4/5/7/8/9 of LIMITB.zell `+0x18FE76E`, taught by Combat King 001-005,
missability mirrors the magazines), and a new `stats` group (36, behind
`stat_checks`) reads lifetime counters: Squall level 10-40 (`u32_ge` on his exp,
flat 1000/level), magic-kinds ladder 5-40 + 8 marquee first-draws
(`magic_drawn_once` `+0x18FE95C`, bit = spell id − 1, immune to AP magic
filler), enemies scanned 5-30 (`ennemy_scanned_once` `+0x18FE964`), escapes
5/15/30 (`+0x18FE93A` u16), monsters felled 50-500 (var 68), steps
20k-300k (var 4), Tonberries culled 5/10/20 (`tomberry_vaincus` `+0x18FE940`);
all farmable, none missable (see docs/research/savemap-measurables.md).
2026-08-31 TT pass (+18 to `tt`, now 36): unique-card tiers 85/100/110 (110
needs every rare + PuPu's one-chance card → EXCLUDED, region Disc 4 since
CC-Ragnarok is the lost-rare recovery); Balamb Garden card-wins ladder
15/40/100 on `tt_bgu_victory_count` (var 478 `+0x18FEB96`; library: 0 on
non-card saves, 30-129 wherever CC bits are set); Random-rule abolition in
Dollet/Trabia/Centra/Lunar Gate + "Random Rule Extinct" capstone via new
`bits_clear` trigger on `tt_rules[8]` `+0x18FEAC8` (virgin bytes unanimous
01/02/0C/0E/88/90/DF/C0 across all early saves; spreading only ADDS bits so
clear == abolished; moment>=20 guard against a pre-init zeroed savemap;
Lunar Gate + capstone EXCLUDED-as-grind); Card Compendium level sets 1-7
via new `cards_seen_range` trigger (11 commons per level, bit-7 flags;
Level 5 EXCLUDED — PuPu card 47 is one-chance). Losses/draws counters
(TTCARDS+118/120) deliberately rejected: trivially throwable.
2026-09-01 GF ability pass: new `abilities` group (71, behind `gf_ability_checks`):
50 signature abilities per GF via `flag_bit` on the record's `completeAbilities`
mask (Card/Card Mod/T Mag-RF … Enc-None/Mug … Haggle/Sell-High/Familiar/Call
Shop; regions paced by AP cost ≤60 Dollet Exam → 250 Disc 3), 16 "GF Mastered"
(`bits_all` on the 22-ability learn list, Disc 3), party ladder 10/25/50/100/150
+ 200 EXCLUDED (`gf_abilities_ge`). Every GF-specific check carries
`requires_gf` → `set_rules` demands the "GF <name>" item, so GFs now gate
content beyond the Disc 3 count. Default masks lifted from the library (one
not-yet-owned mask per GF in all 273 saves), ability ids/AP/learn lists from
Hyne `Data.cpp`; the tracker gives the group its own "GF Abilities" tab.
All-on total: **429 locations** (358 + 71 abilities, 2026-09-01; 358 = 299 + 41 stats + 18 TT, 2026-08-31)
(2026-08-28 additions: 5 Laguna dream completions — end moments 233/310/420/
1310/1900 from storyId.md + autosplitter ld1-ld5 splits; 8 castle-seal ladder
checks on the autosplitter's `seal` byte `+0x18FEB06` = IDA `UltimeciaSeals`
(a bitmask — ladder counts bits, settled offline 2026-08-31);
CC Kadowaki/King restored at the REAL offset `+0x18FEB93` bits 1/5 from Hyne's
CC editor encoding; Queen of Cards chain ladder on `tt_cardqueen_quest`
`+0x18FEAE4` values 1-5; 5 Obel Lake milestones on `obel_quest` bits
`+0x18FEF2E+`; UFO/PuPu checks gained state-based catch-up triggers from
`koyok_quest` `+0x18FEF2D` bits 2-7 and `ufo_battle_encountered` `+0x18FE948`.
Provenance and the burn-down procedure live in
[verification-plan.md](verification-plan.md); its "Phase 3 — OFFLINE results"
section records which offsets the 273-save library scan (`tools/save_scan.py`,
2026-08-31) settled. 2026-09-02 pass (beta feedback — "everything huntable
should be a tracker pin"): per-issue Timber Maniacs checks (ids 900-913,
`flag_bit`) — the bit→location map is Hyne ItemEditor.cpp's
`timbermaniacsStrings` row order (bit0 Balamb Hotel … bit13 White SeeD Ship),
library-validated (earliest-moment per bit matches each source's story
window; bits 14/15 zero in all 238 legit saves; the two Balamb issues are
MUTUALLY EXCLUSIVE — no save holds both, completionists max at 13/14 → both
filler-only); chocobo forests shipped as a solved-count ladder (ids 914-917,
new `byteflag_ge` trigger over vars 616-622 at `+0x18FEC20`, mask 0x80 =
solved — values only {0,02,20,40,80} in the library; var→forest identity
still needs one live diff before per-forest names); Combat King 003
un-missabled (dual source: library-girl quest or Esthar shop purchase,
guide-confirmed); and the 125 hidden world-map draw points as a new
`world_draw` group / `world_draw_point_checks` toggle (ids 1000+(slot-128) —
the savemap draw array's second half, slots 128-255 at `+0x18FEA4C`, rows
from the ff8-memory README continuation; three "???" slots skipped; the
Islands Closest to Heaven/Hell are 28+33 of them). Still
researched-not-yet-added: per-forest chocobo checks,
Shumi (vars 607-615, 607 steps 0x20→0x40→0x80; a second cluster
605/614/615/623 first moves at moment ~3410 disc 3), Winhill vase (var 387
turned out to be the Laguna-dream-3 var; vase var still unknown). Joker's
var-460 candidate was refuted; Joker is `+0x18FEB93` bit 4 and is now a
check.)
Hyne-derivation provenance: live MAIN base
`0x18FDCA8` cross-anchored 7 ways; MISC3 internals proven to diverge from the save
layout (draw_points), so README live rows always win; MISC2 packing now anchored at
three interior points (+0 game_time = README IGT row, +4 countdown, +18
battle_escaped = README `0x18FE93A` row), so between-anchor fields (victory_count
+12, dream +82, testLevel +99 — pinned by the struct's `pos=100` comment) are
high-confidence but still VERIFY until observed live (raw values surfaced in `/ff8`).
TTCARDS is pinned by two live-confirmed interior fields (cards_rare +110, wins +116),
anchoring the commons array at its base; byte semantics (low 7 bits = quantity)
VERIFY. Researched and deferred: Laguna-dream completion checks — storyId.md's dream
boundaries are contradictory (dream-1 "end" 310 vs Forest Owls 290), needs the
telemetry playthrough; Chocobo forests / Obel Lake / Shumi / Winhill vase / Queen of
Cards quest chains — field-var flags not yet located.

**DeathLink**: party wipe in battle → `send_death` (suppressed when the wipe was caused
by a received DeathLink); received DeathLink → zero every occupied ally slot's HP u16
(`+0x10`, max HP `+0x14` marks occupancy), deferred until the next battle when received
on the field. VERIFY in-game: the battle engine noticing externally-zeroed HP.

### Items, v1

| Item | Class | Grant mechanism |
|---|---|---|
| 16 GFs (Quezacotl … Eden) | progression | write unlock byte in the GF's 68-byte savemap record (stride `0x44` from Quezacotl `+0x18FDCB9`); init record from template if zeroed |
| Magical Lamp | progression (gates Diablos check) | write into inventory array (`+0x18FE79C`, 198×2B) |
| Solomon Ring | progression (gates Doomtrain check) | same |
| Gil bundles (500/2000/10000) | filler | add to gil dword `+0x18FE764` |
| Consumable packs (Potions/Hi/X/Mega, Phoenix Downs, Remedies, Elixir, Tents/Cottage, and the weapon/Doomtrain material packs: Energy Crystal, Dragon Fang, Remedy+, Steel Pipe, Malboro Tentacle) | filler/useful | inventory array |
| Magic stocks (Cura/Curaga/Protect/Shell/Haste/Regen/Full-life/Aura/Meltdown/Triple/Ultima) | filler/useful | written into the party's 32-slot magic inventories ((spell id, qty) byte pairs at char record `+0x10`; top up stacks to 100 else first empty slot, Squall first then spilling to the other 7 records — the checks-only roster's 33 kinds can outgrow one character). CONFIRMED live 2026-08-27 (empty-slot placement, stacking, and the 100 cap all observed) |
| Checks-only magic roster (offsets 231-252: Cure/elemental -ra & -ga trios/Water/Bio/Life/Esuna/Slow/Blind/Sleep/Stop/Holy/Flare/Quake/Tornado/Meteor/Death/Pain) | filler/useful | same mechanism; pulled as filler only under `magic_mode: checks_only` (vanilla-mode weight 0). Spell ids derived from the kernel order pinned by the 19 ids already in use (VERIFY in-game: Water/Bio/Esuna/status-block names on first grant) |
| Traps (offsets 400-403: Gil Snatch / Ambush / Magic Leak / Jukebox) | trap | replace `trap_chance`% of filler pulls (default 10). One-shot effects on a safe field tick: `take_gil` (≤1500, floored at 0 — a beta player was snatched to 0 gil before the Timber train, 2026-09-25; a 3000 floor was tried and removed the same week, the goofy interaction is wanted), `ambush_party` (every living character to 1 HP — recoverable at any save point), `leak_magic` (10 of the most-stocked spell via `remove_magic`; under checks-only the cap is untouched so it redraws), `play_song` (runs the game's own `sd_music_play` on a remote thread with a synthesized AKAO header, so a `JUKEBOX_SONGS` track — Shuffle or Boogie, ODEKA ke Chocobo, Mods de Chocobo, Slide Show 1/2 — plays until the next scripted music change; live-verified on FFNx 2026-09-11, vanilla DirectMusic untested). Nothing can KO or strand; DeathLink is battle-side and unaffected (2026-09-01) |
| Cameo GFs (Odin, Phoenix, Gilgamesh) | useful | set bits 1/2/3 of the MISC2 dream byte `+0x18FE97A` (VERIFY). Additive — vanilla acquisition not intercepted. Re-asserted, except Odin once the Gilgamesh bit is set AND the story has reached Lunatic Pandora (the game converts Odin→Gilgamesh at the Disc 3 Seifer fight; before that a multiworld Gilgamesh must not cancel a multiworld Odin) |
| Character unlocks (offsets 500-504: Zell/Irvine/Quistis/Rinoa/Selphie "…'s Junctions") | progression | in pool only under `character_locks`. The grant is client state — no savemap write; while an unlock is missing, every safe tick zeroes that character's junction block (char record `+0x50-0x59` commands/abilities/GF bitmask + `+0x5C-0x6E` junctioned magic/elem/status; `+0x5A/0x5B` u2/costume preserved). Library-verified 2026-09-02 over all 273 saves: the GF bitmask at `+0x58` only ever holds owned, singly-junctioned GFs, and the all-zero block is exactly the game's own unjunctioned state — so a locked character still joins, fights, and stocks magic; freed GFs are unjunctioned, never lost. One random unlock is precollected; Squall and the guest records (Seifer/Edea) are never locked |
| GF ability locks (offsets 600-648: "&lt;GF&gt;: &lt;Ability&gt;" per signature ability) | progression | in pool only under `ability_locks` (spec F1, implemented 2026-09-03). Client state; enforcement clears `signature_bits & ~received` from the GF's `completeAbilities` mask on safe ticks — detect first, revoke second, same tick, so the learn check always fires before the revocation. Signature bits are asserted disjoint from every default mask AND from the junction/command lock groups (items.py + test_abilities), so no bit has two owners and no mask-derived trigger shifts semantics. Received = the bit sticks; a pre-item learn is relearned (AP refund is F1.3, still research-gated) |
| Junction locks (offsets 700-711: HP-J/Str-J/Vit-J/Mag-J/Spr-J/Spd-J/Eva-J/Hit-J/Elem-Atk-J/ST-Atk-J/Elem-Def-J/ST-Def-J) | progression | in pool only under `junction_locks` (F7, 2026-09-03). Party-wide: while an item is missing, its ability bits (Elem-Def-J also governs Elem-Defx2/x4, ST-Def-J the ST-Def-Jx2/x4) are cleared from ALL 16 GF records and any magic junctioned to that stat is zeroed in the char records (per-stat bytes `+0x5C..0x6E`, Hyne field order — CONFIRMED live 2026-09-03). On receipt the GFs' DEFAULT bits are re-asserted every tick (vanilla state, self-heals; restore domain = option-governed bits only). Luck-J excluded (Cactuar's signature). One random item precollected. Mastered checks gate on the items covering the GF's learn list; the 150 ladder tier keeps ≥150 uninterceptable abilities (154, test-asserted) |
| Command locks (offsets 720-723: Magic/GF/Draw/Item Command) | progression | in pool only under `command_locks` (F7). Same mechanism on ability bits 20-23 (in every GF's default mask and learn list): cleared from all GF records while locked + equipped command slots (`+0x50-0x52`) holding the id zeroed; restored as defaults on receipt. Attack/limits always remain; field-menu item use is untouched. v0.2.1: **Draw Command is precollected** (locking it gated ~240 draw-dependent checks — drought, not challenge); Magic/GF/Item are the pool items. Logic belt-and-braces: draw-dependent locations (`draw`/`world_draw` groups, `magic_drawn_once` stat checks) require **Draw Command**; the scanned ladder requires Draw + Magic (Scan is draw-in-battle, cast pre-clamp) — so even a plando'd-away precollect can't bury Draw Command behind a draw point. All draw-dependent checks also require ≥1 GF item under ANY options (a draw point needs a party member with the Draw command, which needs a junctioned GF) |
| Progressive magic (offsets 260-264: Progressive Fire/Blizzard/Thunder ×3, Cure ×3, Life ×2) | useful | seeded at fixed copy counts under `progressive_magic` + `magic_mode: checks_only` (spec F2, implemented 2026-09-03). The Nth copy received delivers stage N (Fire x20 → Fira x15 → Firaga x10 …) through the flat magic-grant path (cap + stock); stage = copy count by position in items_received, so older-save redelivery replays identically. The 11 subsumed flat items drop to filler weight 0; base tiers (Fire/Blizzard/Thunder, ids 1/4/7) exist only through the chains. Not in MAGIC_TIERS → never re-sorted by tiered_magic (copy-counting self-paces) |

GFs are classed progression because logic gates later regions on GF count (a party-power proxy: e.g.
entering Disc 3 areas "in logic" requires ≥6 GFs). Vanilla-granted GFs the player hasn't received from
AP are **revoked** by the client (flag cleared) after the check fires.

**Checks-only magic mode** (`magic_mode: checks_only`, 2026-08-31): the client keeps a
party-global per-spell **cap** ledger — stock at baseline plus every magic item granted —
and on each safe tick clamps any spell whose total across the 8 character records
exceeds its cap (`remove_magic`, emptied stacks cleared to (0,0) like a cast-to-zero).
Draws and refines above cap yield nothing (draw-point checks and the `magic_drawn_once`
stat ladders still fire: the game itself writes that bitmask only in battle, so the client
sets the bit when it sees the draw point used or the stock rise, before the clamp); casting
spends normally, and re-drawing refills up to cap. The cap model is deliberate over a
strict ledger that ratchets down on casts: party shuffles and Laguna dreams can make
magic vanish and reappear wholesale, and a cap can never destroy stock that merely came
back — the worst failure mode is a small refill leak, never loss. Ledger re-baselines on
attach, reconnect, `/ff8adopt`, the title screen (module 0 — the only route to FF8's
load menu), and game-moment regression; it is never enforced while a foreign save is
frozen. A magic grant raises the cap by its full amount even if stocking found no room,
so overflow becomes drawable instead of lost. Generation-side: a starter kit is
precollected — `starter_magic` scales it (none; basic = Cure, the -ra trio, Sleep;
generous adds staples; progressive_magic swaps in the stage-1 chain items) — and the filler pool
draws from the expanded roster (~57% magic pulls). `/ff8magic` dumps stock-vs-cap (and
progressive family stages) for debugging.

**Keep Refined Magic** (`refined_magic`, off by default, 2026-09-08): under checks-only,
a stock increase is absorbed into the cap (kept permanently) instead of repossessed when
the unsafe gap it arrived in carries the refine signature. The client can never watch a
refine live — menus are unsafe ticks — so `track_refine_window` runs every tick and
records what the gap since the last enforcement contained; `enforce_magic` keeps the
increase only if **a menu was open** (refines only happen there), **no battle ran** (no
draws could have mixed in), and **at least one inventory item count fell** (every
…Mag-RF consumes items; draws never do — so a field draw point whose UI trips `IN_MENU`
is still repossessed). All other flows (draw refill-to-cap, re-baselining, grants)
unchanged; a raised cap behaves exactly like a granted one, including re-drawing after
casts.

### Regions & logic

Linear chain of 18 **story beats** (`ff8/regions.py` BEATS, 2026-09-09 sphere-gating work,
docs/plan-sphere-gating.md), each entered on the previous beat's free **event item** ("Cleared: X",
standard linear-game AP pattern) so fill respects play order:

`Menu → Balamb Prologue → Fire Cavern → Dollet Exam → SeeD → Timber → Galbadia (D1 end)
→ D-District Prison → Missile Base → Garden Revolt → Fisherman's Horizon → Balamb Liberation → Garden War (D2 end)
→ Edea's House → Esthar → Lunar Base → Sorceress Memorial → Lunatic Pandora (D3 end)
→ Ultimecia's Castle → Victory`

**Gate ladder** (`story_gates`: off / normal (default) / tight): entering a beat additionally needs a
rising count of GFs plus, when the lock option is on, character / junction / command unlocks
(`regions.GATE_LADDER`; the GF column scales from `gfs_required_for_disc3`, which the first Disc 3
beat still asks for exactly). Logic-only, like the old Disc 3 gate. Measured with free events
collapsed (`tools/sphere_report.py`, `test_spheres.py`): default seeds went from one 220-check
sphere 1 (two plateaus, 5-7 real spheres) to a 59-check sphere 1 confined to Disc 1 and 8-13 real
spheres; `tight` gives 24-25 and 11-15.

**Travel hubs** (`regions.HUBS`): four regions off the chain hold the vehicle-only world-map draw
points — Garden Travel (Centra + Trabia), Esthar Continent, Ragnarok Flight (archipelagos, Grandidi),
Ragnarok Islands (the Islands Closest to Heaven/Hell). Each opens from its vanilla grant beat, or,
with `vehicle_unlocks`, from the Menu with the **Ragnarok** item (then progression), so an early
Ragnarok pulls late checks into an early sphere — except the Islands hub, whose ship edge starts at
the Esthar beat (`regions.HUB_SHIP_FROM`): its level-100 monsters are no place for a Disc-1 party,
and the fill once parked a Deling City key there (2026-09-25). Field content
keeps story-beat logic (its moment-gated scripts are unverified with an early vehicle). The
Ragnarok is the only vehicle item: a mobile Garden replaces the static Garden on the world map and
locked an early-Garden player out of their home base (live, 2026-09-09).
`vehicle_gates` (experimental, off) makes the Ragnarok a real key: the client parks the vanilla
ship far out at sea while the player is off the world map until the item arrives (the availability
bit was found to gate nothing past the story hand-over: the ship spawns and boards regardless, and
clearing it on a save made aboard dropped the party into the sea), and Sorceress Memorial requires
the item. Live-verified 2026-09-09 on Disc 3 (withheld → item sent → ship back beside the player).

**Story keys** (`story_keys`: off (default) / areas / story, 2026-09-11, `docs/plan-story-keys.md`,
`docs/research/world-map-entrances.md`): twenty **"Key: <area>"** items (`regions.STORY_KEY_AREAS`).
The world map decides every tick, from a resident data table (`wmsetus.obj` section 8, the
*entrance script*: `segment == n [and moment >= m] -> enter wm field k`), whether the tile under
the avatar leads into a town; the client keeps a missing key's door shut by writing one u16 per
door (the segment argument, or a branch condition where two doors share a segment) and re-applies
on every world-map visit, since the game re-reads the script from disk each time. Slot data ships
each key's patches with their vanilla values, so the client refuses a script that does not match.
Logic: checks inside an area (`regions.AREA_LOCATIONS`, name prefixes) need the key; under `story`
the beat entry rule also needs the keys of the doors its main line walks through
(`regions.STORY_KEY_BEATS`), with Balamb and Fire Cavern precollected so sphere 1 stays open
(measured: default 59 checks / depth 10-17, `story` 46 / 13-16). Under `areas` the client grants
a story pass while the true moment is inside the walk-through window (`regions.story_pass_windows`).

**Early entry** (`plan-sync-feedback.md` C3, 2026-09-11): an area whose `AreaData.early` flag is
set puts its *first-opening* checks (the ones the location table places in the beat whose story
first opens the door, `regions.logic_region`) in an `Early: <area>` region shaped like a travel
hub: reachable from that beat, or with `vehicle_unlocks` from the Menu with the Ragnarok item; the
per-check key rule still applies (`regions.EARLY_REGIONS`, mirrored by the tracker's
`early_access`). Checks the table places in a later beat depend on story state and stay put.
Flagged: the doors the entrance script never gates on the story moment (Tomb of the Unknown King,
Centra Ruins, Chocobo Forests), since the game already lets anyone who reaches the tile walk in,
plus the moment-gated towns surveyed live on a low-moment save. For those the client lowers the
gate (the entry's `ff02` argument to 0: `client.doors_to_open_early`, only with the ship in the
pool, the key in hand and the true moment below the gate, so `story_keys` on). Surveyed at moment 205
(`research/world-map-entrances.md`): Winhill and Shumi Village PASSED (every interior and NPC,
save + reload inside); Deling City FAILED (hotel lounge soft-locks). Unsurveyed towns stay
unflagged.
Keys carry `/ff8warp` destinations (Fast Travel adds nothing alongside them). Early entry (unlock
patches: moment argument -> 0) is proven live but not applied: interior fields of an unreached
town can soft-lock (Deling City hotel lounge). Live-verified end-to-end 2026-09-11.

Extra gates: Diablos check requires **Magical Lamp**; Doomtrain check requires **Solomon Ring**.
Completion condition: `Victory` event at "Ultimecia Defeated" (client sends `StatusUpdate:
CLIENT_GOAL` on detecting the ending).

## 3. Client design (`ff8/client.py` + `ff8/memory.py`)

- `FF8Context(CommonContext)`: `game = "Final Fantasy VIII"`, `items_handling = 0b111`.
- **Single-instance guard (2026-09-03)**: only one client may drive the one FF8 process.
  Each attached client heartbeats a PID-stamped `FF8AP/client.lock`; a client that finds
  another's fresh (<6 s) heartbeat stands down completely — no reads, writes, or check
  sends — until it goes stale, then takes over. Two concurrent clients keep independent
  magic-cap ledgers and lock states and corrupt each other (observed live: client A
  granted Sleep x10, client B's cap still read 0 and repossessed it). Lock released on
  shutdown and on losing the game process.
- Attach: `pymem.Pymem("FF8_EN.exe")`; re-hook loop every 5 s on failure; `/connect_game` style manual
  commands for other language exes (`FF8_FR.exe`, …) later — offsets differ per language, EN first.
- **Safe-state gate**: only trust reads / perform writes when in field module and not in menu or
  battle (module dispatch short @ `+0x18D8FC6`, engine state @ `+0x18E0758`, in-menu byte @
  `+0x1976358`, post-battle byte @ `+0x1678CA4`). Also require game moment > 0 (title screen guard)
  and stable across two consecutive polls before acting.
- **Watcher loop** (~0.5 s): snapshot savemap region in one `read_bytes` → detect checks → suppress
  vanilla rewards → send `LocationChecks` → grant pending received items → re-assert non-consumables
  (KH2 `verifyItems` pattern) → goal detection. Implemented 2026-08-28: `SavemapSnapshot` reads the
  span `0x18FDCA8..0x18FEFB0` (~4.9 KB) once per tick and serves every state trigger from that
  buffer, so all triggers see the same instant (no torn reads); battle-module/engine-state
  addresses stay individual reads. A span-bounds unit test guards future trigger additions.
- **Idempotency (2026-08-28 redesign)**: the delivery cursor lives *inside the save* — field vars
  1000+ are verified free (FF8ModdingWiki IDA + JSM scan: no script/EXE references, zero in real
  saves) and inside the save file's checksummed span, so an 8-byte header (magic, seed+slot
  fingerprint, items-applied u16) persists through the game's own save/load. Reloading an older
  save or starting a new game re-delivers exactly what that save is missing; the old "consumables
  lost on reload" limitation is gone. The sidecar JSON keeps the machine-local high-water mark
  (save-regression warning + migration seed for saves predating the header). VERIFY: header
  survival across save/load in-game.
- Slot data: option values + goal + logic thresholds the client needs.
- **Battle Assist (2026-09-14, `ff8/assist.py`)**: client-only, session-only toggles
  (`/ff8assist oneshot|atb|hp|enc`), off by default, no slot data. `oneshot` ("One Shot
  mode") drops every living enemy to 1 HP each combat tick (u32 at slot +0x10; enemy
  slots are the 4 × 0xD0 records after the allies at `+0x1927D88`) so the first hit
  kills and the engine runs its own victory — live 2026-09-15 showed the engine only
  processes an enemy death on applied damage (a 0-HP enemy keeps acting until struck),
  hence 1 HP and a real hit rather than a faked kill; `atb` writes
  slot ATB current = max (12000); `hp` tops living allies up (never revives). Eligibility
  comes from the game's data, not a list: `ff8/encounters.py` is generated from
  scene.out (byte 1 of each 128-byte record = battle flags; 0 = random encounter, every
  boss/scripted fight carries SCRIPTED 0x80 and/or CANT_ESCAPE 0x01 — a unit test pins
  that every `ENC_*` boss is flagged). Tonberries (236-238) are an explicit exemption
  because the King joins mid-battle. Writes only in module 3 with POST_BATTLE 0, never
  during victory/results, and the assist stands down for a whole battle while a DeathLink
  is pending or being delivered (it runs after `handle_deathlink` each tick).

## 4. Open questions / verification backlog

1. **Game-moment threshold table** — ~~fill from scratch~~ **mostly done (2026-08-26)**: sourced from
   `reference/storyId.md` + `FF8Autosplitter.asl`; 12 of 13 story checks have values in
   `locations.py`. Remaining: "Balamb Liberated" (between 750 and 850), edge-verification for NORG
   (612 may be fight start) and castle entry (4020), all via the `tools/attach_test.py` telemetry
   playthrough.
2. **GF record template** — **resolved (2026-08-26, tested in-game)**: the unlock byte alone is
   enough. GF records are pre-initialized at new game; a byte-granted Leviathan appeared at level 17
   / 1349 HP with its default junction abilities, junctioned fine, and summoned in battle without
   issue. No template needed.
3. **Item IDs** — **done (2026-08-26)**: confirmed from `reference/itemId.md` (Solomon Ring 167,
   Magical Lamp 168, Potion 1, Phoenix Down 7, Elixir 9, Remedy 16); tables updated.
4. **In-battle GF availability** — a GF granted mid-game has 0 compatibility/junction state; verify
   it's usable and give sane AP/abilities in the template.
5. **Ultimecia defeat signal** — **implemented (2026-08-26)**, pending a live endgame test: ported
   the autosplitter's state machine (field 573 + three HP pools @ `+0x1927D98/+0x1927F38/+0x1927F3C`
   + killing-blow flag @ `+0x1927C30`). Never use game moment 4050 — that's the pre-fight seal phase.
6. **Savemap mirror base** (`+0x18FDCA8`) — verify against gil anchor at runtime before using derived
   offsets (card inventory etc.).
7. **Steam save re-signing** is *not* needed (we never touch save files — only live memory), but
   confirm the game doesn't checksum live savemap regions on save (it shouldn't; Hyne-edited saves
   load fine, and trainers write these addresses routinely).
8. **2026-08-27 check-expansion offsets** — SETTLED OFFLINE 2026-08-31 via the save library
   (`tools/save_scan.py`): `battles_won` equals MISC3's twin counter in 270/273 saves, `seed_tests`
   spans 0..30, TTCARDS commons bit 7 = "obtained once" (now what `unique_cards_owned` counts),
   `weapons` read `[0, 7, 11, 15, 19, 24]` on every unremodeled save and remodel checks moved to
   the monotonic `unlocked_weapons` bitmask (reverted 2026-10-10: that mask is the junk shop's
   list, so the checks read the equipped `weaponID` again). Only the live +1 edges remain unobserved; the
   playthrough flight recorder covers them. Encounter-ID checks (Propagators 85/86/814-819,
   Sphinxaur 363) follow the proven autosplitter pattern and need only a spot check.
9. **Maelstrom compatibility** — matrix SOURCE-VERIFIED 2026-09-15
   (`plan-sync-feedback.md` §E1). Boss shuffle keeps encounter ids and moves the
   `award-gf` script with the boss (works); draw-point shuffle patches the exe's
   256-byte slot -> spell table at `0x792328`, which the client now reads at attach
   (`memory.DRAW_POINT_DEFS`) so spell renames follow it; its unconditional magic-data
   fix used to make the text engine refuse the magic table, so `KernelText` now renames
   over a modded table's own record data ("modded" state); GF ability shuffle rewrites
   the defaults our locks restore (unsupported); card shuffle moves holders via `start0`
   (checks fire, logic wrong). One live seed with boss + draw-point shuffle still owed.

## 5. Milestones

- **M0 — scaffold** *(this commit)*: apworld generates a multiworld solo; client launches from the AP
  Launcher, attaches to FF8, logs gil/game moment/field ID live.
- **M1 — telemetry**: play through Disc 1 with the client logging; fill story-moment table and item ID
  enum; verify safe-state gating.
- **M2 — GF loop end-to-end**: GF checks fire, vanilla GFs revoked, AP-granted GFs junctionable;
  local 2-player test with a second world.
- **M3 — full core scope**: key items, story checks, filler pool balance, goal detection, sidecar
  persistence; complete a full playthrough.
- **M4 — release polish**: draw-point checks option ✅, DeathLink ✅ (code done, in-game verification
  of kill_party pending), `.apworld` build ✅ (official "Build APWorlds" launcher component →
  `build/apworlds/ff8.apworld`; clean-load via `custom_worlds` verified — the source
  `archipelago.json` must NOT contain `version`/`compatible_version`, the builder injects them),
  setup guide + game info page ✅, `/deathlink` + richer `/ff8` client commands ✅, Doomtrain gap
  closed via `item_gone` trigger (Solomon Ring count decrease; used key items are no longer
  re-asserted once their gated check is sent) ✅, save-regression warning via sidecar `max_moment` ✅
  (all 2026-08-26). 2026-08-28: world test suite ✅ (`ff8/test/` on AP's `WorldTestBase` —
  option-combo fills, multi-seed sweeps of the tight GF gate, logic rules, pool/table/offset
  invariants; `pytest worlds/ff8/test`), GitHub Actions CI ✅ (tests on 3.11/3.13 + apworld/tracker
  artifacts, AP pinned to the dev checkout's 0.6.8 commit), savemap snapshot ✅ (§3), WebHost
  option groups + presets ✅, location hint groups ✅, colored received-item log lines + batch
  summary ✅, `/ff8verify` split from `/ff8` ✅, `.apignore` keeps tests out of the shipped
  apworld ✅. Remaining: beta with the AP community Discord (future-game-design forum thread per
  AP world submission norms).
- **Pre-playthrough hardening (2026-08-28)**: goal option (ultimecia/omega — omega reuses the
  battle tracker, no new detection) ✅, `/ff8missed` + `/ff8check` rescue commands ✅,
  save-embedded delivery state (§3) ✅, research sweep closed the moment-table gaps (dreams,
  Balamb 760, NORG 612, castle 4020 all pinned from primary sources) ✅, 25 new checks (298
  total) ✅, verification tooling: `tools/flight_recorder.py` (playthrough black box),
  `tools/savemap_diff.py` (capture/diff/watch), `tools/savemap_map.py` (annotation map),
  `live_selftest.py` extended to every trigger family ✅. The full pre-playthrough burn-down
  procedure: [verification-plan.md](verification-plan.md).
- **PopTracker pack** ✅ (2026-08-26): `tracker/ff8_ap_tracker/`, generated from the apworld's
  own tables by `tools/gen_tracker_pack.py` (re-run after any item/location change; zip lands in
  `build/ff8_ap_tracker.zip`). AP autotracking: items/checks auto-marked, story progress inferred
  from checked story beats, `draw_point_checks` + `gfs_required_for_disc3` read from slot data.
  Original generated art only per §6: icons, a world map rendered from the game's own world
  walkmesh (2026-10-10, `tools/mapgen` → `tracker/geo/`; every check at its true coordinate,
  world draw points on their exact tiles, inset panels only for space and Ultimecia's Castle),
  per-area renders at a finer scale, per-town floor-plan sheets (each check-bearing screen's
  walkmesh seen from directly overhead, oriented to the screen's camera, exits and draw-point
  sparkles marked, checks pinned on the screen they are obtained on via
  `tools/mapgen/attribution.json`), plus a schematic
  region board. The images are our renderings of geometry, not game bitmaps — a judgment call
  under §6. New locations fail generation until given a `NODE_ANCHOR` entry.
- **Community map art variant** (2026-09-02): a contributor supplied hand-placed markers over real
  FF8 map art (world / card compendium / character sheet). Marker data (bug-fixed, extended to
  554/580 locations incl. all 37 world draw-point areas) is committed at
  `tracker/community_map/mapping.json`; the images contain SE art so they stay local-only in
  `thirdparty/community_map_art/` (§6) and the generator then emits a gitignored
  `tracker/ff8_ap_tracker_community/` variant pack + local zip (art world map with Full +
  per-area crop tabs mirroring the standard titles, so follow-the-player autotabbing carries
  over). Never publish that zip.

## 6. Legal/distribution notes

Ship no Square Enix assets or game data — the apworld contains only names, IDs, offsets, and our own
code (same posture as every AP world for a commercial game). Address tables derived from GPL-3.0
community research (`ff8-memory`, Hyne) — keep attribution in `docs/research/` and consider GPL-3.0
for the repo to stay compatible if we port code (we currently only use published constants/facts).

## Phase 4 options (beta feedback, 2026-09-30)

Client-enforced from slot data; none touch logic except the two Triple Triad ones.

- **triple_triad_rule_checks** (default on): the eight grindy card checks (Balamb Garden
  wins 775-777, Random abolitions 780-784) live in location group `tt_rules`, enabled only
  with `triple_triad_checks`. Tracker: visibility `opt_tt,$tt_rules_on`.
- **triple_triad_rules** (vanilla / no_random / open_no_random): on every safe tick the client
  rewrites `FIELD.tt_rules[8]` (+0x18FEAC8) clearing bit 3 (Random) and, for the open variant,
  setting bit 0 (Open); spreading only adds bits, so re-applying after each game holds. Under a
  fixed set the abolition checks (`RANDOM_ABOLITION_LOCATIONS`) are not created.
- **enemy_power** (25-100 %): in combat, each enemy slot whose max HP is not the value last
  written is scaled once — HP (max, current), Str/Vit/Mag/Spr at slot +0xB5..+0xB8 (community CT
  layout; level at +0xB4 untouched so EXP/AP/drops stay vanilla). Re-scales on phase changes and
  replacement enemies; bookkeeping resets out of combat. Bosses included by design.
- **ap_multiplier** (1-4): on safe ticks the client diffs every GF's `GFORCES.APs[24]` (+36 in
  the 0x44 record) against the previous safe tick; a risen counter is the battle's award and gets
  `(mult-1)*gain` more, capped at 255. A GF whose learned mask changed that battle is skipped.
  Baseline dropped at the title screen and on Connected so another save never diffs against it.
  VERIFY live: that AP lands in the savemap at the results screen (expected — it is save state)
  and that an over-full counter completes at the next award.

