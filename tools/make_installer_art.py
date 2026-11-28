"""CartShelf's installer pictures, drawn in code from our own art (owner, 2026-11-22): nothing from elsewhere.

    python tools/make_installer_art.py [OUT_DIR]          (default dist/installer-art)

Writes what installer/CartShelf-PC.iss uses when present:
  wizard-164.bmp, wizard-328.bmp   the big left panel of the welcome / finish pages (100% and 200% DPI)
  small-55.bmp, small-110.bmp      the small top-right picture of the other pages
  cartshelf.ico                    the logo icon (setup, uninstaller, shortcuts)
Made from: the flat dark background of the Scrape Helper's look, the shelf logo (logo.py), two of our drawn carts
(assets/carts, "CartShelf" wording) and the name. Inno Setup wants 24-bit BMPs, so the pictures are flat 24-bit.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

WIZARD = (164, 314)
SMALL = 55
CREAM = (240, 236, 226)
BG = (24, 24, 30)           # the Scrape Helper's "shelf" look: #18181e, cream text, amber #f0ba50
DIM = (150, 152, 160)
AMBER = (240, 186, 80)


def _setup():
    import pygame
    pygame.display.init()
    pygame.font.init()
    if pygame.display.get_surface() is None:
        pygame.display.set_mode((1, 1))
    return pygame


def _fit(pygame, img, w, h):
    k = min(w / img.get_width(), h / img.get_height())
    return pygame.transform.smoothscale(img, (max(1, round(img.get_width() * k)), max(1, round(img.get_height() * k))))


def _cart(pygame, media: str):
    """One of our drawn carts (assets/carts): since 2026-11-22 every build shows "CartShelf" wording only, so
    these are the same carts the app uses. None if the picture is missing."""
    from cartshelf import art
    t = art.template(media)
    return t[0] if t else None


def wizard(scale: int = 1):
    """The big left panel (the Scrape Helper's flat dark look): the logo, the name, two drawn carts on an amber shelf."""
    pygame = _setup()
    from cartshelf import art, logo
    w, h = WIZARD[0] * scale, WIZARD[1] * scale
    s = pygame.Surface((w, h))
    s.fill(BG)
    mark = _fit(pygame, logo.draw(1.0), int(w * 0.78), int(h * 0.22))
    top = int(h * 0.12)
    s.blit(mark, ((w - mark.get_width()) // 2, top))
    name = art.font(max(10, int(20 * scale))).render("CartShelf", True, CREAM)
    y = top + mark.get_height() + 10 * scale
    s.blit(name, ((w - name.get_width()) // 2, y))
    tag = art.font(max(8, int(10 * scale))).render("your games on a shelf", True, DIM)
    s.blit(tag, ((w - tag.get_width()) // 2, y + name.get_height() + 2 * scale))
    shelf_y = int(h * 0.84)
    pygame.draw.rect(s, AMBER, (int(w * 0.08), shelf_y, int(w * 0.84), max(2, 3 * scale)), border_radius=2 * scale)
    x = int(w * 0.12)
    for media, height in (("gb", 0.30), ("snes", 0.22)):
        img = _cart(pygame, media)
        if img is None:
            continue
        img = _fit(pygame, img, int(w * 0.46), int(h * height))
        s.blit(img, (x, shelf_y - img.get_height()))
        x += img.get_width() + int(6 * scale)
    return s


def small(size: int = SMALL):
    """The small top-right picture: the logo on the dark background."""
    pygame = _setup()
    from cartshelf import logo
    s = pygame.Surface((size, size))
    s.fill(BG)
    mark = _fit(pygame, logo.draw(1.0), int(size * 0.86), int(size * 0.86))
    s.blit(mark, ((size - mark.get_width()) // 2, (size - mark.get_height()) // 2))
    return s


def write(out: Path) -> list:
    pygame = _setup()
    out.mkdir(parents=True, exist_ok=True)
    made = []
    for name, surf in (("wizard-164.bmp", wizard(1)), ("wizard-328.bmp", wizard(2)),
                       ("small-55.bmp", small(SMALL)), ("small-110.bmp", small(SMALL * 2))):
        flat = pygame.Surface(surf.get_size())          # 24-bit, no alpha: what Inno Setup reads
        flat.blit(surf, (0, 0))
        pygame.image.save(flat, str(out / name))
        made.append(out / name)
    import make_windows_demo
    make_windows_demo.icon(out / "cartshelf.ico")
    made.append(out / "cartshelf.ico")
    return made


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "tools"))
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "dist" / "installer-art"
    for p in write(target):
        print(p)
