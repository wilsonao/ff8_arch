# AI usage disclosure — FF8 Archipelago

*To pin in the Discord thread. Fits in a single message. Answers the questions in the server's AI-disclosure policy (2026-10), in their order.*

---

**AI disclosure — Final Fantasy VIII (Steam 2013) Archipelago world** (apworld, client, PopTracker pack)

**Was AI used?** Yes, extensively.

**Which tools?** Claude Code, Anthropic's AI coding assistant. No AI image, music or voice tools.

**What for?**
- **Code:** the apworld (items, locations, logic, options), the memory-reading client and its window, the automated tests, and the PopTracker pack and map generators.
- **Reverse engineering:** reading FF8's executable, save format and field scripts to find the memory addresses the client uses, cross-checked against 285 real save files.
- **Writing:** first drafts of the docs, release notes and these Discord posts, and sorting the bug reports from this thread.

**How extensively?** Claude wrote most of the code and documentation, with me directing. I decide what gets built, how it should play, and what ships. Every commit except the automated CI checksum updates carries a `Co-Authored-By: Claude` line, so the git history shows where AI was involved.

**How much human review?** I review all the code Claude writes, in depth, and I play-test in the actual game with the client attached, on my own seeds. Fixes for bugs reported here are checked in the game wherever possible; when one hasn't been yet, the release notes say so. Also, 700+ automated tests (also written with Claude) run on every change against two Archipelago versions. They catch regressions but don't replace my review.

**What has no AI in it:**
- No AI-generated art, music or writing goes into the game. The mod patches no game files: it reads memory, hands out the game's own items, and swaps a few of the game's own text strings (draw-point and item names, pickup lines) for fixed templates like "Sent [item] to [player]!".
- The tracker maps are drawn by a program (written with Claude) from the game's own map data, not by an image generator.
- The Community Art variant uses hand-made art by caedesender.

Questions welcome, happy to go into detail.
