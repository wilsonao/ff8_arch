# Discord replies, feedback of 26 Oct – 6 Dec 2026 (drafts, not posted)

Per-person replies for v0.11.0. Post `v0.11.0-announcement.md` to the thread
first, then each of these as a reply to that person's message.

A few words used below, for anyone new to Archipelago:

- A **check** is a spot in the game that holds one item from the shared
  pool (a draw point, a boss win, a learned ability). Reaching it sends that
  item to whoever it belongs to.
- **Logic** is the generator's model of what you can reach with the items
  you hold. It never blocks you in the game; it only decides where things
  may be placed.
- A **sphere** is a step of that model: sphere 1 is everything reachable
  before anyone has sent you anything, sphere 2 is what sphere 1's items
  open, and so on.
- **Story Keys** is the option that locks towns and dungeons on the world
  map until you receive "Key: <place>".
- **Stock** items ("Firaga Stock") are how checks-only magic mode hands you
  spells: each one adds that many of the spell and raises how many you may
  hold.
- The **client** is the Archipelago window that attaches to the running
  game.

---

## Chugganomics

Both of yours are fixed. The green Propagator on the lift was one of two
that could never send (the game uses the same battle for both greens), and
Magic Collection 20/30/40 and First Draw: Tornado were the game marking
multiworld-sent spells as drawn during battles, then the client undoing it.

On the draw point in Laguna's third dream that held your friend's key: can
you tell me which one it was (Drain, Dispel, Reflect or Curaga, or just
where it stood)? The game data has all four Winhill points in the
present-day town as well, so I want to check that exact one before I mark
anything as dream-only.

