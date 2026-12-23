"""Guard for public media (README GIFs, screenshots): nothing on screen may carry brand art
(2026-11-22, owner via the manager: the first README GIFs showed "SUPER NINTENDO", "GENESIS",
"GAME BOY ADVANCE" on the shells).

Owner rule for carts and discs since 2026-12-22: words only where the real one has them, the real words, in our own
type (assets/shells/<media>.logo.json); everything else is blank plastic. Console icons keep the 2026-11-22 rule: ONE
icon set for every build, CartShelf wording only (the renderer never draws a spec line that holds a brand word,
render.BRANDS). What can still leak is a STALE picture: one exported before those rules, or edited by hand. check(...) therefore re-renders every spec-made cart
(assets/shells/*.json -> assets/carts/<media>.png) and console icon (assets/console_shells ->
assets/consoles_drawn/<system id>.png) in memory and refuses any file that no longer matches its spec;
it also refuses other picture folders, the owner's own console photos and Skraper whole-cart photos.
No side effects on import (safe for tests).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CARTS = ROOT / "assets" / "carts"
SHELLS = ROOT / "assets" / "shells"
CONSOLES = ROOT / "assets" / "consoles_drawn"
MAX_DIFF = 1.0          # mean difference per channel (0-255) a re-export may differ by (push_check's < 1/255)


def _studio():
    tools = str(ROOT / "tools")
    if tools not in sys.path:
        sys.path.insert(0, tools)
    import pygame
    pygame.init()
    from shellstudio import consoles, render
    return render, consoles


def spec_media() -> dict:
    """media -> spec path, for every Shell Studio cart spec."""
    out = {}
    for path in sorted(SHELLS.glob("*.json")):
        if path.name.endswith(".logo.json"):         # the real cart's words (lit.logo_wording), not a spec
            continue
        spec = json.loads(path.read_text(encoding="utf-8"))
        out[spec.get("media") or path.stem] = path
    return out


def _diff(png: Path, fresh) -> float | None:
    """Mean RGBA difference between a picture file and a fresh render (None = size differs)."""
    import pygame
    have = pygame.image.load(str(png))
    if have.get_size() != fresh.get_size():
        return None
    a = pygame.image.tobytes(have, "RGBA")
    b = pygame.image.tobytes(fresh, "RGBA")
    return sum(abs(x - y) for x, y in zip(a, b)) / max(1, len(a))


def stale(carts_dir=CARTS, consoles_dir=CONSOLES, only_carts=None, only_consoles=None) -> list:
    """Spec-made pictures that don't match their spec any more (so may still carry old wording)."""
    render, consoles = _studio()
    problems = []
    for media, path in spec_media().items():
        if only_carts is not None and media not in only_carts:
            continue
        png = Path(carts_dir) / f"{media}.png"
        if not png.is_file():
            problems.append(f"{png.name}: missing")
            continue
        if media in ("disc", "dvd", "gcdisc") and (Path(carts_dir) / f"{media}.over.png").is_file():
            from shellstudio import lit_disc           # a lit disc (0.9.17): made by lit_disc.py
            fresh = lit_disc.face(media)
        elif (Path(carts_dir) / f"{media}.over.png").is_file():   # a lit cart (3D look, 2026-12-19): made by lit.py
            from shellstudio import lit
            fresh = lit.Cart3D(render.load(path), None).face()
        else:
            fresh = render.render(render.load(path))
        d = _diff(png, fresh)
        if d is None or d > MAX_DIFF:
            problems.append(f"carts/{png.name}: doesn't match its spec {path.name} (re-export it)")
    for sid in consoles.CONSOLE_IDS:
        if only_consoles is not None and sid not in only_consoles:
            continue
        png = Path(consoles_dir) / f"{sid}.png"
        if not png.is_file():
            continue                                  # a system without an icon is drawn in code
        d = _diff(png, consoles.render_console(sid))
        if d is None or d > MAX_DIFF:
            problems.append(f"consoles_drawn/{png.name}: doesn't match its spec (re-export it)")
    return problems


def check(cart_dirs, console_dirs, cfg, carts_dir=CARTS, consoles_dir=CONSOLES,
          only_carts=None, only_consoles=None) -> list:
    """Why this setup could show brand art (empty = safe for public media)."""
    problems = []
    if [Path(d) for d in cart_dirs] != [Path(carts_dir)]:
        problems.append(f"cart pictures must come only from {carts_dir}")
    if [Path(d) for d in console_dirs] != [Path(consoles_dir)]:
        problems.append(f"console pictures must come only from {consoles_dir}")
    if getattr(cfg, "console_art", None) != "cartshelf":
        problems.append("console_art must be 'cartshelf' (not the owner's own console photos)")
    if getattr(cfg, "cart_art", None) != "cartshelf":
        problems.append("cart_art must be 'cartshelf' (whole-cart photos show the real logos)")
    return problems + stale(carts_dir, consoles_dir, only_carts, only_consoles)
