"""The 3D room's finished shadows kept on the card (cartshelf/shadow_store.py): the same pictures as drawn ones, read at the next start."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

import test_preload  # noqa: E402
from cartshelf import room, shadow_store, wall_scene  # noqa: E402


def flat(got):
    """A shadow as plain values."""
    (ww, wh, low), pad, foot, pieces = got

    def one(pic):
        return None if pic is None else (pic.get_size(), pic.get_masks(), pic.get_flags() & pygame.SRCALPHA, pygame.image.tobytes(pic, "RGBA"))
    return ww, wh, one(low), pad, one(foot), [(one(pic), at) for pic, at in pieces]


class Files(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "shadows"
        pygame.init()
        pygame.display.set_mode((640, 480))
        room.forget()
        self.addCleanup(room.forget)
        self.addCleanup(lambda: room.STORE.__setitem__(0, None))

    def surf(self, w=180, h=140, kind="cart"):
        s = pygame.Surface((w, h), pygame.SRCALPHA)
        if kind == "disc":
            pygame.draw.circle(s, (200, 200, 210, 255), (w // 2, h // 2), min(w, h) // 2)
        else:
            pygame.draw.rect(s, (90, 40, 160, 255), (0, 0, w, h), border_radius=12)
        return s.convert_alpha()

    def made(self, surf, tint=None, store=None):
        room.STORE[0] = store
        room.forget()
        return room._shadow(surf, ("k",), tint)

    def test_a_kept_one_is_the_drawn_one(self):
        for surf, tint in ((self.surf(), None), (self.surf(120, 120, "disc"), None), (self.surf(90, 150), (40, 160, 90))):
            with self.subTest(size=surf.get_size(), tint=tint):
                drawn = self.made(surf, tint)
                first = shadow_store.Store(self.folder)
                self.assertEqual(flat(self.made(surf, tint, first)), flat(drawn))
                self.assertEqual((first.read, first.drawn), (0, 1))
                first._write(lambda: None)
                second = shadow_store.Store(self.folder)
                with mock.patch.object(room, "blur", side_effect=AssertionError("drawn again")):
                    self.assertEqual(flat(self.made(surf, tint, second)), flat(drawn))
                self.assertEqual((second.read, second.drawn), (1, 0))

    def test_another_picture_colour_or_code_is_another_file(self):
        store = shadow_store.Store(self.folder)
        a, b = self.surf(), self.surf()
        b.set_at((0, 70), (0, 0, 0, 0))
        names = {store.name(a, None), store.name(b, None), store.name(a, (1, 2, 3))}
        with mock.patch.object(shadow_store, "_code", [None]), mock.patch.object(room, "DARK", 71):
            names.add(store.name(a, None))
        with mock.patch.object(shadow_store, "_code", [None]), mock.patch.object(wall_scene, "_blur", lambda s, r: s):
            names.add(store.name(a, None))
        self.assertEqual(len(names), 5)

    def test_a_damaged_file_is_drawn_again_and_goes(self):
        surf = self.surf()
        store = shadow_store.Store(self.folder)
        drawn = flat(self.made(surf, None, store))
        store._write(lambda: None)
        path, = self.folder.iterdir()
        good = path.read_bytes()
        for data in (good[:len(good) // 2], b"", b"x" * 400):
            path.write_bytes(data)
            again = shadow_store.Store(self.folder)
            with self.assertLogs("cartshelf.shadow_store", "WARNING"):
                self.assertEqual(flat(self.made(surf, None, again)), drawn)
            self.assertEqual(again.drawn, 1)
            self.assertFalse(path.exists())

    def test_the_card_full_or_read_only_ends_the_writing(self):
        store = shadow_store.Store(self.folder)
        self.made(self.surf(), None, store)
        with mock.patch.object(Path, "write_bytes", side_effect=OSError("no space")), self.assertLogs("cartshelf.shadow_store", "WARNING"):
            store._write(lambda: None)
        self.assertTrue(store.closed)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_old_ones_go_and_used_ones_stay(self):
        store = shadow_store.Store(self.folder)
        self.made(self.surf(), None, store)
        store._write(lambda: None)
        used, = self.folder.iterdir()
        old, new = self.folder / "old.shadow", self.folder / "new.shadow"
        for p, days in ((old, 9), (new, 1), (used, 30)):
            if p is not used:
                p.write_bytes(b"x")
            os.utime(p, (time.time() - days * 86400,) * 2)
        self.assertEqual(store.tidy(), 1)
        self.assertEqual({p.name for p in self.folder.iterdir()}, {used.name, new.name})
        self.assertLess(time.time() - used.stat().st_mtime, 3600)

    def test_every_drawing_function_is_in_the_name(self):
        """A room.py / wall_scene.py function _shadow calls that isn't in CODE would leave old pictures in use after a change to it."""
        for owner, key in ((room, "room"), (wall_scene, "wall_scene")):
            called, todo = set(), [getattr(owner, n).__code__ for n in shadow_store.CODE[key]]
            while todo:
                code = todo.pop()
                called |= set(code.co_names)
                todo += [c for c in code.co_consts if hasattr(c, "co_code")]
            here = {n for n in called if callable(getattr(owner, n, None)) and getattr(getattr(owner, n), "__module__", "") == owner.__name__}
            self.assertLessEqual(here - {"_keep_shadow", "_blur_file", "_keep"}, set(shadow_store.CODE[key]))
        numbers = {n for n in room._shadow.__code__.co_names if n.isupper()} | {"TURNED", "DZ"}
        for c in room._shadow.__code__.co_consts:
            if hasattr(c, "co_names"):
                numbers |= {n for n in c.co_names if n.isupper() and len(n) > 1}
        self.assertLessEqual(numbers - {"STORE", "SRCALPHA", "BLEND_RGBA_MULT", "S"}, set(shadow_store.VALUES))


class Starts(test_preload.Base):
    def tearDown(self):
        room.STORE[0] = None
        room.forget()

    def test_the_next_start_draws_none(self):
        app = self.make()
        self.assertTrue(app.theme.room())
        self.assertGreater(room.STORE[0].drawn, 4)
        end = time.monotonic() + 20
        while time.monotonic() < end and (not app.preload.tidied or room.STORE[0].waiting):
            self.frame(app)
            time.sleep(.01)
        time.sleep(.3)
        drawn = {k: flat(v) for k, v in room._shadows.items()}
        app.preload.stop()
        room.forget()
        again = self.make()
        self.assertEqual(room.STORE[0].drawn, 0, again.preload.report)
        self.assertGreater(room.STORE[0].read, 4)
        for k in set(drawn) & set(room._shadows):
            self.assertEqual(flat(room._shadows[k]), drawn[k])
        self.assertIn("shadows ", again.preload.report)

    def test_a_game_ends_it(self):
        app = self.make()
        store = room.STORE[0]
        app.preload.stop()
        self.assertTrue(store.closed)
        self.assertIsNone(room.STORE[0])
        app.preload.begin()                                 # (the way back: Stay open)
        self.assertFalse(room.STORE[0].closed)


if __name__ == "__main__":
    unittest.main()
