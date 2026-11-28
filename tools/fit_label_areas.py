"""Make each cart picture's label area the shape of the real labels (2026-11-20).

    python tools/fit_label_areas.py SRC_FOLDER [DEST_FOLDER]

The AI-made carts (assets/carts) came with blank label areas of roughly the right size
but not the right shape, so real label scans showed with strips of blank paper around
them (owner's screenshots). For each system in REAL (median width / height of the
owner's Skraper label scans) this keeps the largest label of that shape inside the blank
area, centred, and paints the rest of the blank area in the cart's own colour (sampled
just outside the label), with a thin shadow line so the label reads as stuck on.
carts.json gets the new label areas. SRC is read, DEST (default assets/carts) written,
so it can be re-run from the untouched pictures.

Also clears a light floor shadow left under carts listed in SHADOW (their plastic is
darker than the shadow).
"""
import json
import shutil
import sys
from collections import deque
from pathlib import Path

import pygame

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from imaging import tidy_edges  # noqa: E402
REAL = {"nes": 0.61, "snes": 2.34, "n64": 0.87, "nds": 0.9, "gb": 1.14, "gbc": 1.14,
        "gba": 1.94, "md": 1.2, "sms": 1.3}
SHADOW = {"gbc", "gb", "nes", "n64", "pico8", "md"}
# the whole cart's width / height, from the owner's Skraper photos of real carts (median);
# a picture more than 3% off is resized to it (Firefly only roughly follows proportions)
SHADOW_LUM = {"gbc": 165}   # see-through plastic reads light: set by hand
REAL_CART = {"nes": 0.89, "snes": 1.56, "n64": 1.56, "nds": 0.92, "gb": 0.88, "gbc": 0.87,
             "gba": 1.70, "md": 1.49, "sms": 1.35}


def circle_cut(img):
    """A disc: an anti-aliased circle as wide as the picture, from the top (drops any floor
    shadow below it, 2026-11-20: the owner saw a light wedge under the discs)."""
    w, h = img.get_size()
    d = w
    big = pygame.Surface((w * 4, d * 4), pygame.SRCALPHA)
    pygame.draw.ellipse(big, (255, 255, 255, 255), (2, 2, w * 4 - 4, d * 4 - 4))
    mask = pygame.transform.smoothscale(big, (w, d))
    out = pygame.Surface((w, d), pygame.SRCALPHA)
    out.blit(img, (0, 0))
    out.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    return out


def lum(c) -> float:
    return 0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2]


