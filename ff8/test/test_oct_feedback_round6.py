"""Regression tests for the Discord report of 26 Oct 2026 (Chugganomics):
everyone greyed out at "Who will draw?" in Laguna's dream and again at
Galbadia Garden, so the draw points' checks could not be taken.

FF8_EN.exe greys a name unless that character has the Draw command AND can
stock one more copy of the point's REAL spell (first stack under 100, or a
free slot). The client renames that spell to the multiworld item, so a full
character was invisible, and add_magic piled overflow onto Squall as second
stacks (Laguna IS Squall's record in the dreams). With draw point checks on,
the client now lets any Draw holder drain the point for 0 copies, and
add_magic spills overflow onto a character who doesn't hold the spell yet.
"""

import struct
import unittest
from unittest import mock

from .. import memory
from ..client import maintain_draw_point_patches
from .test_oct_feedback_round5 import CodeProc

IMAGE_BASE = 0x400000


def proc(patched: bool = False) -> CodeProc:
    ff8 = CodeProc()
    for offset, vanilla, new in memory.DRAW_POINT_PATCHES:
        ff8.write_bytes(offset, new if patched else vanilla)
    return ff8


def ctx_for(ff8, draw_point_checks: bool):
    return mock.Mock(ff8=ff8, slot_data={"draw_point_checks": draw_point_checks},
                     draw_patches_on=None)


def site_bytes(ff8) -> list[bytes]:
    return [ff8.read_bytes(offset, len(vanilla))
            for offset, vanilla, _ in memory.DRAW_POINT_PATCHES]


VANILLA = [vanilla for _, vanilla, _ in memory.DRAW_POINT_PATCHES]
PATCHED = [patched for _, _, patched in memory.DRAW_POINT_PATCHES]


class TestDrawPointSites(unittest.TestCase):
    def test_sites_are_the_two_short_jumps(self):
        # 0x522B65 jne 0x522BCB: 0x47ED90 said "no room" -> the name stays grey.
        # 0x522E31 jne 0x522E6C: copies were stocked -> "stocked N", drain.
        targets = {0x122B65: 0x522BCB, 0x122E31: 0x522E6C}
        for offset, vanilla, patched in memory.DRAW_POINT_PATCHES:
            self.assertEqual(vanilla[0], 0x75)                  # jne rel8
            rel = struct.unpack("<b", vanilla[1:])[0]
            self.assertEqual(IMAGE_BASE + offset + 2 + rel, targets[offset])
            self.assertEqual(len(patched), len(vanilla))
        menu, zero = memory.DRAW_POINT_PATCHES
        self.assertEqual(menu[2], b"\x90\x90")                  # fall through
        self.assertEqual(zero[2], b"\xeb" + zero[1][1:])        # same target, always


class TestDrawPointPatches(unittest.TestCase):
    def test_applied_with_draw_point_checks(self):
        ff8 = proc()
        ctx = ctx_for(ff8, True)
        maintain_draw_point_patches(ctx)
        self.assertEqual(site_bytes(ff8), PATCHED)
        self.assertTrue(ctx.draw_patches_on)

    def test_acts_once_per_process(self):
        ff8 = proc()
        ctx = ctx_for(ff8, True)
        maintain_draw_point_patches(ctx)
        ff8.write_bytes(memory.DRAW_POINT_PATCHES[0][0], VANILLA[0])
        maintain_draw_point_patches(ctx)                        # no re-read
        self.assertEqual(site_bytes(ff8)[0], VANILLA[0])

    def test_vanilla_without_draw_point_checks(self):
        ff8 = proc()
        maintain_draw_point_patches(ctx_for(ff8, False))
        self.assertEqual(site_bytes(ff8), VANILLA)

    def test_a_second_seed_without_the_checks_gets_vanilla_back(self):
        ff8 = proc()
        ctx = ctx_for(ff8, True)
        maintain_draw_point_patches(ctx)
        ctx.slot_data = {"draw_point_checks": False}
        maintain_draw_point_patches(ctx)
        self.assertEqual(site_bytes(ff8), VANILLA)

    def test_already_patched_process_is_kept(self):
        """The client restarted while the game kept running."""
        ff8 = proc(patched=True)
        maintain_draw_point_patches(ctx_for(ff8, True))
        self.assertEqual(site_bytes(ff8), PATCHED)

    def test_a_mod_owning_one_site_leaves_both_vanilla(self):
        ff8 = proc()
        hooked = b"\xcc\xcc"
        ff8.write_bytes(memory.DRAW_POINT_PATCHES[1][0], hooked)
        ctx = ctx_for(ff8, True)
        with self.assertLogs("Client", level="WARNING"):
            maintain_draw_point_patches(ctx)
        self.assertEqual(site_bytes(ff8), [VANILLA[0], hooked])


if __name__ == "__main__":
    unittest.main()
