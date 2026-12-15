"""The label video sits exactly on the printed label (owner, 2026-11-30: "trailers are broken on SP gameboy advance... it was bigger
than the carts label area"; "fix for all systems if needed"). The SP's Minish Cap was a Skraper cart photo (cart_art "skraper"): the
label was found right, then shelf_fx._extend_label grew it 12 % down into the plain plastic under it, because it judged "plastic"
only by the colours at the cart's outer sides (a GBA cart's light and dark bevels; the flat face between is neither).
Here, on the SP, PC and phone profiles: every game's own shape and every shape the Ports game can take, at every Games size,
selected and at a neighbour's size: the video's box is the printed label's box (its hairline edge included) within 2 px at the
handheld's scale; and on a cart photo with bevels, a face colour of its own and a dark notch (drawn here like the SP's GBA photos:
no scraped picture in the repo), the label is found and not the plastic under it, at every size. The phone's systems are fixed
when CartShelf is imported (CARTSHELF_PROFILE), so that profile runs in a child process, as the other Android tests."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pygame  # noqa: E402

from cartshelf import anim, art, rom_setup, scale, shapes, shelf_fx  # noqa: E402
from cartshelf.config import ZOOMS  # noqa: E402
from needs_android import needs_android  # Android-only parts: skipped where cartshelf/android isn't there (the public copy)  # noqa: E402

MAGENTA, GREEN, BACK = (255, 0, 255), (0, 255, 0), (0, 0, 40)
MUST = {"gba", "gb", "snes", "nes", "n64", "md", "port", "umd"}      # shapes every profile has to have checked


class FakePlayer:
    behind = False
    fit = None

    def __init__(self, key, colour=GREEN, size=(240, 160)):
        self.key = key
        self._frame = pygame.Surface(size)
        self._frame.fill(colour)

    def frame(self):
        return self._frame

    def alpha(self, now):
        return 255


def bbox(surf, colour, near=48):
    m = pygame.mask.from_threshold(surf, colour, (near, near, near, 255))     # (smoothscaled edges: a few points off the colour)
    rects = m.get_bounding_rects()
    return rects[0].unionall(rects[1:]) if rects else None


def edges(a, b):
    return [p - q for p, q in zip((a.left, a.top, a.right, a.bottom), (b.left, b.top, b.right, b.bottom))]


def _solid(path, w, h, *a):
    s = pygame.Surface((max(1, w), max(1, h)))
    s.fill(MAGENTA)
    return s


def check_profile(profile, extra) -> dict:
    """Draw every case on `profile`; {"done": shapes checked, "bad": [what failed]}."""
    from cartshelf import systems
    from cartshelf.app import App
    from cartshelf.config import load_config
    from cartshelf.ui import NEIGHBOUR, box_height
    bad, done = [], set()
    with tempfile.TemporaryDirectory() as tmp:
        roms = Path(tmp) / "roms"
        for s in systems.SYSTEMS:
            if s.extensions:
                (roms / s.id).mkdir(parents=True, exist_ok=True)
                (roms / s.id / f"Amber{s.extensions[0]}").write_bytes(b"#!/bin/sh\n")
        before = (scale.S, scale.ART)
        if profile == "android":            # its shelves are the systems with an emulator: RetroArch, as the other Android tests
            from cartshelf.android import launch
            launch.is_installed = lambda p, jni=None: p == "com.retroarch"
        # (the PC's "port" shape is a Steam game's: one made up, so it's the same on a PC without Steam)
        from cartshelf import pc
        from cartshelf.library import LinkGame
        steam = next(s for s in systems.PC_SYSTEMS if s.id == "steam")
        one = LinkGame(steam, Path("C:/x"), "Lantern Harbor", None, "steam:1234", uri="steam://rungameid/1234")
        with mock.patch.object(rom_setup, "candidates", lambda: []), mock.patch.object(pc, "sources", lambda: [lambda: {"steam": [one]}]), \
                mock.patch.object(pc, "installed_launchers", lambda: {"steam"}):
            app = App(load_config(str(roms), str(Path(tmp) / "data"), dry_run=True, windowed=True, profile=profile, **extra),
                      headless=True)
        r = app.renderer
        try:
            with mock.patch.object(art, "label_choice", lambda theme, g: ("art", Path("label.png"))), \
                    mock.patch.object(art.ArtCache, "_label", lambda self_, *a: _solid(*a)), \
                    mock.patch.object(art, "fit_spec", lambda *a: None):

                def check(game):
                    media = game.system.media
                    kind = anim.kind_of(media)
                    if kind == "disc" and media not in art.WINDOWS or art.template(media) is None:
                        return                   # (round discs: test_shape_videos; no template: no label slot)
                    kind = "cart" if media in art.WINDOWS else kind
                    r.art.forget(game.key)
                    r.art._base(game)            # built now (else a stand-in until the label thread has it)
                    for zoom in ZOOMS:
                        for near in (0.0, 1.0):  # selected / a neighbour's size
                            h = box_height(media, ZOOMS[zoom]) * (1 - (1 - NEIGHBOUR) * near)
                            c = pygame.Surface((r.w, r.h))
                            c.fill(BACK)
                            x = r.w / 2 + 0.4                   # (a cart rarely stands on a whole pixel)
                            st = {"x": x, "h": h, "zoom": 1.0, "lift": 0.0, "dim": False, "angle": 0.0, "squash": 1.0}
                            floor = r.h - 40
                            r.art.begin_frame()
                            surf = r.art.get(game, h)
                            c.blit(surf, (x - surf.get_width() / 2, floor - h / 2 - surf.get_height() / 2))   # as _draw_item
                            printed = bbox(c, MAGENTA, 64)      # (its hairline edge, 55 of black over it, counts)
                            shelf_fx._label_video(r, c, game, st, floor, FakePlayer(game.key), kind)
                            video = bbox(c, GREEN)
                            where = f"{profile} {game.key} as {media}, {zoom}, {'neighbour' if near else 'selected'} (h {h:.0f})"
                            if printed is None or video is None:
                                bad.append(f"{where}: printed {printed}, video {video}")
                                continue
                            slack = round(2 * max(1.0, scale.S)) + (round(2 * scale.S) if kind == "box" else 0)  # the Deck: P(2) more
                            if any(abs(e) > slack for e in edges(video, printed)):
                                bad.append(f"{where}: video {video} vs printed {printed}, edges {edges(video, printed)}")
                    done.add(media)

                games = [g for gs in app.library.values() for g in gs]
                for game in games:                                # each in its own shape
                    check(game)
                port = next((g for g in games if g.system.id == "ports"), None)
                if port is not None:                              # the Ports game in every shape it can take
                    for media, _ in shapes.choices():
                        app.theme.cart_games[port.key] = {"shape": media}
                        app.apply_shapes(everything=True)
                        check(port)
        finally:
            r.art.stop(10.0)
            scale.S, scale.ART = before
    return {"done": sorted(done), "bad": bad}


class PrintedLabel(unittest.TestCase):
    def verdict(self, profile, out):
        self.assertEqual(out["bad"], [], f"{profile}: {len(out['bad'])} cases off")
        must = MUST - {"port"} if profile == "android" else MUST          # (the phone has no Ports shelf)
        self.assertTrue(must <= set(out["done"]), f"{profile}: checked only {out['done']}")

    def test_handheld(self):
        self.verdict("rg34xx-sp", check_profile("rg34xx-sp", {}))

    def test_pc(self):
        self.verdict("pc", check_profile("pc", {}))

    @needs_android
    def test_phone(self):
        code = ("import json, sys; sys.path.insert(0, sys.argv[1]); sys.path.insert(0, sys.argv[1] + '/tests'); "
                "import test_label_video_rect as t; "
                "print('RESULT ' + json.dumps(t.check_profile('android', {'screen_size': (2400, 1080)})))")
        env = {**os.environ, "CARTSHELF_PROFILE": "android", "SDL_VIDEODRIVER": "dummy", "SDL_AUDIODRIVER": "dummy",
               "CARTSHELF_DEV_NOLOG": "1"}
        p = subprocess.run([sys.executable, "-c", code, str(ROOT)], env=env, capture_output=True, text=True, timeout=600)
        line = next((ln for ln in p.stdout.splitlines() if ln.startswith("RESULT ")), None)
        self.assertIsNotNone(line, f"the phone run gave nothing: {p.stderr[-2000:]}")
        self.verdict("android", json.loads(line[len("RESULT "):]))


class CartPhoto(unittest.TestCase):
    """A whole-cart photo like the SP's GBA ones: light left bevel, dark right bevel, a face of its own colour, the label, a dark notch."""

    LABEL = pygame.Rect(110, 105, 580, 305)          # on an 800 x 473 photo, as Minish Cap's

    @classmethod
    def setUpClass(cls):
        pygame.display.init()
        pygame.display.set_mode((1, 1))
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.path = Path(tmp.name) / "cart.png"
        p = pygame.Surface((800, 473), pygame.SRCALPHA)
        pygame.draw.rect(p, (80, 80, 82, 255), (3, 1, 792, 464), border_radius=24)
        pygame.draw.rect(p, (127, 127, 127, 255), (3, 60, 40, 380))          # the light bevel (sampled at 4 %)
        pygame.draw.rect(p, (56, 56, 56, 255), (755, 60, 40, 380))           # the dark one (96 %)
        pygame.draw.rect(p, (40, 120, 60, 255), cls.LABEL)                    # the label
        pygame.draw.rect(p, (200, 60, 40, 255), (300, 180, 200, 90))         # its title
        pygame.draw.polygon(p, (48, 48, 50, 255), [(330, 425), (470, 425), (400, 455)])   # the notch under it
        pygame.draw.rect(p, (64, 64, 66, 255), (110, 418, 580, 3))           # a moulding line under the label
        pygame.image.save(p, str(cls.path))

    def test_the_label_not_the_plastic_under_it(self):
        for h in (90, 100, 124, 148, 180, 220, 260, 390):
            with self.subTest(h=h):
                w = round(art.media_size("gba", h)[0])
                surf = art.whole_photo(self.path, w, h)
                shelf_fx._labels.clear()
                found = shelf_fx._photo_label(SimpleNamespace(key=f"photo{h}"), surf)
                box = shelf_fx._visible(None, surf)
                k = box.h / 464
                truth = pygame.Rect(round(box.x + (self.LABEL.x - 3) * k), round(box.y + (self.LABEL.y - 1) * k),
                                    round(self.LABEL.w * k), round(self.LABEL.h * k))
                self.assertIsNotNone(found)
                # (the found label is grown a little on purpose, max(2, 1.5 % of it) a side, so its own edge never peeks out)
                slack = max(2, round(truth.h * 0.015)) + 2
                self.assertTrue(all(abs(e) <= slack for e in edges(found, truth)), f"found {found}, the label is {truth}")

    def test_a_misread_photo_stays_near_its_shapes_label_area(self):
        """The safety net: whatever the colour test finds, the video never spreads far past the shape's own label area."""
        surf = pygame.Surface((258, 148), pygame.SRCALPHA)
        surf.fill((80, 80, 82, 255))
        surf.fill((200, 40, 40, 255), (20, 10, 220, 136))   # a "label" that runs to the bottom edge
        g = SimpleNamespace(key="misread", system=SimpleNamespace(media="gba"))
        shelf_fx._labels.clear()
        found = shelf_fx._photo_label(g, surf)
        fx, fy, fw, fh = art.template("gba")[1]
        slot = pygame.Rect(round(fx * 258), round(fy * 148), round(fw * 258), round(fh * 148))
        self.assertIsNotNone(found)
        self.assertLessEqual(found.bottom, slot.bottom + round(148 * shelf_fx.SLOT_SLACK) + 1)
        self.assertGreaterEqual(found.top, slot.top - round(148 * shelf_fx.SLOT_SLACK) - 1)


if __name__ == "__main__":
    unittest.main()