def ring_colour(img, rect, gap=4, width=8):
    """Median colour of the plastic just outside rect."""
    w, h = img.get_size()
    out = rect.inflate(2 * (gap + width), 2 * (gap + width))
    inner = rect.inflate(2 * gap, 2 * gap)
    px = []
    for y in range(max(0, out.top), min(h, out.bottom), 2):
        for x in range(max(0, out.left), min(w, out.right), 2):
            if not inner.collidepoint(x, y):
                c = img.get_at((x, y))
                if c.a > 230:
                    px.append(c)
    if not px:
        return (128, 128, 128)
    return tuple(sorted(p[i] for p in px)[len(px) // 2] for i in range(3))


def fits(img, rect, margin: float = 0.04) -> bool:
    """rect lies on the cart, keeping a small margin from its outline."""
    w, h = img.get_size()
    m = round(min(w, h) * margin)
    r = rect.inflate(2 * m, 2 * m)
    if r.left < 0 or r.top < 0 or r.right > w or r.bottom > h:
        return False
    pts = [(x, y) for x in range(r.left, r.right, max(1, r.w // 12)) for y in (r.top, r.bottom - 1)]
    pts += [(x, y) for y in range(r.top, r.bottom, max(1, r.h // 12)) for x in (r.left, r.right - 1)]
    return all(img.get_at(p).a > 200 for p in pts)


def clear_bottom_whites(img, body: float, band: float = 0.08) -> int:
    """Whitish pixels in the bottom `band` that are clearly lighter than the cart's own
    plastic: what's left of a floor shadow (2026-11-20, owner saw white bits)."""
    w, h = img.get_size()
    limit = min(245, body + 30)
    n = 0
    for y in range(int(h * (1 - band)), h):
        for x in range(w):
            c = img.get_at((x, y))
            if c.a and lum(c) > limit and max(c[:3]) - min(c[:3]) < 35:
                img.set_at((x, y), (c.r, c.g, c.b, 0))
                n += 1
    return n


def body_lum(img) -> float:
    """Median brightness of the cart's own plastic (the middle band, no shadow there)."""
    w, h = img.get_size()
    vals = [lum(img.get_at((x, y))) for y in range(int(h * 0.3), int(h * 0.7), 3)
            for x in range(0, w, 3) if img.get_at((x, y)).a > 230]
    return sorted(vals)[len(vals) // 2] if vals else 128


def clear_sides(img) -> int:
    """A floor shadow wider than the cart: everything left or right of the cart's own
    width (measured across its middle, where there is no shadow) goes."""
    w, h = img.get_size()
    xs = [x for y in range(int(h * 0.25), int(h * 0.75), 2) for x in range(w) if img.get_at((x, y)).a > 128]
    if not xs:
        return 0
    lo, hi = min(xs) - 2, max(xs) + 2
    n = 0
    for y in range(h):
        for x in list(range(0, max(0, lo))) + list(range(min(w, hi + 1), w)):
            c = img.get_at((x, y))
            if c.a:
                img.set_at((x, y), (c.r, c.g, c.b, 0))
                n += 1
    return n


def clear_floor_shadow(img, min_lum: float = 175):
    """Light, greyish pixels in the bottom fifth that touch the clear outside go."""
    w, h = img.get_size()
    top = int(h * 0.8)
    seen = set()
    q = deque((x, y) for y in range(top, h) for x in (0, w - 1)) + deque((x, h - 1) for x in range(w))
    n = 0
    while q:
        x, y = q.popleft()
        if (x, y) in seen or not (0 <= x < w and top <= y < h):
            continue
        seen.add((x, y))
        c = img.get_at((x, y))
        light = c.a and lum(c) > min_lum and max(c[:3]) - min(c[:3]) < 40
        if c.a < 40 or light:
            if light:
                img.set_at((x, y), (c.r, c.g, c.b, 0))
                n += 1
            q.extend(((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)))
    return n


def main() -> int:
    # --clean: the pictures were cut out by Adobe Firefly's own "Remove background"
    # (2026-11-20): no shadows or fringes to clear, so none of that clean-up runs
    clean = "--clean" in sys.argv
    args = [a for a in sys.argv[1:] if a != "--clean"]
    src = Path(args[0])
    dest = Path(args[1]) if len(args) > 1 else ROOT / "assets" / "carts"
    pygame.display.init()
    pygame.display.set_mode((1, 1))
    spec = json.loads((src / "carts.json").read_text())
    dest.mkdir(parents=True, exist_ok=True)
    for shape, v in spec.items():
        path = src / f"{shape}.png"
        if shape == "disc":
            img = tidy_edges(circle_cut(pygame.image.load(str(path)).convert_alpha()), erode=0)
            pygame.image.save(img, str(dest / path.name))
            print("disc   cut to a clean circle")
            continue
        if shape not in REAL and shape not in SHADOW:
            img = pygame.image.load(str(path)).convert_alpha()
            W, H = img.get_size()
            if not clean:
                clear_bottom_whites(img, body_lum(img))
            img = tidy_edges(img, erode=0 if clean else 2)
            box = img.get_bounding_rect(min_alpha=20)
            if box.size != img.get_size() and v.get("mode") == "rect":
                fx, fy, fw, fh = v["label"]
                v["label"] = [round((fx * W - box.x) / box.w, 4), round((fy * H - box.y) / box.h, 4),
                              round(fw * W / box.w, 4), round(fh * H / box.h, 4)]
                img = img.subsurface(box).copy()
            pygame.image.save(img, str(dest / path.name))
            print(f"{shape:6} edges tidied")
            continue
        img = pygame.image.load(str(path)).convert_alpha()
        W, H = img.get_size()
        note = []
        if not clean and (shape in REAL_CART or shape in SHADOW):
            # lighter than the cart's own plastic (pale carts keep their body)
            shadow_lum = SHADOW_LUM.get(shape, max(150, body_lum(img) + 14))
            n = clear_sides(img) + clear_floor_shadow(img, shadow_lum)
            if n:
                note.append(f"{n} shadow pixels cleared")
                box = img.get_bounding_rect(min_alpha=20)
                fx, fy, fw, fh = v["label"]
                v["label"] = [(fx * W - box.x) / box.w, (fy * H - box.y) / box.h, fw * W / box.w, fh * H / box.h]
                img = img.subsurface(box).copy()
                W, H = img.get_size()
        if shape in REAL_CART and abs((W / H) / REAL_CART[shape] - 1) > 0.03:
            nw = round(H * REAL_CART[shape])          # label fractions stay the same
            note.append(f"cart {W / H:.2f} -> {REAL_CART[shape]}")
            img = pygame.transform.smoothscale(img, (nw, H))
            W, H = img.get_size()
        if shape in REAL and v.get("mode") == "rect":
            fx, fy, fw, fh = v["label"]
            area = pygame.Rect(round(fx * W), round(fy * H), round(fw * W), round(fh * H))
            want = REAL[shape]
            have = area.w / area.h
            if abs(have / want - 1) > 0.05:
                # 2026-11-20 (owner: labels came out small): grow the label to the right
                # shape over the cart's plastic as far as the cart allows, and only then
                # shrink it; real labels on these carts are big
                if have > want:            # too wide: taller (grow) ... narrower (shrink)
                    grow = (area.w, round(area.w / want))
                    shrink = (round(area.h * want), area.h)
                else:                      # too tall: wider (grow) ... shorter (shrink)
                    grow = (round(area.h * want), area.h)
                    shrink = (area.w, round(area.w / want))
                label = None
                for t in [i / 10 for i in range(11)]:     # from full growth down to shrink
                    lw = round(grow[0] + (shrink[0] - grow[0]) * t)
                    lh = round(lw / want)
                    cand = pygame.Rect(0, 0, lw, lh)
                    cand.center = area.center
                    if fits(img, cand):
                        label = cand
                        break
                if label is None:
                    label = pygame.Rect(0, 0, *shrink)
                    label.center = area.center
                body = ring_colour(img, area)
                # the blank area outside the label becomes plastic; the label edge a
                # soft shadow so it reads as stuck on
                inner = label.clip(area)
                for r in ((area.left, area.top, area.w, inner.top - area.top),
                          (area.left, inner.bottom, area.w, area.bottom - inner.bottom),
                          (area.left, inner.top, inner.left - area.left, inner.h),
                          (inner.right, inner.top, area.right - inner.right, inner.h)):
                    if r[2] > 0 and r[3] > 0:
                        img.fill((*body, 255), r)
                edge = tuple(max(0, int(c * 0.72)) for c in body)
                pygame.draw.rect(img, (*edge, 255), label.inflate(2, 2), 1)
                v["label"] = [round(label.x / W, 4), round(label.y / H, 4),
                              round(label.w / W, 4), round(label.h / H, 4)]
                note.append(f"label {have:.2f} -> {label.w / label.h:.2f} (real {want})")
        if not clean:
            clear_bottom_whites(img, body_lum(img))
        img = tidy_edges(img, erode=0 if clean else 2)
        box = img.get_bounding_rect(min_alpha=20)      # no empty rows: carts sit on the shelf
        if box.size != img.get_size():
            fx, fy, fw, fh = v["label"]
            v["label"] = [round((fx * W - box.x) / box.w, 4), round((fy * H - box.y) / box.h, 4),
                          round(fw * W / box.w, 4), round(fh * H / box.h, 4)]
            img = img.subsurface(box).copy()
        pygame.image.save(img, str(dest / path.name))
        print(f"{shape:6} {', '.join(note) or 'unchanged'}, edges tidied")
    (dest / "carts.json").write_text(json.dumps(spec, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
