"""The PC build's newer consoles (2026-11-22): discs for the disc systems (the GameCube's mini-disc drawn smaller),
a game card for the Switch (cart session e38bfe6); the drawn cases were removed (owner, 2026-11-22)."""
import os
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import anim, art, systems  # noqa: E402


class PcShapeTests(unittest.TestCase):
    def setUp(self):
        pygame.init()

    def test_every_pc_system_media_is_known(self):
        for s in systems.for_build("pc"):
            self.assertIn(s.media, art.MEDIA, s.id)

    def test_owner_picks_discs_and_a_card(self):
        by_id = {s.id: s.media for s in systems.PC_EMU_SYSTEMS}
        self.assertEqual(by_id, {"ps2": "dvd", "gc": "gcdisc", "wii": "dvd", "wiiu": "dvd",
                                 "ps3": "dvd", "n3ds": "n3dscard", "switch": "switchcard", "xbox": "dvd"})   # 3DS: its own card

    def test_how_they_move(self):
        self.assertEqual(anim.kind_of("dvd"), "disc")      # roll and spin like the PS1 disc
        self.assertEqual(anim.kind_of("gcdisc"), "disc")
        self.assertEqual(anim.kind_of("switchcard"), "cart")
        self.assertEqual(anim.kind_of("disc"), "disc")
        self.assertEqual(anim.kind_of("gba"), "cart")

    def test_every_shape_is_drawn(self):
        for media in ("dvd", "gcdisc", "switchcard"):
            self.assertIn(media, art.MEDIA, media)
            self.assertIsNotNone(art.template(media), media)   # assets/carts/<media>.png via carts.json
        for media in ("dvd", "gcdisc"):
            self.assertEqual(art.template(media)[2], "ring")   # a disc scan prints on the face
            self.assertIn(media, art.RINGS)
            self.assertIn(media, art.HOLES)
        # one real-disc look for PS1, Wii (dvd) and GameCube (owner, 2026-12-19)
        self.assertEqual(art.RINGS["dvd"], art.RINGS["disc"])
        self.assertEqual(art.RINGS["gcdisc"], art.RINGS["disc"])

    def test_gamecube_disc_smaller_true_to_life(self):
        self.assertAlmostEqual(art.SHELF_SCALE["gcdisc"], 0.67)
        handheld = {s.media for s in systems.SYSTEMS}
        self.assertFalse(handheld & set(art.SHELF_SCALE))       # the handheld's shapes all stay 1.0

    def test_the_handheld_list_is_untouched(self):
        self.assertFalse({s.media for s in systems.SYSTEMS} & {"dvd", "gcdisc", "switchcard"})


if __name__ == "__main__":
    unittest.main()