On Maelstrom: boss checks are credited by which battle you win, so a boss
randomizer hands out checks in whatever order it shuffles the fights (Norg
on Disc 1 gave you Leviathan's). That mix is not something logic can follow
today.

## KiraProd

Thank you, and glad it gave you a new way through FF8. The Propagator
problem is fixed: the second of each colour could not send its check in
v0.10.0. The fix is in the client, so it works on a seed already running.

On the client not hooking: your screenshot shows "The FF8 2013 launcher is
open but the game itself isn't running yet". The client attaches to the
game, not the launcher, so press Play in the launcher and it connects by
itself. If it still says "Waiting for FF8_EN.exe" with the game running,
tell me which language your game is in; only the English executable is
supported right now.

The Doomtrain idea is a good one and it is on the list. For now, Steel
Pipes, Malboro Tentacles and Remedy+ are in the item pool as packs, so the
multiworld can hand you the recipe.

## Meyrime

- **Seed version**: from v0.11.0 the client prints the version the
  seed was generated with when you connect. Older seeds carry no version, so
  for yours there is no way to read it back, sorry.
- **Balamb locking again**: that is Story Keys in `areas` mode working as
  written. While the story needs you in a place its door is open without
  the key, and when that stretch ends (for Balamb, after the liberation)
  the door needs "Key: Balamb" again, which in `areas` mode is out in the
  multiworld like any other key. `story` mode starts you with the Balamb and
  Fire Cavern keys. Same rule for your friend's chocobo forest.
- **Odin twice**: fixed. Beating Odin now only sends that check's item.
- **Progressive Magic**: each "Progressive Life" you receive unlocks and
  stocks the next spell of that family: the first is Life, the second
  Full-life. Fire, Blizzard, Thunder and Cure work the same way with three
  steps each.
- **Stock magic and the 100 limit**: a stack holds 100. When an item brings
  more than fits, the client gives it to another character, and as a last
  resort starts a second stack of the same spell, which is the overflow you
  saw. Two warnings: you cannot hand an overflow stack back to someone who
  already has 100, and the game's Rearrange → Auto deletes second stacks.
  v0.11.0 seeds send at most 100 per item, so this gets rare.
- **Tracker**: that was the Visual Tracker "Extras" board drawing its panels
  over each other. Fixed in tracker pack 0.17.0, which lays them out side
  by side.
- **Logic looking wrong**: if you can give me one or two checks by name that
  showed as out of logic while you could do them (or the other way round),
  I can chase it. One known reason: the tracker follows how far your story
  has got, so a check from a later disc stays "out" until you are there.
- **Free roam**: noted. Not soon, the story-ordered game is what the whole
  logic is built on.

## DrMisunderstood

Thank you for the run reports, they did most of this round's work. Going
down your lists:

- **Magic Abundance**: you were right, 150 was far too high. Default is 75
  now and one item tops out at 100.
- **Tutorial "save loaded" message**: fixed.
- **Winhill hidden draw point (Laguna dream 3)**: which one was it? The
  game data shows all four Winhill points in the present-day town too, so I
  want to test that exact one before changing anything.
- **Rearrange**: that is the game, not the client taking magic back.
  Rearrange → Auto was never written for a second stack of one spell or for
  the spells the base game never lets you stock (Percent, Catastrophe, Wall,
  The End), and it drops them. Sort by hand when you hold either. Items now
  carry at most 100, so second stacks get rare.
- **AP multiplier**: the message now shows the real numbers, and an ability
  that reaches its cost through the bonus is learned at once and sends its
  check.
- **Odin unlocked by beating him**: fixed, same for Phoenix and Gilgamesh.
  The check's item is the reward; the GF comes from its own item.
- **Timber Maniacs at the Centra Ruins**: vanilla. The game hands that issue
  over silently the first time you arrive.
- **Propagators, Adel Defeated, Jumbo Cactuar**: all fixed (details in the
  announcement). The Tonberry King is fine with Tonberry owned, as AmphaRaven
  said.
- **Triple draw point outside the castle**: added as a check.
- **Energy Crystals, Dragon Fangs, Malboro Tentacles, Remedy+, Steel
  Pipes**: the first two come in packs now and the other three are new packs.
- **Progressive families**: their Stocks are in the pool now. A family Stock
  refills the strongest spell you have unlocked, so the chain still matters.
- **Draw points when you hold 100 of the real spell**: on field draw points
  the v0.11.0 client lets anyone with the Draw command take the check even when
  full (they stock nothing, the check sends). Hidden world-map points still
  show the real spell name and still need room; that is on the list.
- **Missable toggle, stricter Story Keys, the three Laguna pickups in
  Lunatic Pandora**: all written down. None of them made this release.

And yes, the update is out: v0.11.0. None of it has had a playthrough yet,
so if anything above misbehaves, post your client log.

## Vayu, Lanternal, BassJackal (Master Room draw point)

Lanternal's digging was exactly right, thank you: that Life draw point only
exists on the unused copy of the room, which is entered from the final boss
room and nowhere else. The check is removed from new seeds.

BassJackal, your Quistis's Junctions is not lost: on a seed that still has
that check, the v0.11.0 client sends it for you when you step into the castle.

## BassJackal (Phoenix Summoned)

That was a bug: the check watched for the game handing you Phoenix, which
cannot happen once the multiworld's GF Phoenix is already yours. With the
v0.11.0 client, using a Phoenix Pinion in a battle sends it. If you have no
Pinion left, `/ff8check Phoenix Summoned` in the client sends it by hand.

## Nova Ozuka

- **Stuck at the Garden gate, invisible on the world map**: that came from
  boarding the Ragnarok before the story was ready for it. The ship is now
  held until you leave the Garden for the Timber mission, so it cannot land
  on you after the Fire Cavern any more. Reloading the Dollet save was the
  right call.
- **"entrance script does not match" wall**: a false alarm, your Story Keys
  were fine. The client read the doors while the world map was still loading
  them. It now waits and only reports a door that stays wrong.
- **Selphie's weapon**: that check was in logic much too early, which is how
  a key ended up behind it. It now waits for Fisherman's Horizon. For the
  remodel itself you do not need the magazine: the junk shop lists a weapon
  as soon as you hold its materials, and her first upgrade is 2 Steel Orbs
  and 2 Sharp Spikes.

## Phiroth

Sorry about that one. After you loaded the save, the client kept the magic
limits it had worked out for the save before it and took your Thunder and
Cure back. Fixed two ways: magic the multiworld sent can no longer be
repossessed whatever the client believes, and save loads are detected from
the save's own counters, not only its clock. With the new client your limits
for those spells come back as soon as you connect, so you can draw them
again up to what you were sent.

## KasJos

Sphere 1 is not "the first few minutes"; it is everything you can reach
before anyone has sent you a single item. FF8's story carries you a long way
without needing anything, so a good piece of Disc 1 lands in sphere 1,
Dollet's square included (BassJackal's estimate of a quarter through Disc 1
is about right). If you want smaller steps, set `story_gates: tight`: it
asks for a few more items at every chapter, so less is open from the start
and progression is spread across more spheres.
