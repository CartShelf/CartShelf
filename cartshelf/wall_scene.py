"""Scene "wall": a real shelf on a house wall (owner, 2026-11-25).

Painted plaster with window light and a picture rail, a darker panelled lower wall, two iron brackets fixed to the wall, and
a wooden board on them that slides with the games like a real object ("Sliding", the default) or stands still with both ends
in view ("Stationary", Theme > Shelf). One light (a window, upper left, in front) throws soft shadows: the games' on the wall
and on the board's top, the board's on the wall below it. Drawn in code, nothing copied.

Made once per size: the wall with the brackets and their shadow (`wall`; ui.Renderer.background keeps it as "_wall"), one
board strip whose grain repeats without a seam, the board's shadow pieces and its cut ends (`_pieces`). Made once per outline
and rest size: each game's shadow (`_shadow`); a game on its way between the two rest sizes borrows the bigger picture,
stretched. Per frame: a few blits.

Units: handheld units (scale.px) like everything else, so the PC's 1.5x is the same wall, only finer."""
from __future__ import annotations

import random

import pygame

from . import scale
from .scale import px as P
from .scene import _shade, _vgrad

PAINTS = [("cream", "Warm cream"), ("sage", "Sage"), ("blue", "Soft blue"), ("terracotta", "Terracotta")]
COLOURS = {"cream": (226, 212, 184), "sage": (160, 174, 146), "blue": (152, 178, 194), "terracotta": (190, 124, 96)}
# "off" is the stored value of Stationary edgeless (owner 2026-11-28: "call the setting stationary edgeless instead of off"): old theme.json
# files keep working; it draws still_band, the cheap still shelf past both edges
MOTIONS = [("sliding", "Sliding"), ("stationary", "Stationary"), ("off", "Stationary edgeless")]
ROOM = ("room", "3D room")        # the house wall only (room.py, owner 2026-12-21)

FLOOR = 336                       # ui.FLOOR: where the games stand
TOP, EDGE, FRONT = 312, 338, 376  # the board: back of its top face, its front edge, the foot of its front
DADO = 362                        # the lower, darker wall begins here (a rail on it)
LOWER = .40                       # how dark the lower wall's paint is
BRACKETS = (.2, .8)               # where the brackets are, as shares of the screen
IRON = (46, 44, 46)
COVER = 26                        # sliding: the board reaches this far past a bracket
SLOPE = 18                        # the top face is this much shorter at the board's back
END = 18                          # stationary: the ends this far in from the screen's edges
DX, DZ = 22, 34                   # the light: a game's shadow falls DX right and DZ down
DARK, BLUR = 86, 9                # soft shadows (owner: "just do soft", no option)
STEP = .31                        # the board's places: half of NEIGHBOUR (0.62), the neighbours' spacing
_kept: dict = {}
_shadows: dict = {}
_biggest: dict = {}
SHADOWS_KEPT = 160                # pictures at most (a few per shape)


def _a(w, h):
    return pygame.Surface((w, h), pygame.SRCALPHA)


def _speckle(surf, rng, n, amount):
    w, h = surf.get_size()
    lay = _a(w, h)
    for _ in range(n):
        s = P(1)
        lay.fill((255, 255, 255, rng.randint(3, amount)) if rng.random() < .5 else (0, 0, 0, rng.randint(3, amount)),
                 (rng.randrange(w), rng.randrange(h), s, s))
    surf.blit(lay, (0, 0))


