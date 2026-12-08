# Final Fantasy VIII — Archipelago Player Guide

This is the full guide to playing *Final Fantasy VIII* (Steam 2013) in an
[Archipelago](https://archipelago.gg) multiworld with this apworld. The short
version ships inside the apworld as the WebHost setup page; this page has the
whole story: options, how checks and items behave in-game, saves, trackers,
client commands, and troubleshooting.

**Status: open beta.** Every check has been verified against real save data
and the client pipeline has been exercised end-to-end, but only one full
campaign playthrough has been completed. Please report anything odd (see
[Reporting problems](#reporting-problems)).

---

## 1. What this does

The story plays exactly as vanilla. What changes is what you *get*:

- The game's reward moments become **checks** — GF acquisitions, story and
  boss beats, key-item handouts, and (per your options) draw points, Triple
  Triad, optional bosses, rare cards, sidequests, magazines, stat ladders, and
  GF abilities. Up to **429 checks** with every group on.
- The rewards themselves go into the multiworld **item pool**: the 16
  Guardian Forces, the cameo GFs (Odin, Phoenix, Gilgamesh), the Magical Lamp
  and Solomon Ring, gil, consumables, magic stocks, and optional traps.
- A **client** bundled in the apworld attaches to the running game, watches
  the live save state to detect checks, intercepts the vanilla rewards, and
  writes what the multiworld sends you straight into the game.

Nothing in the game's files is patched. The client reads and writes the game
process's memory, so it runs alongside FFNx / Junction VIII asset mods.

## 2. Requirements

| | |
|---|---|
| **Game** | *Final Fantasy VIII* — the **Steam 2013 release**, English (`FF8_EN.exe`). **Remastered is not supported**, and neither are the PSX version or the non-English executables (their memory layouts differ). |
| **OS** | Windows (the client attaches to the game process with `pymem`). |
| **Archipelago** | 0.6.7 or newer — [releases](https://github.com/ArchipelagoMW/Archipelago/releases). |
| **This world** | `ff8.apworld` from the [Releases page](https://github.com/wilsonao/ff8_arch/releases). |
| **Optional** | `ff8_ap_tracker.zip` (PopTracker pack) from the same release; [PopTracker](https://github.com/black-sliver/PopTracker) or [Universal Tracker](https://github.com/FarisTheAncient/Archipelago/releases). |

The Steam release's built-in boosters (the speed-up above all) are fine to
use and recommended in multiworlds with other players: the client reads
memory and does not care about game speed.

Mods: graphics/music/texture mods (FFNx, Junction VIII asset mods) are fine.
Avoid gameplay mods that change encounters, drops, draw points, or the save
layout — the client's check detection assumes vanilla game data.

## 3. Installation

1. Open the Archipelago **Launcher** → **Install APWorld** → pick
   `ff8.apworld`. (Or copy the file into your Archipelago `custom_worlds/`
   folder.)
2. Restart the Launcher. **FF8 Client** now appears in its list, and
   *Final Fantasy VIII* is available when generating template options.
3. Optional — PopTracker: drop `ff8_ap_tracker.zip` into PopTracker's
   `packs/` folder.

## 4. Your options file

Generate a template with the Launcher's **Generate Template Options** (or
through the WebHost's options page once the world is hosted there). The
options page keeps each description short; the [FAQ](faq.md) has every
option in full detail. Every option, with what it actually does:

> **The default is deliberately challenging.** Out of the box you start with
> checks-only magic and every lock on (character, GF-ability, junction, and
> command locks) plus progressive magic — the classic Archipelago "start weak,
> get rebuilt by the multiworld" experience. If that's not what you want, the
> **Relaxed** preset (or turning the individual options off) gives you the
> full check list with everything junctioned and drawing like the base game.

### Logic

- **Goal** — `ultimecia` (default): beat Ultimecia at the end of her castle.
  `omega`: beat Omega Weapon, the castle's optional superboss — shorter, much
  harder, and you don't have to finish the story afterwards.
  `edea`: beat Sorceress Edea at the Deling City parade — the game ends with
  Disc 1. Everything past Disc 1 is cut from the world (no Disc 2+ checks
  exist), so this is the genuinely short run for a sync or an evening
  multiworld. The smaller world still has to hold all the lock items, so keep
  most check groups on (the **Disc One Rush** preset does exactly that); with
  too few enabled, generation stops with a message saying what to turn on.
  **GFs Required for Disc 3** is ignored on this goal.
- **Starting GFs** (0–3, default 1) — random GFs precollected at the start.
  With 0 you cannot junction at all until the multiworld sends one, which makes
  the opening hours genuinely hard.
- **GFs Required for Disc 3** (0–12, default 6) — a *logic* setting only. The
  generator won't expect you to do Disc 3 checks until you've received this
  many GF items; the game itself never blocks you. With Story Gates on it is
  the anchor of the whole ladder (see below): 12 doubles every step, 0 drops
  the GF column entirely.
- **Story Gates** (`off` / `normal` (default) / `tight`) — the story is split
  into 18 beats (Balamb Prologue … Timber, Galbadia, D-District Prison,
  Missile Base, Garden Revolt, Fisherman's Horizon, Balamb Liberation, Garden
  War, Edea's House, Esthar, Lunar Base, Sorceress Memorial, Lunatic Pandora,
  Ultimecia's Castle), and each beat's checks only count as *in logic* once
  you hold a few more multiworld items — a rising ladder of GFs plus, when
  those locks are on, character, junction, and command unlocks. Like the Disc
  3 count these are logic gates: the game never physically stops you, they
  shape where progression can be placed and what the tracker shows as
  available. Why it exists: without gates roughly 220 of a default seed's
  455 checks are open the moment you start (beta feedback: "almost 200 checks
  in sphere 1"). `normal` opens about 60 checks at the start, all in Disc 1,
  and the seed plays as 8-13 steps; `tight` opens about 25 and plays as
  11-15; `off` is the old single Disc 3 gate.

### Gameplay

- **Magic Mode** — `vanilla`: draw points, battle draws, and
  refining stock magic as normal. `checks_only` (default): multiworld magic items are the
  **only** source of stock. Each one (a **"<Spell> Stock"** such as "Firaga
  Stock", or a Progressive Magic stage) puts that many spells into your stock
  *and* raises that spell's limit (its "cap") by the same amount. Casting uses
  stock up as normal and the cap stays where it is, so drawing can bring a
  spell back up to its cap — never past it: anything above a cap is taken
  back within a second. Draw points still send their checks and draw-based
  stat ladders still count. Refining magic is taken back the same way and the
  refined items are still consumed, so don't — unless **Keep Refined Magic**
  is on. You start with a small kit (Cure, Fira, Blizzara, Thundara, Sleep —
  see **Starter Magic**), and every spell but Apocalypse has a Stock item, Scan
  included. Your junction strength is decided by the multiworld, not the draw
  grind. `/ff8magic` in the client shows your stock vs. caps.
- **Magic Abundance** (25–300 %, default 75, checks-only magic mode only) —
  how much magic the multiworld sends over a whole game, as a share of what
  your party can hold: six characters × 32 spells × 100 = 19,200. At 75 that
  is about 14,400 spells spread over roughly 220 items in a default seed, so
  each item carries around 35–100 (every copy is rolled, give or take half),
  enough to junction a party of three well and still cast. No single item
  carries more than 100 (one full stack), so from about 125 upward nearly
  every item is already full and a higher number changes little. Shorter
  goals have fewer magic items and so send less.
- **Keep Refined Magic** (default off, checks-only magic mode only) — magic
  refined from items (the GF …Mag-RF abilities) is yours to keep: a refine
  permanently raises that spell's cap by the amount refined, so the stock
  sticks, junctions, and can even be re-drawn after casting. Draw points and
  battle draws are still repossessed as normal, and the refine abilities
  themselves still obey **GF Ability Locks**. This is a deliberate power
  faucet — Tents into Curagas on Disc 1 will carry your junctions — so it's
  off by default; turn it on if setting up your party through refining is
  the part of FF8 you love.
- **Starter Magic** (`none`/`basic`/`generous`, default `basic`) — how much of
  that kit is precollected under checks-only magic. `none` means the
  multiworld is your only junction fuel from minute one — expect a genuinely
  lean opening; `generous` adds healing and defensive staples on top of the
  basic kit. Ignored in vanilla magic mode.
- **Progressive Magic** (**default on**, checks-only magic mode only) — the
  Fire, Blizzard, Thunder, Cure, and Life families become progressive items:
  each copy you receive unlocks the next stage (Fire → Fira → Firaga), so
  elemental and healing power ramps with the multiworld instead of arriving
  fully formed. A copy is the only way up a chain. The families' own Stock
  items ("Fira Stock", "Full-life Stock") are in the pool too and refill
  what you have unlocked: one arrives as the strongest spell of its family
  you have reached so far, never above the spell in its name.
- **Tiered Magic** (default on) — paces your magic by multiworld progression.
  Your magic items still scatter across everyone's worlds, but after
  generation they are re-sorted among the spots they landed on so weak spells
  (Cure, the -ra tier, basic status magic) sit in early logical spheres, the
  -ga tier and mid spells in the middle, and the endgame junction power
  (Holy, Flare, Meteor, Ultima, Aura, Triple, Meltdown, Full-life, The End…)
  in late spheres — whichever worlds those checks are in. About one item in
  three is sorted a tier early or late, so a Firaga can turn up in the first
  hour and the odd Fira late. Turn it off to let magic land in any sphere, so
  top-tier spells can arrive in the first hour.
- **Character Junction Locks** (**default on**) — party members must be
  unlocked. Zell, Irvine, Quistis, Rinoa, and Selphie can't hold junctions
  (GFs, magic, commands, abilities) until you receive their **"…'s
  Junctions"** item; the client strips junctions from locked characters
  within a second. Locked characters still join, appear in story scenes, and
  can attack and use items — they just fight unjunctioned, and nothing they
  carry (magic stock, a freed GF) is ever lost. One random character comes
  unlocked from the start, and Squall is never locked.
- **GF Ability Locks** (**default on**) — the 50 signature GF abilities (the
  refines, Enc-None, Mug, Card Mod, the stat Bonuses, Tonberry's shop tricks,
  the Auto-abilities…) must be unlocked with their **"GF: Ability"** items.
  A GF can still *learn* a locked ability — the learn still sends its check —
  but it's revoked within a second; once the item arrives it sticks, and an
  ability the GF had already learned comes straight back (no relearning).
  Non-signature abilities are never touched.
- **Junction Locks** (**default on**) — stat junctions must be unlocked. The
  junction abilities every GF relies on (HP-J, Str-J, Mag-J, Elem-Atk-J,
  ST-Def-J…) are removed from all GFs until the matching item (named exactly
  like the ability) arrives — until "Str-J" shows up, nothing junctions to
  Strength and you fight on raw stats. Elem-Def-J and ST-Def-J also govern
  their x2/x4 upgrades; Luck-J is never locked. One random junction item is
  precollected, and a received junction restores itself on every GF that
  knows it by default. This is the single biggest "weak until the multiworld
  feeds you" lever.
- **Command Locks** (**default on**) — the **Magic**, **GF**, and **Item**
  battle commands are items. Until each arrives, no GF offers that command:
  you fight with Attack and limit breaks. Items still work from the field
  menu, so you can always heal between fights. **Draw Command comes
  precollected**: a locked Draw would gate every draw point and draw-based
  stat check (a huge slice of an all-checks world), so you keep drawing from
  day one. Logic still guards every draw-dependent check behind Draw Command
  and at least one GF, so even plando-ing the precollect away can't strand
  anyone. The steepest option here; built for the classic Archipelago
  underdog opening.
- **Trap Chance** (0–100 %, default 10) — the share of filler replaced by
  traps: **Gil Snatch** (up to 1500 gil — yes, it can leave you unable to
  afford the Timber train; go fight something), **Ambush** (whole party to 1 HP —
  heal before your next fight), **Magic Leak** (10 of your most-stocked spell
  vanish; in checks-only mode the cap stays, so it can be redrawn), **Jukebox**
  (the background music becomes Shuffle or Boogie, a chocobo theme, or the
  ragtime piano from Laguna's movie shoot until the next scene change). Traps
  apply on the field, never mid-battle, and none can KO you or soft-lock.
- **Vehicle Unlocks** (default off, experimental) — adds the **Ragnarok** as
  an item. When it arrives, the client makes the ship boardable on the world
  map long before the story would: win or flee a random battle, or walk out
  of any town, and it appears beside you. Once you own it you keep it for the
  rest of the game — it re-appears beside you after every field visit and
  every battle, and only the story's own scripted stretches (the space trip,
  the Lunatic Pandora attack through the Disc 4 opening) are left alone. The
  ship is held back until the party leaves Balamb Garden for the Timber
  mission, and logic does not count on it before Timber. Logic
  knows: the world-map draw points of Centra, Trabia, Esthar, and the islands
  sit in three "travel hub" regions that open with the ship *or* the story
  beat that normally grants it, so an early Ragnarok can put Disc 3 islands
  in your second sphere. Three places the game never story-gates open the
  same way, ship in hand: the Tomb of the Unknown King, the Centra Ruins and
  the chocobo forests (their draw points, the Centra Ruins magazine, the
  Brothers, the Chicobo card and the first forest; with Story Keys on, the
  area's key as well). With Story Keys on, Winhill and Shumi Village open
  early too: once you hold the town's key the client lowers its story gate,
  and its draw points (plus the Shumi magazine) join logic; every interior
  and villager of both towns was checked on a Disc 1 save, including a save
  and reload inside. Every other field location keeps its story-beat logic.
  Towns the story hasn't reached stay shut while you fly: the world map
  keeps its own copy of the story value for its doors, and the client keeps
  that copy honest after the ship spawns. (Before v0.9 it didn't, so an
  early Ragnarok could land you in Timber before Dollet or in Edea's House
  on Disc 1, where later-disc scenes fired story checks and could end an
  Edea-goal game.) If a scene ever does push the story ahead by several
  chapters at once, the client holds those story checks; see
  [Saves](#8-saves-and-reloading). (Why no Garden item: a mobile Garden replaces the static one on the
  world map, so an early Garden locked you out of your own home base in
  testing.)
- **Vehicle Gates** (default off, experimental, needs Vehicle Unlocks) — the
  story's *own* Ragnarok is withheld until the item arrives: whenever you
  leave the world map the ship is parked far out at sea, out of reach
  (scripted flights still play), so free flight is a real key-item gate.
  Logic then requires the Ragnarok to enter Sorceress Memorial, so it is
  always placed earlier; when it arrives the ship comes back beside you after
  your next battle or field visit. One wrinkle: a save made aboard the ship
  loads you aboard, and the gate only bites once you disembark.
- **Fast Travel** (default off) — adds **"Warp: <place>"** unlock items to the
  pool. Each one you receive opens that destination for `/ff8warp`, which
  teleports you there while you're on the world map. A warp moves you and
  nothing else: it never skips story, and a town the story has not opened
  yet stays closed when you arrive (FF8 decides per entrance from the story
  moment). Only destinations that exist in your seed are in the pool, so an
  edea-goal seed has no Disc 2 or 3 warps. Warp destinations are useful items
  (logic doesn't route through them), so nothing hides behind an early warp.
  In the game itself: open the menu **on the world map** and use a Potion on
  a party member. The client reads that as a warp request (its log lists
  which member goes where), gives the Potion back and moves you. A Potion
  drunk in battle, used from a town's menu or sold stays an ordinary Potion.
  Members you can't have in the party at that point (Seifer, Edea) can't
  pick their destination this way; `/ff8warp` reaches every destination.
  Superseded by Story Keys: with `story_keys` on, the keys carry the warps
  and no Warp items are added.
- **Story Keys** (default off, experimental) — real doors. Adds twenty
  **"Key: <area>"** items (Balamb, Fire Cavern, Dollet, Timber, Galbadia
  Garden, Tomb of the Unknown King, Deling City, Missile Base, Winhill, Shumi
  Village, Centra Ruins, Chocobo Forests, Trabia Garden, Edea's House, Great
  Salt Lake, Esthar City, Lunatic Pandora Laboratory, Lunar Gate, Sorceress
  Memorial, Tears' Point) and the client keeps each world-map entrance shut
  until its key arrives: you walk onto the town and nothing happens, and the
  client says `Locked: Key: Dollet`. The moment the key lands the door works
  again, right where you stand. How: FF8 decides every step from a small
  entrance table which town a tile leads to; the client rewrites one word of
  that table per missing key. The story moment is never touched, and a
  scripted arrival (the train to Timber, the Garden crashing into FH, the
  Ragnarok landing) is never a door, so it is never blocked. The checks
  inside an area (its draw points, magazines, rare cards, optional bosses)
  need the key in logic. Each key also carries its `/ff8warp` destination.
  Two modes: **areas** — every key is a door, but the story path is never
  gated: while the story wants you inside (the Deling City return trip, the
  walk into Trabia Garden), that door opens without the key. **story** — the
  doors the main line walks through stay shut too, so advancing the story
  needs keys the multiworld holds (Fire Cavern, Galbadia Garden, the Tomb,
  Deling City, Missile Base, Trabia Garden, Edea's House, the Great Salt Lake,
  Esthar City, Lunar Gate, Sorceress Memorial, Tears' Point); Key: Balamb and
  Key: Fire Cavern are yours from the start so the first hour never waits on
  another world. Keys never open a story-gated town early: a door the story
  has not reached yet stays exactly as vanilla (early entry into Deling City
  works mechanically, but its hotel lounge soft-locks before the story gets
  there, so a town only opens early once its interiors have been surveyed).
  The places the game never gates (the Tomb, the Centra Ruins, the chocobo
  forests) and the surveyed towns (Winhill, Shumi Village) do open early with the
  Ragnarok item plus their key, see Vehicle Unlocks above.
- **DeathLink** — see [section 9](#9-deathlink).

### Check groups

Core checks (GF acquisitions, story/boss beats, key items, the five Laguna
dreams) are always on. Each group below is a toggle — all of them default to
**on** except World Draw Point Checks (invisible in-game, so it stays opt-in
for tracker users); "filler only" means those locations are excluded from
holding progression, so missing them never strands another player.

- **Draw Point Checks** (99) — first draw from each named field-screen draw
  point. The ones in one-window areas (D-District Prison, Missile Base,
  Galbadia Garden, White SeeD Ship, Lunar Base, the Lunatic Pandora
  Laboratory dream) are filler only.
- **World Draw Point Checks** (126) — first draw from each hidden world-map
  draw point, on its own toggle. These are invisible in-game; the tracker map
  shows exactly where they are, including the 28 draw points on the Island
  Closest to Heaven and the 33 on the Island Closest to Hell. They refill
  over time and the world map stays open through Disc 3, so none are
  missable.
- **Triple Triad Checks** (28) — a total-wins ladder (5–100), a unique-card
  collection ladder (10–110), all eight CC Group members (Jack through King,
  Joker included — the quest runs in Balamb Garden on Discs 2–3, the King's
  rematch on the Ragnarok), and seven "Card Compendium" level sets (all 11
  cards of each common level). Filler only: the 110-card tier and the Level 5
  set (PuPu's card is a one-chance reward).
- **Triple Triad Rule Checks** (8, needs Triple Triad Checks, default on) —
  the grindy ones: a Balamb Garden card-wins ladder (15/40/100, the game's
  own count of games won against card players inside Balamb Garden: every
  win counts, including CC members, except against Joker and King) and
  abolishing the **Random** rule in Dollet, Trabia, Centra, and Lunar Gate
  (plus a "Random Rule Extinct" capstone). Filler only: the Lunar Gate
  abolition and the capstone. Turn it off if you would rather play cards
  than manage rules.
- **Triple Triad Rules** (`vanilla` / `no_random` / `open_no_random`, default
  vanilla) — the client keeps the chosen rule set in force in every region,
  re-applying it whenever a game spreads a rule. `no_random` removes the
  Random rule everywhere for good; `open_no_random` also keeps Open on
  (both hands visible). Anything but vanilla drops the Random-abolition
  checks from the game, since they would complete themselves.
- **Enemy Power** (25–100 %, default 100) — every enemy's HP, Strength,
  Vitality, Magic and Spirit are scaled to this when a battle starts, bosses
  included. EXP, AP, drops and levels stay the game's own. FF8 levels enemies
  to your party, and with junction or ability locks on the party can't keep
  up; this is the dial for that.
- **AP Multiplier** (1–4, default 1) — the AP your junctioned GFs earn from a
  won battle is topped up to this multiple. An ability whose counter fills
  from the bonus completes at the next battle's award, the way the game
  learns abilities.
- **Optional Boss Checks** (34) — Odin, the four UFO sightings, the UFO??
  fight, PuPu, the eight Ultimecia's Castle bosses plus a seal-broken ladder,
  the eight Ragnarok Propagators, and separate kill checks for Ultima Weapon
  and Jumbo Cactuar (their GF draws are core checks already). Omega Weapon is
  included but filler only.
- **Rare Card Checks** (33) — obtaining each level 8–10 card for the first
  time. Losing a card to an NPC afterwards costs nothing. Cards whose holder can
  leave the game for good (Angelo, Shiva, Laguna, Gilgamesh) are filler only.
- **Sidequest Checks** (67) — Quistis's blue magics, Zell's Duel finishers
  (taught by Combat King issues), Angelo's tricks (Pet Pals), a Timber Maniacs
  collection ladder, a chocobo-forests ladder (solve 1/3/5/7 of the seven
  forests, any order), Phoenix's first summon and Gilgamesh's arrival (both
  filler only — luck- and Odin-gated), the Queen of Cards chain (filler only),
  the Obel Lake milestones, a battles-won ladder (25–200), the SeeD written
  tests (levels 5/10/20/30, taken from the in-game Test menu), and weapon
  remodeling (each main character's first remodel; the six ultimate weapons are
  filler only). A remodel counts once the character holds the new weapon.
- **Magazine Checks** (37) — having each collectible magazine in your
  inventory (Weapons Monthly, Combat King, Pet Pals, Occult Fan, Girl Next
  Door), plus each of the 14 Timber Maniacs issues, checked at its pickup
  spot the moment you grab it. Shop-only issues count too: Pet Pals Vol.3–4
  are sold at the Timber pet shop, Vol.5–6 and Combat King 004 at the Esthar
  pet shop (Combat King 003 also comes from the Zell library-girl quest — or
  the Esthar shops, so it's never missable). Magazines are never taken from
  you — Combat King and Pet Pals still teach limits. Issues from one-time
  windows are filler only, and only one of the two Balamb Timber Maniacs
  issues (hotel vs. station) can be collected per playthrough — both are
  filler only for that reason.
- **Stat Ladder Checks** (40) — read straight from the game's own lifetime
  counters (the ones a save file carries — nothing to do with Steam
  achievements, and a fresh New Game starts them all at zero): Squall's
  level (10–40), distinct magics obtained (5–40 kinds), first-time draws of
  eight top-tier spells (Ultima, Meteor, Holy, Flare, Quake, Tornado, Triple,
  Aura), enemies scanned (5–25 kinds of enemy, from the Scan spell; each
  kind counts once, and scanning your own party members counts too),
  battles escaped (5–30), monsters felled (50–500), steps taken
  (100k–400k — the world map counts about 30 per second of walking, fields
  about 7), Tonberries culled (5–20), and SeeD rank (5/10/20/A — a tier
  counts at the highest rank you hold while connected; rank A is filler
  only). Everything here is farmable at any point.
- **GF Ability Checks** (72) — 50 signature abilities (the refines, Enc-None,
  Mug, Card Mod, the stat Bonuses, Tonberry's shop tricks, the Auto-abilities
  …), a **Mastered** check per GF for learning all 22 of its abilities, and a
  party-wide abilities-learned ladder (10–200; the 200 tier is filler only).
  A GF's checks are in logic only once you hold that GF. Ability-teaching
  items count.

### Presets

The default (no preset) is already the challenging experience — every lock on,
checks-only progressive magic. The WebHost presets adjust from there:

- **Relaxed** — the easy button: every check group on, but **all locks off**
  and **vanilla magic**, with a generous starter kit. Full content, no
  handicap — play FF8 junctioned and drawing like the base game.
- **Core Only** — minimal and quick: just the core checks (GFs, story/bosses,
  key items), no locks, vanilla magic. The fastest way to play.
- **All Checks** — turns every check group on (locks stay at their default —
  on). Essentially the default with every check group pinned.
- **Disc One Rush** — the short run: the `edea` goal (the game ends when you
  win the Deling City parade fight) with every check group on, so the
  Disc-1-only world stays dense. Locks and magic keep their challenging
  defaults; combine with Relaxed-style overrides if you want it short *and*
  easy.
- **Sync** — for public multiworlds where the other players should not wait
  on you: the `edea` goal, story gates on, only the check groups that sit on
  the story path (core, draw points, optional bosses, sidequests, magazines),
  no traps, and the ability, junction and character locks off so about half
  of the 70 Disc 1 checks hold other players' items instead of your own. FF8
  sends at a steady rate this way instead of hoarding checks behind grinds;
  see the length note in §6.
- **Staircase** — the tightest sphere ladder (`story_gates: tight`) plus
  Vehicle Unlocks and every check group: many small steps, and the Ragnarok
  item opens the world when it shows up.
- **Story Keys** — Staircase plus `story_keys: story`: every town entrance is
  a key item and the story-required ones gate the story beats, so the game
  finally has doors other players can hold.
- **Junction Master** — harder than default: no starting GFs, Disc 3 gated
  behind 12 GFs (and the whole ladder scaled up with it), checks-only magic,
  character + ability + junction locks.
- **SeeD Cadet** — the hardest: every lock on, progressive checks-only magic,
  **no** starter kit, one starting GF. You begin barely above a new game and
  the multiworld rebuilds you piece by piece.

### Example

```yaml
name: YourName
game: Final Fantasy VIII

Final Fantasy VIII:
  goal: ultimecia
  starting_gfs: 2
  gfs_required_for_disc3: 6
  story_gates: normal
  magic_mode: vanilla
  trap_chance: 0
  draw_point_checks: true
  triple_triad_checks: true
  optional_boss_checks: true
  rare_card_checks: true
  sidequest_checks: true
  magazine_checks: true
  stat_checks: true
  gf_ability_checks: true
  death_link: false
```

## 5. Starting a game

1. Have the multiworld's server running (or the room open on the WebHost).
2. Launch *Final Fantasy VIII* as you normally do (Steam, or through Junction
   VIII) and **start a New Game**. A fresh game is strongly recommended — see
   [Saves](#8-saves-and-reloading) for why and for what happens with an
   existing save.
3. Open the client. If the game is hosted on a WebHost (archipelago.gg or a
   self-hosted one), click **your slot name** in the room page's player list:
   the Launcher opens, asks which client to use — pick **FF8 Client** — and the
   client starts already pointed at the right server, port, and slot. Otherwise,
   Launcher → **FF8 Client**, enter the server address (`host:port`) at the top
   or type `/connect host:port`, then your slot name.

   Either way, give the client window **up to a minute** to appear: Archipelago
   starts the client as a fresh process that reloads every installed world
   first, and antivirus scans can stretch that on the first launch. The
   Launcher shows a "FF8 Client is starting" note so you know the click
   registered — don't click again while you wait, or you'll get two clients.
4. The client finds `FF8_EN.exe` on its own and attaches; if the game isn't
   running yet it keeps retrying. The top of the client's **FF8** tab (or
   `/ff8`) shows the connection status. If it
   can't attach, it says why (Remastered running, a non-English executable,
   only the launcher open, or blocked memory access) — follow that message.
5. Play. Your starting GFs (if any) and anything already sent to you arrive on
   your first field screen after the opening.

Keep the client running while you play. Almost everything catches up
automatically if it wasn't, but a few events are only visible as they happen —
see the next section.

## 6. How it plays

**FF8 is long.** A full run to Ultimecia is 30 to 40 hours even with the speed
booster; the `edea` goal is about 8. In a multiworld with other games your
partners will be waiting on your sends for a good part of that, so for public
games pick the **Sync** preset (short goal, on-path checks only) and use the
speed booster. Story order cannot be changed: FF8 decides per entrance from
the story moment whether a town exists yet, so warps and early vehicles get
you around the map, not around the plot.

**Items arrive on field screens.** The client only touches the game when you're
on a field screen — never in a menu, a battle, or the world map's battle
transition. Walk out of a menu and pending items land within a second. The game
shows **no in-game message** for received items (no file patching in this
version): the client window and your tracker are where you see them, and the
client log colors them by importance.

**In-game names tell you what a check holds.** While the client is connected:

- **Draw points** on field screens say what they hold. Walk onto a screen with
  an unchecked draw point and that spell is renamed to the multiworld item, so
  the prompt reads "Found a draw point! Hookshot found." and the draw
  "Zell stocked 7 Hookshots." (the game adds its own plural "s"). The spell's
  description keeps the real spell: "Thunder - for Bob". Leave the screen, or
  draw it, and the spell name goes back. World-map draw points are not
  covered; the client can't tell which region you are in.
- **Magazines, the Magical Lamp and the Solomon Ring** are renamed in the item
  menu to the multiworld item they hold ("Occult Fan I" shows as "Hookshot",
  description "For Bob - Hookshot"), and the pickup message on the spot reads
  "Sent [Hookshot] to Bob!" (or "Received [Hookshot]!" for your own item)
  instead of "Received [Occult Fan I]!". Each Timber Maniacs issue's "Found an
  old issue" message says the same. Long names are shortened to fit the
  original line. Shop-bought magazines have no message in the vanilla game
  and so show nothing.
- **Your own Magical Lamp and Solomon Ring keep their names.** The rename above
  only lasts until the handout check is sent (or until the multiworld delivers
  you the real item, whichever comes first). A Magical Lamp that says "Magical
  Lamp" in your menu is the real one: using it starts the Diablos fight and
  sends the Diablos check, and its description says so. The Solomon Ring's
  description likewise reminds you what it refines into Doomtrain.

Names revert to vanilla when the client closes or the game restarts; a modded
`kernel.bin` is left untouched.

**Vanilla rewards get intercepted.** When the game hands you a GF or one of the
two key items, you may see it flash into your menu for a moment before the
client removes it and sends the check. That's normal. What you actually keep
comes from the multiworld.

**Most checks catch up on their own.** Draw points, story beats, ladders,
cards, magazines, abilities, GF acquisitions — all of these are read from the
save state, so if you played for an hour with the client closed, reconnecting
sends everything you earned. The exceptions are events the client has to
*watch*: **boss kills** (optional-boss and story-boss checks) and the **two
key-item handouts** (Cid's Magical Lamp, the Solomon Ring at Tears Point). If
the client was closed at that moment, `/ff8check <name>` sends the check by
hand — it's meant exactly for this.

**Point of no return.** Once you commit to Disc 4 (after Lunatic Pandora and
Adel), towns, the Gardens, and shops are gone; only Ultimecia's Castle and a
few wild areas remain reachable. Collect what you want first. The castle's own
checks (bosses, seals, draw points, the armory magazine) stay available.

**Goal.** With the Ultimecia goal the client sends your completion the moment
the final battle ends with your party alive; with the Omega goal, when Omega
Weapon dies; with the Edea goal, on the first safe field tick after you win
the Deling City parade battle (the story counter past that fight is the
signal, so it also counts if you beat her offline and reconnect later). No
manual step.

### Battle Assist

The 2013 PC version has none of the Remastered's boosters, so the client
provides its own. Everything is off by default and lives only in the client:
nothing here changes your options, your logic, or your save.

| `/ff8assist` | What it does |
|---|---|
| `oneshot` | **One Shot mode.** The moment a wild fight starts, every enemy is left with 1 HP: the first hit that lands ends the fight, and the game plays out its own victory with EXP, AP, drops and kill counters as normal. (Enemies still get their turns until you hit them, so attack first.) Bosses and scripted fights are always fought for real (the game's own encounter flags decide; there is no list to maintain). Tonberries are also left alone so the Tonberry King can appear. |
| `atb` | **ATB always full.** Every living party member has a turn ready at all times. |
| `hp` | **HP kept full.** Living party members are healed to max every half second. Nobody is revived: a KO stays a KO. |
| `enc` | **No random encounters.** The client keeps Enc-None in an empty ability slot of every main character (the game honours it without Diablos having taught it) and takes it back out when you turn `enc` off. Characters still locked by Character Locks carry it too (it gives no combat power, so the lock leaves it alone). Bosses and scripted fights still happen; so does anything that needs a wild fight (drawing from enemies, the Tonberry King, the UFO sightings), so toggle it off for those. Available from the first step of the game. |

`/ff8assist on` turns all four on, `/ff8assist off` turns them off, and
`/ff8assist oneshot` (or `atb`, `hp`, `enc`) toggles one; `/ff8assist` alone shows the
current state and, mid-fight, whether the current encounter qualifies.

Things to know:

- **Draw and Card still work in One Shot mode** as long as you Draw or Card
  before anyone attacks; the enemy only dies when it is hit.
- **DeathLink wins.** While a received death is pending or landing, the assist
  stands down for that whole battle. You cannot outrun a death with a
  one-hit fight, `hp` never heals over one, and `enc` is lifted until the
  death has found a fight to land in.
- **`enc` shows in the menu.** While it is on, the Junction menu lists
  Enc-None in a slot on each character. Leave it there; if you unequip it
  the client puts it back on the next field tick. If you close the client
  with `enc` on, the slots keep Enc-None until you unequip them yourself or
  run `/ff8assist enc off` next session.
- **Speed.** For even shorter fights, FFNx's own speedhack (Ctrl+Up / Ctrl+Down
  in game, Ctrl+Left / Ctrl+Right to toggle) stacks with all of this.

### Playing with Maelstrom

[Maelstrom](https://github.com/sleepeybunney/maelstrom) is a standalone FF8
randomizer that patches the game files once and does not run during play, so
it can sit under this client. Run Maelstrom first, with "Set Seed" checked so
you can re-apply the same roll, then start the AP client. If you ever re-roll
mid-seed, put the same Maelstrom seed and settings back before you continue.
These verdicts come from reading Maelstrom's code, not yet from a live run:

| Maelstrom feature | With this world |
|---|---|
| Boss shuffle (with or without duplicates, rebalance) | Works. Boss checks fire at the same places, and a boss GF is still handed out where it always was. Leave "Restrict Ultimecia" off: the final-battle detection reads the vanilla fight |
| Draw point shuffle | Works. A check keeps its vanilla name ("Draw Point: Balamb Garden Front Gate (Cure)") while the point now gives something else; the in-game spell name still shows what the check sends |
| Shop, loot, weapon, price and Doomtrain shuffles, preset names, music, strange creatures, emergency spell | Fine |
| Card shuffle | Only with `rare_card_checks` off. The checks would still fire, but logic places each one at the card's vanilla holder |
| GF ability shuffle | Not supported. `ability_locks`, `junction_locks` and `command_locks` restore the vanilla ability sets every tick and the GF Abilities group counts against vanilla defaults. Turn the shuffle off, or run with those three locks and `gf_ability_checks` off |
| Free Roam | Never |

Maelstrom also rewrites a little magic data in kernel.bin on every run, even
its "Vanilla" preset. The client keeps that data and only rewrites names, so
in-game text still works. After Maelstrom, `/ff8verify` reports
`draw_point_defs=MODIFIED` when the draw points are shuffled and
`kernel_modded=['magic']` once a spell rename has been applied; both are
expected.

## 7. Tips per group

- **Draw points refill.** A point you drew once has sent its check; whether it
  refills later doesn't matter. Drawing a point the client never saw (offline)
  still counts as long as it hasn't refilled to full by the time you reconnect —
  and if it has, drawing it again sends it.
- **Cards you lose still count.** Rare-card and compendium checks fire on the
  first time you *obtain* a card. Losing it to an NPC afterwards is fine.
- **Rule abolition** is detected the moment a region's Random rule is gone —
  spreading other rules there doesn't undo it, and "Random Rule Extinct" means
  no region anywhere carries Random, spread copies included.
- **Stat ladders** all read lifetime counters. Nothing decays, nothing is
  missable, and none of them can be pushed backwards by reloading a save except
  by loading a genuinely older save.
- **GF abilities** — a GF the multiworld sends you arrives with its normal
  default learned set; the checks are for what you (or ability items) teach it
  beyond that. Forgetting an ability with Amnesia Greens doesn't un-send a
  check.
- **Checks-only magic** — draw whatever you like for the draw-point checks and
  the "First Draw" checks; the stock evaporates, the checks stay. Casting
  spends stock normally, and you can draw a cast spell back up to its cap.

### What exactly triggers a check

The questions beta players asked most, in one place:

- **Limit breaks** (Zell's Duel moves, Quistis's Blue Magic, Angelo's
  tricks, Selphie/Irvine/Rinoa where listed) fire when the move is
  **learned**, not when it is used. Opening the magazine or feeding the item
  is enough.
- **"First Draw: <spell>"** fires the first time the game itself hands you
  that spell — a draw point (field or world map), an enemy draw (Stock or
  Cast), or a refine all count, the moment it happens. A spell the
  **multiworld** sends you does not count: the client keeps that from
  registering as a draw until you really draw or refine it, and then it
  counts as usual. An enemy casting the spell at you does not count either
  (it used to: the game marks a spell as seen whenever anyone casts it, and
  the client now switches that off while it is attached).
- **GF abilities** — a GF can learn a locked ability; the learn still sends
  its check, and the ability is revoked a second later until its unlock item
  arrives (`/ff8` lists what is unlocked). Some abilities only appear after
  another one is learned (Leviathan's GFRecov Med-RF after Supt Mag-RF,
  Quezacotl's Card Mod after Card, Diablos's Enc-None after Enc-Half, the
  stat +% abilities after their junction). While that earlier ability is
  locked the later one can't be learned, and logic knows: it won't expect
  the later check until the unlock item for the earlier one is yours.
- **Card Club**: Jack through Heart count when the game marks them beaten.
  Dr. Kadowaki, the King (Quistis) and Joker count when you **win a card
  game against them** after they reveal themselves. The game stores no
  "beaten" mark for those three, so a win while the client is closed is
  caught on your next rematch.
- **Monsters Felled** counts kills as they happen, world-map fights
  included (the game's own total only updates when you enter a town).
- **Timber Maniacs at the Centra Ruins**: the game hands that issue over
  silently the first time you arrive, so its check (and the "issues
  collected" ladder) can fire before you notice the magazine.
- **Magazines** stay in your inventory and keep working under the name of
  whatever the multiworld put there: a "Dragon Fang" found at the Weapons
  Monthly spot is still Weapons Monthly for remodeling, and gets its own
  name back once the check is sent. The Magical Lamp and Solomon Ring are
  the exception — those are taken and replaced by what the check holds.
- **Enemy Scanned** counts distinct enemies whose Scan page you have viewed
  (Scan in battle, or the Info menu afterwards).
- **Odin and Gilgamesh** are two independent items. In the vanilla game
  Gilgamesh replaces Odin at the Seifer fight in Lunatic Pandora; here you
  keep both until that fight, after which the game's own swap applies.
- **Character junction unlocks** can sit in your starting inventory —
  `/ff8` shows which characters, junctions and commands are currently open,
  so check it before assuming everything is locked.
- **Story Keys never shut you out mid-story.** A keyed town's door opens by
  itself while the story is walking through it (in both key modes); the
  key is what lets you visit outside that window. Warps to a town only
  work once the story has reached its chapter (Esthar on Disc 1 is an empty
  map), except the places surveyed safe to enter early (Winhill, Shumi
  Village, Centra Ruins).

## 8. Saves and reloading

Your multiworld progress is stored **inside each save file** (in unused
save-variable space the game itself checksums and preserves), stamped with
your seed and slot. That gives you:

- **Reloading an older save re-delivers exactly what that save is missing** —
  GFs, key items, gil, consumables, magic, everything. You never lose items to
  a reload.
- **Starting a New Game on the same slot** receives everything again from
  item 1.
- **Checks already sent stay sent.** Reloading a save from before a check
  doesn't un-send it (Archipelago never takes checks back).

Two guard rails protect you from crediting the wrong save:

- A save stamped by a **different seed or slot** (another campaign, a test
  seed) is **frozen**: no checks sent, no items granted, and the client says
  so. Load the right save, or `/ff8adopt` to claim it for this campaign (its
  old stamp is discarded and delivery restarts from item 1).
- A save with **no stamp** that would send **8 or more checks at once** (a
  library save, someone else's file, or your own long offline session) is
  **held** and the client asks you to confirm. If it's genuinely your progress,
  `/ff8adopt` sends the held checks. This trips exactly once after a long
  offline session — that's by design.
- If the story **jumps ahead several chapters in one step** (a later-disc
  scene playing out of order, e.g. a town reached early by the Ragnarok),
  the client **holds** the story checks past that point and the goal, and
  says so. The best fix is to reload a save from before you went in: the
  hold lifts by itself and those checks come normally later. To keep
  playing from where you are instead, run `/ff8keepstory`. Loading a later
  save, or catching up after playing offline, never counts as a jump.

Steam Cloud can stay on; the client never writes save files, only the running
game's memory.

## 9. DeathLink

Turn it on in your options (`death_link: true`) or toggle it mid-session with
`/deathlink`. A full party wipe in battle sends a death to the other linked
players. A death you receive ends your next battle: your party is wiped as
soon as you are in combat (immediately if you already are). You cannot outrun
it. If it lands on the killing blow, the win still counts and the death waits
for the fight after; reviving on the field with Phoenix Downs only delays it
the same way. Your own DeathLink deaths are never credited as boss wins, and a
received death never echoes back.

## 10. Trackers

**PopTracker** — install the pack (section 3), pick *Final Fantasy VIII
(Archipelago)*, then choose **AP** in the autotracking menu at the bottom and
enter the server, slot, and password. The pack marks checks as you send them,
toggles GFs and key items as they arrive, infers your story progress from the
story beats you've checked, counts your character / junction / command
unlocks and vehicles, and reads your slot's options (which check groups are
on, the Disc 3 GF requirement, Story Gates, the lock and vehicle options) so
its availability matches the generator's ladder exactly. Four tabs:
a stylized **World Map** with pins at each check's real location and inset
panels for interiors, a **Region Board** in story order, **Quests & Extras**
for the check sets that aren't places, and **GF Abilities** (one column per
GF). The World Map has per-area sub-tabs (Balamb, Galbadia, Trabia, Esthar,
Centra, Space, Castle) besides the full view — and while the client is
running, the map **follows the player**: it jumps to the area your party is
in as you travel (the `»` toggle in the item row turns this off). Server
**hints** for checks in your world are highlighted on the maps by hint
priority (on PopTracker builds with highlight support). Everything also works
manually without a connection.

**Universal Tracker** — works with no extra files: the world regenerates from
your slot data, and the same maps ship inside `ff8.apworld` as map pages.

## 11. Client commands

The client window opens on its **FF8** tab, where every command below is a
button: game and server status at a glance, the Battle Assist and DeathLink
switches, one button per unlocked warp destination, the look-ups, and the
repair tools. A click sends the same command you could type, and the answer
appears in the log beside the buttons. Anything that can't be undone
(adopting a save, sending a check by hand, release, collect) asks first.

The command prompt at the bottom of the window works from every tab, so
typing is always an option, and the **Archipelago** and **Hints** tabs are
the standard Archipelago text client.

| Command | What it does |
|---|---|
| `/ff8` | Connection and progress status (attached?, game moment, field, checks sent, items delivered, DeathLink) **and your unlock state**: which characters can junction, which junctions and commands are still locked, GF signature abilities unlocked, vehicles and story keys held. |
| `/ff8moment [number]` | Shows the story moment (true vs. live). With a number, writes it — a repair tool for a save whose progression value was left at a vehicle spawn window's temporary value (3167 on Disc 1 or 2). The client repairs that by itself when it can; this is the manual fallback. Note the moment from a healthy save at the same point first. |
| `/ff8missed` | Diagnoses unchecked locations: how many are simply not met yet, how many are watch-only (boss kills, handouts), and lists any whose in-game condition already reads as satisfied (those should send within a second — if they don't, that's a bug report). |
| `/ff8check <name>` | Sends a check by (partial) location name. For a watch-only event the client provably missed, e.g. a boss killed while it was closed. |
| `/ff8adopt` | Accepts a held or foreign save into this campaign (see [Saves](#8-saves-and-reloading)). |
| `/ff8keepstory` | Accepts a held story jump: sends the story checks the client held after a later-disc scene played out of order (see [Saves](#8-saves-and-reloading)). Reloading an earlier save is usually the better fix. |
| `/ff8magic` | Checks-only magic mode: your current stock vs. granted cap per spell. |
| `/ff8warp [place]` | Fast Travel or Story Keys: teleport to an unlocked destination (a "Warp: <place>" item, or the destination a "Key: <area>" carries) while on the world map. No argument lists your unlocked destinations. |
| `/deathlink` | Toggles DeathLink for this session. |
| `/ff8assist [on\|off]`, `/ff8assist oneshot\|atb\|hp\|enc [on\|off]` | Battle Assist: One Shot mode (random encounters die to the first hit), ATB always full, HP kept full, no random encounters (see [Battle Assist](#battle-assist)). Off by default. |
| `/ff8verify` | Dumps raw memory values behind the checks. For bug reports and research. |

Plus all the standard Archipelago client commands (`/connect`, `/received`,
`/missing`, `/hint`, …).

## 12. Troubleshooting

**"Not attached to FF8_EN.exe."** The game isn't running, or it isn't the
Steam 2013 English version. The client names what it actually found: FF8
Remastered, a non-English 2013 executable, or just the launcher sitting open.
If `FF8_EN.exe` *is* running but can't be opened, the game is usually
running as administrator (Junction VIII often launches it that way) or an
antivirus/UAC setup blocks reading another process's memory. The client says
so, and running the Archipelago Launcher as administrator too is the usual
fix. If it finds `FF8.exe` instead, that is the 2000 PC release (or a
Junction VIII profile pointed at one); point Junction VIII at the Steam
install. The "Attached to FF8_EN.exe" log line names the exe it hooked,
which is the first thing to check if checks aren't sending.

**"Another FF8 client is already attached to the game."** You have two FF8
Client windows open. Only one client may drive the game at a time (two clients
corrupt each other's item delivery and magic caps), so the second one stands
down and does nothing until the first closes — then it takes over on its own
within a few seconds. Just close whichever window you don't want.

**"Attached, but reads are failing (game closed?)"** The game just exited or is
mid-restart; the client re-attaches on its own within a few seconds ("Lost FF8
process … re-hooking").

**Items aren't showing up.** Get to a field screen and out of every menu — the
client waits for that. Then check `/ff8` for "safe=True". If the client says
the save is **HOLDING** or **frozen**, read the message: you're on a save from
another campaign or an unstamped save, and `/ff8adopt` is the answer if it's
really yours.

**A check didn't send.** `/ff8missed` first. If it lists the location as
"satisfied but unsent", report it. If the location is watch-only (a boss kill
or a key-item handout) and the client wasn't running at the time,
`/ff8check <name>`.

**"This save is well behind the furthest point this slot has reached."** Just
a heads-up that you loaded an older save; items are re-delivered
automatically, nothing to do.

**DeathLink didn't fire.** Sends happen only on a *full* party wipe in battle
(not a Game Over from a scripted timer). Received deaths land at your next
battle if you're on the field.

**Logs.** `logs/FF8Client_*.txt` inside your Archipelago folder. Attach the
current one to any bug report.

## 13. Known limitations (beta)

- No in-game text for received items — the client and trackers show them.
  (Draw points and item checks do show their contents by name; see §6.)
- English `FF8_EN.exe` only; Remastered and PSX are not supported.
- Story Keys shut world-map doors only. Doors inside a town are the game's
  own, and keys never open a story-gated town before the story does, except
  Winhill and Shumi Village, whose interiors were surveyed (the never-gated Tomb, Centra Ruins
  and chocobo forests open early too, with the Ragnarok item).
- Not yet checks (research still pending): the Shumi Village quest, the
  Winhill vase pieces, the Master Fisherman, the Garden faction battle, the
  D-District Prison crates and Moomba gifts, the Battle Meter upgrades,
  per-enemy Scan checks, and per-forest chocobo checks (the solved-count
  ladder is in; naming each forest needs one more live capture).
- The Ultimecia goal has been verified live; the Omega goal uses the same
  battle tracker but hasn't had a live kill yet. The Edea goal reads the same
  story counter as the verified story checks but hasn't had a live finish yet.

## Reporting problems

Open an issue at https://github.com/wilsonao/ff8_arch/issues with:

- the client log (`logs/FF8Client_*.txt`),
- for a wrong or missing check: the output of `/ff8missed` and `/ff8verify`,
- what you were doing in-game at the time (screen, disc, roughly where in the
  story).