def _clouds(w, h, rng, colour, n, alpha, lo, hi):
    """Soft blotches: drawn small, enlarged smoothly."""
    f = 8
    small = _a(max(1, w // f), max(1, h // f))
    for _ in range(n):
        r = P(rng.randint(lo, hi)) // f
        x, y = rng.randrange(small.get_width()), rng.randrange(small.get_height())
        one = _a(2 * r + 2, 2 * r + 2)
        for k in range(6, 0, -1):
            rr = pygame.Rect(0, 0, max(1, int(2 * r * k / 6)), max(1, int(2 * r * k / 6)))
            rr.center = (r, r)
            pygame.draw.ellipse(one, (*colour, alpha), rr)
        small.blit(one, (x - r, y - r))
    return pygame.transform.smoothscale(small, (w, h))


# Big blurs kept on disk between starts (SP perf.log 2026-11-27: an 887 ms stall in blur at start): <data>/cache/blur/<md5>.rsc, keyed by
# the picture's own pixels, the radius, the scale, pygame's version and this file's source, so a kept one is the same pixels by
# construction. Only for layers of BLUR_KEEP_FROM pixels or more (a small one is quicker to blur than to read).
# Only the start-up wall's (owner, 2026-11-28: "Just cache it once"; kept for every view it made 134 files / 49 MB on the SP in an hour,
# with the SD pill each time): the disk is used only until start_done() (the App: START_FRAMES frames drawn, or the first press); then
# the files this start didn't use (the old start-up wall's) go. At most BLUR_MB on disk: older starts' files go first, and a blur
# that would still not fit is not kept.
BLUR_DIR = [None]
BLUR_KEEP_FROM, BLUR_MB = 40_000, 5
START_FRAMES = 30
_SOURCE: list = []
_START = {"open": False, "used": set()}


def keep_blurs_in(folder) -> None:
    """At start (App): where the start-up wall's big blurs are kept; None = not at all. Opens the start-up window."""
    from pathlib import Path
    BLUR_DIR[0] = Path(folder) if folder else None
    _START["open"], _START["used"] = BLUR_DIR[0] is not None, set()


def _ours(p) -> bool:
    return p.suffix == ".rsc" and len(p.stem) == 32 and all(ch in "0123456789abcdef" for ch in p.stem)


def start_done(background: bool = False) -> None:
    """The start-up wall is drawn: no more disk for blurs, and the kept files this start didn't use go (the start-up wall changed;
    only if it used some: a start without a wall, or one drawn from memory, leaves them). Once per start; never raises.
    `background` (the App): the folder is looked through on a thread (SP 4 2026-12-19: the iterdir was in a 240-340 ms frame)."""
    if not _START["open"]:
        return
    _START["open"] = False
    folder, used = BLUR_DIR[0], set(_START["used"])
    if background:
        import threading
        threading.Thread(target=_tidy, args=(folder, used), name="blur-tidy", daemon=True).start()
    else:
        _tidy(folder, used)


def _tidy(folder, used) -> None:
    try:
        if folder is None or not used or not folder.is_dir():   # (no blur this start: no wall, or all from memory) the files stay
            return
        for p in folder.iterdir():
            if _ours(p) and p.name not in used:
                p.unlink()
    except OSError:
        pass


def _source_mark() -> str:
    if not _SOURCE:
        import hashlib
        try:
            with open(__file__, "rb") as f:
                _SOURCE.append(hashlib.md5(f.read()).hexdigest()[:12])
        except OSError:                                 # (no source to read: a frozen build) never kept
            _SOURCE.append("")
    return _SOURCE[0]


def _blur_file(s, r):
    import hashlib
    folder, mark = BLUR_DIR[0], _source_mark()
    w, h = s.get_size()
    if folder is None or not _START["open"] or not mark or w * h < BLUR_KEEP_FROM:
        return None
    key = hashlib.md5(pygame.image.tobytes(s, "RGBA"))
    key.update(f"|{w}x{h}|{r}|{scale.S}|{pygame.version.ver}|{mark}".encode())
    return folder / f"{key.hexdigest()}.rsc"


def blur(s, r):
    """A soft blur of an alpha picture: down, a few soft passes, up (no steps on round shapes). During start-up a big one is kept on disk."""
    path = _blur_file(s, r)
    if path is not None:
        try:
            data = path.read_bytes()
            w, h = s.get_size()
            if len(data) == w * h * 4:
                _START["used"].add(path.name)
                return pygame.image.frombytes(data, (w, h), "RGBA")
        except (OSError, ValueError, pygame.error):
            pass
    out = _blur(s, r)
    if path is not None:
        _keep(path, out)
    return out


def _keep(path, out) -> None:
    """Write one kept blur within BLUR_MB: older starts' files go first (oldest first), this start's stay; one that still doesn't fit
    is not written. Only our own <md5>.rsc files are ever removed. Never raises."""
    from . import safe_fs
    try:
        if not path.parent.parent.is_dir():            # (the data folder is gone: a test's)
            return
        data = pygame.image.tobytes(out, "RGBA")
        cap, used = BLUR_MB * 1024 * 1024, _START["used"]
        path.parent.mkdir(exist_ok=True)
        kept = [(p.stat().st_mtime, p.stat().st_size, p) for p in path.parent.iterdir() if _ours(p) and p.name != path.name]
        total = sum(size for _, size, _ in kept)
        for _, size, old in sorted(kept, key=lambda k: k[0]):
            if total + len(data) <= cap:
                break
            if old.name not in used:
                old.unlink()
                total -= size
        if total + len(data) > cap:
            return
        tmp = path.with_name(path.name + ".part")
        tmp.write_bytes(data)
        safe_fs.replace(tmp, path)
        used.add(path.name)
    except OSError:
        pass


def _blur(s, r):
    w, h = s.get_size()
    k = max(1, r // 2)
    w2, h2 = max(2, w // k), max(2, h // k)
    a = pygame.transform.smoothscale(s, (w2, h2))
    for _ in range(2):
        b = pygame.transform.smoothscale(a, (max(1, w2 // 2), max(1, h2 // 2)))
        a = pygame.transform.smoothscale(b, (w2, h2))
    return pygame.transform.smoothscale(a, (w, h))


# -- the wall (static) ------------------------------------------------------------------------------------------------------

def wall(w: int, h: int, paint: str = "cream", with_brackets: bool = True, seed: int = 4, dy: int = 0, panes: bool = True) -> pygame.Surface:
    """Painted plaster, window light, a picture rail, the darker panelled lower wall; the brackets and their shadow unless
    the real shelf is off there. `panes`: False = no window light thrown on the wall (the 3D room: its window light is a wall item the
    user places, room.py; owner 2026-12-21). `dy`: the shelf's floor that much lower than on the normal canvas (the upright phone's low shelf,
    compact_look): the lower wall and the brackets go with it."""
    colour = COLOURS.get(paint, COLOURS["cream"]) if isinstance(paint, str) else COLOURS["cream"]   # (a hand-edited theme.json)
    rng = random.Random(seed)
    s = pygame.Surface((w, h))
    s.blit(_vgrad(w, h, _shade(colour, .97), _shade(colour, .86)), (0, 0))
    s.blit(_clouds(w, h, rng, (255, 255, 255), 46, 2, 70, 190), (0, 0))
    s.blit(_clouds(w, h, rng, (0, 0, 0), 36, 1, 70, 190), (0, 0))
    _speckle(s, rng, w * h // 150, 7)
    d = _a(w, h)                                                          # the roller's faint strokes
    for _ in range(int(w * h / 5200 / (scale.S ** 2))):
        x, y, n = rng.randrange(w), rng.randrange(h), P(rng.randint(10, 46))
        pygame.draw.line(d, ((255, 255, 255) if rng.random() < .5 else (0, 0, 0)) + (rng.randint(3, 8),), (x, y), (x + rng.randint(-1, 1), y + n), P(1))
    s.blit(d, (0, 0))
    ws = int(w / scale.S)
    big = _a(max(1, w // 4), max(1, h // 4))                              # window light: four panes thrown on the wall, soft
    k = 4 / scale.S
    ox, slant = ws * .60, 46
    for row in range(2 if panes else 0):
        for col in range(2):
            x0, y0 = ox + col * 66 - row * 34, 46 + row * 104
            pts = [(x0, y0), (x0 + 58, y0 + 4), (x0 + 58 - slant * .62, y0 + 96), (x0 - slant * .62, y0 + 92)]
            pygame.draw.polygon(big, (255, 244, 214, 34), [(px / k, py / k) for px, py in pts])
    if panes:
        s.blit(pygame.transform.smoothscale(pygame.transform.smoothscale(big, (max(1, w // 14), max(1, h // 14))), (w, h)), (0, 0))
    rail = P(20)                                                          # picture rail
    s.fill(_shade(colour, .90), (0, rail, w, P(7)))
    s.fill(_shade(colour, 1.06), (0, rail, w, max(1, P(1))))
    s.fill(_shade(colour, .70), (0, rail + P(7), w, max(1, P(1))))
    sh = _a(w, P(12))
    for y in range(P(12)):
        pygame.draw.line(sh, (0, 0, 0, int(34 * (1 - y / P(12)) ** 2)), (0, y), (w, y))
    s.blit(sh, (0, rail + P(8)))
    low = _shade(colour, LOWER)                                           # the lower part: the same paint, dark, panelled
    y0 = min(P(DADO) + dy, h - 1)
    s.blit(_vgrad(w, h - y0, _shade(low, 1.05), _shade(low, .85)), (0, y0))
    pan = _a(w, h - y0)
    _speckle(pan, rng, w * (h - y0) // 220, 6)
    s.blit(pan, (0, y0))
    for x in range(-P(20), w, P(148)):
        r = pygame.Rect(x + P(10), y0 + P(18), P(128), h)
        pygame.draw.rect(s, _shade(low, .72), r, max(1, P(2)))
        pygame.draw.rect(s, _shade(low, 1.22), r.move(P(2), P(2)), max(1, P(1)))
    s.fill(_shade(low, 1.5), (0, y0 - P(2), w, P(2)))
    s.fill(_shade(low, 1.2), (0, y0, w, P(6)))
    s.fill(_shade(low, .6), (0, y0 + P(6), w, max(1, P(1))))
    v = _a(w, h)
    for q in range(40):
        pygame.draw.rect(v, (0, 0, 0, int(70 * (1 - q / 40) ** 2)), (P(q * 4), P(q * 3), w - P(q * 8), h - P(q * 6)), P(4))
    s.blit(v, (0, 0))
    return brackets(s, dy) if with_brackets else s


def brackets(pic, dy: int = 0):
    """The two brackets, fixed to the wall (the board slides over them), and their shadow; `dy` as wall()."""
    w, h = pic.get_size()
    lay = _a(w, h)
    for f in BRACKETS:
        cx = int(w * f)
        pygame.draw.polygon(lay, (0, 0, 0, 255), [(cx, P(FRONT) + dy), (cx + P(12), P(FRONT) + dy), (cx + P(40), P(FRONT + 62) + dy),
                                                  (cx + P(28), P(FRONT + 62) + dy)])
    lay = blur(lay, P(BLUR))
    lay.fill((255, 255, 255, DARK), special_flags=pygame.BLEND_RGBA_MULT)
    pic.blit(lay, (0, 0))
    for f in BRACKETS:
        cx = int(w * f)
        top = P(EDGE) + P(8) + dy
        pygame.draw.polygon(pic, IRON, [(cx - P(6), top), (cx + P(6), top), (cx + P(5), P(FRONT + 38) + dy), (cx - P(5), P(FRONT + 38) + dy)])
        pygame.draw.line(pic, _shade(IRON, 1.9), (cx - P(5), P(FRONT) + dy), (cx - P(4), P(FRONT + 37) + dy), max(1, P(1)))
        for yy in (12, 30):
            pygame.draw.circle(pic, _shade(IRON, 1.7), (cx, P(FRONT + yy) + dy), P(2))
    return pic


# -- the board (pieces static, placed per frame) ----------------------------------------------------------------------------

def _grain_wrap(surf, rng, colour, n, lo, hi):
    """Grain streaks that wrap around: the strip repeats without a seam. Each streak is drawn where it starts and, when it runs past
    the right edge, again one strip to the left (its wrapped end). The copy one strip to the right lands only for a streak starting
    within a line's width of the left edge, so it is drawn only then (SP v5, 2026-12-03: the first frame spent 540 ms here,
    3 draw.line calls a streak; now about 1.3 at 640 px). The same rng calls in the same order and the same lines that land, in the same
    order: the same pixels (tests/test_wall_scene.GrainTests compares them with the three-copy way)."""
    w, h = surf.get_size()
    lay = _a(w, h)
    lw = max(1, P(1))
    for _ in range(n):
        x, y, ln = rng.randrange(0, w), rng.randrange(h), P(rng.randint(lo, hi))
        c = _shade(colour, rng.uniform(.62, .86) if rng.random() < .65 else rng.uniform(1.1, 1.28))
        a, dy = rng.randint(30, 80), rng.randint(-1, 1)
        for ox in (0, w, -w):
            if ox > 0 and x >= lw or ox < 0 and x + ln + lw <= w:      # wholly off the strip (a line's width to spare): nothing
                continue
            pygame.draw.line(lay, (*c, a), (x + ox, y), (x + ox + ln, y + dy), lw)
    surf.blit(lay, (0, 0))


def _pieces(w: int, wood) -> dict:
    key = (w, tuple(wood), scale.S)
    got = _kept.get(key)
    if got is not None:
        return got
    rng = random.Random(9)
    th, fh = P(EDGE) - P(TOP), P(FRONT) - P(EDGE)
    strip = pygame.Surface((w, th + fh))
    top = _a(w, th)
    top.blit(_vgrad(w, th, _shade(wood, .98), _shade(wood, 1.28)), (0, 0))
    _grain_wrap(top, rng, wood, int(90 * w / P(720)), 60, 340)
    strip.blit(top, (0, 0))
    front = _a(w, fh)
    front.blit(_vgrad(w, fh, _shade(wood, .80), _shade(wood, .56)), (0, 0))
    _grain_wrap(front, rng, _shade(wood, .7), int(130 * w / P(720)), 60, 360)
    strip.blit(front, (0, th))
    strip.fill(_shade(wood, 1.08), (0, th, w, max(1, P(2))))              # the lit front edge, the lower lip
    strip.fill(_shade(wood, .34), (0, th + fh - P(2), w, P(2)))
    cut = _a(P(9), fh)                                                    # the cut end: lighter, with its rings
    cut.blit(_vgrad(P(9), fh, _shade(wood, 1.02), _shade(wood, .7)), (0, 0))
    for q in range(3):
        pygame.draw.arc(cut, _shade(wood, .5), (-P(8) + q * P(3), P(2), P(14), fh - P(4)), -1.2, 1.2, max(1, P(1)))
    sw, sh, reach = P(240), P(80), P(26)                                  # its shadow: two soft ends, one column for the middle
    lay = _a(sw, sh)
    pygame.draw.polygon(lay, (0, 0, 0, 255), [(P(60), 0), (sw + P(90), 0), (sw + P(90), P(46)), (P(60) + reach, P(46))])
    left = blur(lay, P(BLUR + 2))
    lay = _a(sw, sh)
    pygame.draw.polygon(lay, (0, 0, 0, 255), [(-P(90), 0), (sw - P(60), 0), (sw - P(60) + reach, P(46)), (-P(90), P(46))])
    right = blur(lay, P(BLUR + 2))
    for s in (left, right):
        s.fill((255, 255, 255, DARK), special_flags=pygame.BLEND_RGBA_MULT)
    column = left.subsurface((sw - P(40), 0, 1, sh)).copy()
    conv = (lambda s: s.convert_alpha()) if pygame.display.get_surface() else (lambda s: s)
    got = _kept[key] = dict(strip=strip.convert() if pygame.display.get_surface() else strip, cut=conv(cut),
                            cut_r=conv(pygame.transform.flip(cut, True, False)), left=conv(left), right=conv(right),
                            mid=conv(pygame.transform.scale(column, (w, sh))), th=th, fh=fh, sw=sw)
    if len(_kept) > 4:                                                    # a theme or size change: the old ones go
        for old in list(_kept)[:-4]:
            del _kept[old]
    return got


def _bracket_layer(w: int, h: int) -> tuple:
    """(picture, top): the two brackets and their shadow on a see-through strip, made once per size. Drawn with the board, never
    baked into the background: a menu, a page or an editor over that background shows no brackets without a board (owner 2026-11-26)."""
    key = ("brackets", w, h, scale.S)
    got = _kept.get(key)
    if got is None:
        top, bottom = P(EDGE), min(h, P(FRONT + 62) + P(BLUR * 4))
        full = _a(w, h)
        brackets(full)
        strip = full.subsurface((0, top, w, max(1, bottom - top))).copy()
        got = _kept[key] = (strip.convert_alpha() if pygame.display.get_surface() else strip, top)
    return got


def board(c, back, wood, left, right, off, dy: int = 0) -> None:
    """The board from x `left` to `right` (None: past that side of the screen), its grain moved by `off`, over the two brackets.
    `back`: the static background (the corners of the top face's slanting ends show it again); `dy`: as wall()."""
    pic, top = _bracket_layer(c.get_width(), c.get_height())
    c.blit(pic, (0, top + dy))
    W = c.get_width()
    p = _pieces(W, wood)
    y0, yf = P(TOP) + dy, P(FRONT) - P(6) + dy
    l = -P(400) if left is None else int(left)
    r = W + P(400) if right is None else int(right)
    old = c.get_clip()
    a = max(0, l - P(60) + p["sw"]) if left is not None else 0            # the shadow on the wall below
    b = min(W, r + P(60) - p["sw"]) if right is not None else W
    if b > a:
        c.set_clip(pygame.Rect(a, yf, b - a, P(80)).clip(old))
        c.blit(p["mid"], (0, yf))
        c.set_clip(old)
    if left is not None:
        c.blit(p["left"], (l - P(60), yf))
    if right is not None:
        c.blit(p["right"], (r + P(60) - p["sw"], yf))
    ox = int(off) % W
    c.set_clip(pygame.Rect(max(0, l), y0, max(0, min(W, r) - max(0, l)), p["th"] + p["fh"]).clip(old))
    c.blit(p["strip"], (ox - W, y0))
    c.blit(p["strip"], (ox, y0))
    c.set_clip(old)
    for x, left_side in ((l, True), (r, False)):
        if left_side and left is None or not left_side and right is None or not -P(60) < x < W + P(60):
            continue
        c.blit(p["cut"] if left_side else p["cut_r"], (x if left_side else x - P(9), y0 + p["th"]))
        s, th = P(SLOPE), p["th"]                                         # the top face's slanting end
        box = pygame.Rect(x if left_side else x - s, y0, s, th)
        vis = box.clip(back.get_rect())
        if vis.w and vis.h:
            patch = _a(vis.w, vis.h)
            patch.blit(back, (0, 0), vis)
            m = _a(s, th)
            pygame.draw.polygon(m, (255, 255, 255, 255), [(0, 0), (s, 0), (0, th)] if left_side else [(0, 0), (s, 0), (s, th)])
            patch.blit(m.subsurface(vis.move(-box.x, -box.y)), (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            c.blit(patch, vis.topleft)


_bands: dict = {}


def still_band(back, wood, dy: int = 0) -> tuple:
    """Real shelf "Stationary edgeless" (stored "off") on the house wall or a desk (owner 2026-11-28): the stationary shelf's look, running
    past both screen edges, no ends, never
    moving. (picture, y): the background's band with the brackets, the board and its shadow composited in, made once per wall / wood /
    floor and opaque, so a frame costs one plain blit, like the old plank. Not part of the background picture: a page over the scene
    still shows no shelf and no brackets."""
    w, h = back.get_size()
    key = (id(back), w, h, tuple(wood), dy, scale.S)
    got = _bands.get(key)
    if got is None:
        pic, top = _bracket_layer(w, h)
        y0 = max(0, P(TOP) + dy - P(2))
        y1 = min(h, max(top + dy + pic.get_height(), P(FRONT) - P(6) + dy + P(80)))
        whole = back.copy()
        board(whole, back, wood, None, None, 0, dy=dy)
        band = whole.subsurface((0, y0, w, max(1, y1 - y0))).copy()
        got = (band.convert() if pygame.display.get_surface() else band, y0)
        _bands.clear()                                                    # one at a time: a new wall, wood or floor replaces it
        _bands[key] = got
    return got


def margin(screen_w: float, outer_w: float) -> float:
    """How far the sliding board reaches past the first / last game's edge: far enough that both brackets stay under it."""
    return max(P(46), screen_w / 2 - outer_w / 2 - BRACKETS[0] * screen_w + P(COVER))


class Places:
    """Where each game sits on the sliding board: the neighbours' spacing (half of each one's NEIGHBOUR width plus a gap),
    added up once per shelf. The board moves with the place under the middle of the screen."""

    def __init__(self, n: int, width):
        self.n = n
        self.at = [0.0]
        for i in range(1, n):
            self.at.append(self.at[-1] + (width(i - 1) + width(i)) * STEP + P(14))
        self.first, self.last = width(0), width(n - 1)

    def ends(self, screen_w: float, middle: float, cam: float):
        """(left, right, grain offset) with the game at `cam` under `middle`."""
        k = max(0, min(self.n - 1, int(cam)))
        f = min(1.0, max(0.0, cam - k))
        here = self.at[k] * (1 - f) + self.at[min(k + 1, self.n - 1)] * f
        off = middle - here
        left = off - self.first / 2 - margin(screen_w, self.first)
        right = off + self.at[-1] + self.last / 2 + margin(screen_w, self.last)
        return left, right, off


def draw_board(c, back, wood, places, middle: float, cam: float, stationary: bool) -> None:
    W = c.get_width()
    if stationary:
        board(c, back, wood, P(END), W - P(END), 0)
        return
    left, right, off = places.ends(W, middle, cam)
    board(c, back, wood, left if left > -P(300) else None, right if right < W + P(300) else None, off)


# -- shadows of the games (one light: upper left, in front) ---------------------------------------------------------------

def _shadow(surf, key, tint=None):
    """(wall shadow, its pad, foot shadow, its pad) of one outline at one size."""
    k = (key, surf.get_size(), tint, scale.S)
    got = _shadows.get(k)
    if got is not None:
        return got
    colour = (14, 10, 8) if tint is None else tuple(int(v * .42) for v in tint)
    a = DARK if tint is None else int(DARK * .62)                         # a clear shell lets light through
    w, h = surf.get_size()
    pad = P(BLUR * 4)
    flat = _a(w, h)
    pygame.mask.from_surface(surf, 40).to_surface(flat, setcolor=(*colour, 255), unsetcolor=(*colour, 0))
    on_wall = pygame.Surface((w + 2 * pad, h + 2 * pad), pygame.SRCALPHA)
    on_wall.fill((*colour, 0))
    on_wall.blit(flat, (pad, pad))
    on_wall = blur(on_wall, P(BLUR))
    on_wall.fill((255, 255, 255, a), special_flags=pygame.BLEND_RGBA_MULT)
    rows, dx = P(FLOOR - TOP), P(DX)                                      # the lowest DZ units fall on the board's top, sheared
    cut = max(1, P(DZ))
    strip = pygame.transform.scale(flat.subsurface((0, max(0, h - cut), w, min(cut, h))), (w, rows))
    fp = P(3)
    foot = pygame.Surface((w + dx + 2 * fp, rows + fp), pygame.SRCALPHA)
    foot.fill((*colour, 0))
    for y in range(rows):                                                 # rows - 1: the game's own foot; 0: the wall's
        foot.blit(strip, (fp + int(dx * (1 - y / rows)), y), pygame.Rect(0, y, w, 1))
    foot = blur(foot, max(1, P(2)))
    foot.fill((255, 255, 255, min(255, int(a * 1.15))), special_flags=pygame.BLEND_RGBA_MULT)
    if pygame.display.get_surface():
        on_wall, foot = on_wall.convert_alpha(), foot.convert_alpha()
    got = _shadows[k] = (on_wall, pad, foot, fp)
    if len(_shadows) > SHADOWS_KEPT:
        for old in list(_shadows)[:len(_shadows) - SHADOWS_KEPT]:
            del _shadows[old]
    return got


def shadow(c, surf, key, x: float, lift: float, tint=None, alpha: float = 1.0, rest=(), dy: int = 0) -> None:
    """A game's shadow. `x`: its middle; `lift`: how far its foot is above the board (real px); `rest`: the heights it rests
    at (between them it borrows the bigger one's picture, stretched: no new picture per frame while the shelf moves)."""
    w, h = surf.get_size()
    pics = None
    if rest and not any(abs(h - q) <= 4 for q in rest):
        big = _biggest.get((key, tint))
        if big is not None:
            (W_, pd, F, f0), bw = big
            kx = w / bw
            pics = (pygame.transform.scale(W_, (max(1, int(W_.get_width() * kx)), max(1, int(W_.get_height() * kx)))), int(pd * kx),
                    pygame.transform.scale(F, (max(1, int(F.get_width() * kx)), F.get_height())), int(f0 * kx))
    if pics is None:
        pics = _shadow(surf, key, tint)
        if (key, tint) not in _biggest or _biggest[(key, tint)][1] < w:
            _biggest[(key, tint)] = (pics, w)
    on_wall, pad, foot, fp = pics
    if alpha < .999:
        on_wall, foot = on_wall.copy(), foot.copy()
        on_wall.set_alpha(int(255 * alpha))
        foot.set_alpha(int(255 * alpha))
    clip = c.get_clip()
    c.set_clip(pygame.Rect(0, 0, c.get_width(), P(TOP) + dy).clip(clip))  # the wall ends at the board's back edge
    c.blit(on_wall, (x - w / 2 + P(DX) - pad, P(TOP) + dy - lift + P(DZ) - h - pad))
    c.set_clip(clip)
    k = max(0.0, min(1.0, 1 - lift / P(DZ + 4))) if lift > -P(3) else 0.0  # on the board's top only while it nearly stands on it
    if k > 0.02:
        if k < 1:
            foot = foot.copy()
            foot.fill((255, 255, 255, int(255 * k)), special_flags=pygame.BLEND_RGBA_MULT)
        c.blit(foot, (x - w / 2 - fp, P(TOP) + dy))


def forget() -> None:
    """A theme change: shadow pictures and board pieces are made again when needed."""
    from . import room
    room.forget()
    _kept.clear()
    _shadows.clear()
    _biggest.clear()
    _bands.clear()


# -- in the program: a shelf of games (shelf_fx.draw_media), the Systems page (ui.Renderer._carousel) -----------------------

def _places(r, shelf, zoom, real) -> Places:
    """The board's places for this shelf, worked out once (a new sort, a new size or a game less: again)."""
    games = shelf.games
    key = (shelf.id, id(games), len(games), zoom, real, r.w, scale.S)
    got = getattr(r, "_wall_places", None)
    if got is None or got[0] != key:
        from .shelf_fx import _WidthSpacing
        got = r._wall_places = (key, Places(len(games), _WidthSpacing(games, 0, zoom, real).width))
    return got[1]


def _stationary(r, app, shelf, order, zoom, real, focused) -> None:
    """Stationary: a game shows only where it fits between the ends at its resting place (blended while the shelf moves
    from one place to the next), and never past an end meanwhile."""
    from .shelf_fx import _WidthSpacing
    from .ui import NEIGHBOUR
    W = r.w
    lo, hi = P(END) + P(6), W - P(END) - P(6)
    sp = _WidthSpacing(shelf.games, app.cam, zoom, real)
    pair = (sp.k, min(sp.k + 1, sp.n - 1))
    for _, g, kind, st in order:
        if st is focused or "i" not in st:                                # a game going into the slot: as always
            continue
        i = st["i"]
        fits = [1.0 if abs(sp.rest(k, i)) + sp.width(i) * (1.0 if i == k else NEIGHBOUR) / 2 <= W / 2 - P(24) + 1 else 0.0 for k in pair]
        st["alpha"] *= fits[0] * (1 - sp.f) + fits[1] * sp.f
        ww = r.art.get(g, st["h"] * st["zoom"], dim=st["dim"], real=st.get("real", False)).get_width()
        if st["x"] - ww / 2 < lo:
            st["x"] = lo + ww / 2
        elif st["x"] + ww / 2 > hi:
            st["x"] = hi - ww / 2


def motion_of(r) -> str:
    """The real shelf as drawn now: "sliding" acts as "stationary" while CartShelf's one Animations setting is Off (owner
    2026-12-02: "one global setting to turn them all off"); else the theme's own choice."""
    got = r.theme.real_shelf()
    cfg = getattr(r, "cfg", None)
    return "stationary" if got == "sliding" and cfg is not None and getattr(cfg, "animations", True) is False else got


def games(r, c, app, shelf, order, middle, zoom, real, floor, focused=None) -> None:
    """The board under the games (sliding: it moves with app.cam), then each game's shadow."""
    from . import shells
    still = motion_of(r) == "stationary"
    draw_board(c, r.background(shelf), r.theme.wood(), None if still else _places(r, shelf, zoom, real), middle, app.cam, still)
    if still:
        _stationary(r, app, shelf, order, zoom, real, focused)
    for _, g, kind, st in order:
        if st["alpha"] <= .01:
            continue
        h = st["h"] * st["zoom"]
        surf = r.art.get(g, h, dim=st["dim"], real=st.get("real", False))
        lift = st["lift"] if "cy" not in st else floor - (st["cy"] + h / 2)
        if lift < -P(120):
            continue
        colour, finish = shells.resolve(r.theme, g)
        tint = shells.parse_hex(colour) if finish == "clear" and str(colour).startswith("#") else None
        m = g.system.media
        real_ = st.get("real", False)
        w, h_ = surf.get_size()                                         # one shadow per shape: shells share, a photo cart its own
        shadow(c, surf, (m, tint is not None, round(100 * w / max(1, h_))), st["x"], lift, tint, st["alpha"],
               rest=[r.art.rest_size(m, d, real_) for d in (False, True)])


def carousel(r, c, n, cam, middle, step, get, items, key=None) -> list:
    """The Systems page: the board (sliding: one step per console, the neighbours' spacing), then each console's shadow.
    Returns the consoles to draw (stationary: only whole ones between the ends)."""
    from .ui import NEIGHBOUR
    from .scale import pxf
    W = c.get_width()
    if motion_of(r) == "stationary":
        board(c, r.background(None), r.theme.wood(), P(END), W - P(END), 0)
        items = [q for q in items if q[1] - q[2].get_width() / 2 >= P(END + 6) and q[1] + q[2].get_width() / 2 <= W - P(END + 6)]
    else:
        first = get(0, NEIGHBOUR, True).get_width() / NEIGHBOUR
        last = get(n - 1, NEIGHBOUR, True).get_width() / NEIGHBOUR
        off = middle - cam * step
        left, right = off - first / 2 - margin(W, first), off + (n - 1) * step + last / 2 + margin(W, last)
        board(c, r.background(None), r.theme.wood(), left if left > -P(300) else None, right if right < W + P(300) else None, off)
    for ad, x, surf, lift, i in items:
        rest = (get(i, 1.0, False).get_height(), get(i, NEIGHBOUR, True).get_height())
        shadow(c, surf, ("console", key(i) if key else i), x, pxf(lift), rest=rest)
    return items
