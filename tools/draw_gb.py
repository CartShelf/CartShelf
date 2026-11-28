"""Draw a Game Boy cartridge shell in code (2026-11-22, owner: "can you have our own shell drawn as an
example? I hate all of the Adobe AI art"). The owner chose look "real" (C), drawn from measurements of
their own cart photo; `--assets` writes it as the app's Game Boy cart. No logos, no text, nothing traced.

Real DMG cart: 57 x 65 mm (w x h). Top-right corner cut off, a band at the top with moulded grip
lines, the label recess below it (label ~46 x 40 mm, ratio ~1.14, sitting ~4 mm above the bottom).
Two looks:
  "moulded" - grey plastic with a soft bevel (light top-left, dark bottom-right) and a sunken recess
  "flat"    - flat grey, a darker outline, flat recess, plain lines (cleaner, like the HuCard/UMD)

    python tools/draw_gb.py OUT_DIR [moulded|flat|real ...]   (previews)
    python tools/draw_gb.py --assets                         (the app's gb.png + carts.json: look "real")
Writes OUT_DIR/gb_<look>.png and prints the label rect fractions.
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame

MM = 8                                   # px per mm (456 x 520, the size of today's carts)
W, H = 57 * MM, 65 * MM
S = 2                                    # drawn at 2x, then smoothed
CUT = 7 * MM                             # the top-right corner cut
LABEL = pygame.Rect(round(5.5 * MM), 21 * MM, 46 * MM, round(40.3 * MM))   # 46 x 40.3 mm = 1.14
GREY = (172, 172, 176)


def _shade(c, k):
    return tuple(max(0, min(255, round(v * k))) for v in c)


def _outline(scale):
    """The cart's outline (with the cut corner) as points, at `scale`."""
    r = 3 * MM
    w, h, cut = W * scale, H * scale, CUT * scale
    return [(0, r * scale), (r * scale, 0), (w - cut, 0), (w, cut), (w, h - r * scale),
            (w - r * scale, h), (r * scale, h), (0, h - r * scale)]


def _body(surf, rect, colour, radius, cut):
    """A rounded rectangle with its top-right corner cut off at 45 degrees."""
    pygame.draw.rect(surf, colour, rect, border_radius=radius)
    pygame.draw.polygon(surf, (0, 0, 0, 0), [(rect.right - cut, rect.top - 1), (rect.right + 1, rect.top - 1),
                                             (rect.right + 1, rect.top + cut)])


def draw(look: str = "moulded", colour=GREY) -> pygame.Surface:
    big = pygame.Surface((W * S, H * S), pygame.SRCALPHA)
    body, dark, light = colour, _shade(colour, 0.70), _shade(colour, 1.16)
    R, C = 3 * MM * S, CUT * S
    full = pygame.Rect(0, 0, W * S, H * S)
    if look == "moulded":
        _body(big, full, dark, R, C)                                               # shadow rim
        _body(big, full.inflate(-3 * S, -3 * S).move(-S, -S), light, R, C + S)      # lit rim (top-left)
        face = full.inflate(-8 * S, -8 * S)
        _body(big, face, body, R - 3 * S, C + 2 * S)
        shade = pygame.Surface(big.get_size(), pygame.SRCALPHA)                    # soft top-to-bottom light
        for y in range(face.top, face.bottom, S):
            a = round(34 * (y - face.top) / face.h)
            pygame.draw.line(shade, (0, 0, 0, a), (0, y), (W * S, y), S)
        mask = pygame.Surface(big.get_size(), pygame.SRCALPHA)
        _body(mask, face, (255, 255, 255, 255), R - 3 * S, C + 2 * S)
        shade.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
        big.blit(shade, (0, 0))
    else:
        _body(big, full, dark, R, C)
        _body(big, full.inflate(-6 * S, -6 * S), body, R - 3 * S, C + S)
    # grip lines across the top band (left two thirds; the cut corner side stays plain)
    for i in range(5):
        y = (5 * MM + i * 2.4 * MM) * S
        x0, x1 = 6 * MM * S, (W - 16 * MM) * S
        pygame.draw.line(big, dark, (x0, y), (x1, y), 2 * S)
        if look == "moulded":
            pygame.draw.line(big, light, (x0, y + 2 * S), (x1, y + 2 * S), S)
    # a small moulded arrow (the way the cart goes in) at the right of the band
    ax, ay = (W - 10 * MM) * S, 13 * MM * S
    pygame.draw.polygon(big, dark, [(ax - 2.4 * MM * S, ay - 2 * MM * S), (ax + 2.4 * MM * S, ay - 2 * MM * S), (ax, ay + 2 * MM * S)])
    # the label recess
    rec = pygame.Rect(LABEL.x * S, LABEL.y * S, LABEL.w * S, LABEL.h * S).inflate(2 * MM * S, 2 * MM * S)
    if look == "moulded":
        pygame.draw.rect(big, dark, rec, border_radius=2 * MM * S)
        pygame.draw.rect(big, _shade(colour, 0.9), rec.inflate(-3 * S, -3 * S).move(S, S), border_radius=2 * MM * S)
    else:
        pygame.draw.rect(big, _shade(colour, 0.9), rec, border_radius=2 * MM * S)
        pygame.draw.rect(big, dark, rec, 2 * S, border_radius=2 * MM * S)
    return pygame.transform.smoothscale(big, (W, H))


def label_fractions(look: str = "moulded"):
    lab = REAL_LABEL if look == "real" else LABEL
    return [round(lab.x / W, 4), round(lab.y / H, 4), round(lab.w / W, 4), round(lab.h / H, 4)]


# "real" look (owner, 2026-11-22: "draw it in code but base it off of the real GB cartridge I
# provided"): measurements taken from the owner's own photo (retired-art-2026-11-20/carts/
# backup-own-carts-2026-11-19/gb.png, 456 x 520) by sampling, then drawn from scratch here; nothing
# copied. The raised top panel is left blank (no wording, no seal, no logos).
REAL_GREY = (147, 144, 150)
REAL_LABEL = pygame.Rect(58, 152, 340, 291)       # the printed label inside the recess (ratio 1.17)
REAL_RECESS = pygame.Rect(51, 144, 354, 309)
REAL_PANEL = pygame.Rect(54, 30, 348, 96)         # the raised rounded panel in the top band
REAL_NOTCH = pygame.Rect(415, 0, 41, 26)          # the top-right step
REAL_WAIST = 215                                  # below this the sides step in by 4 px
REAL_RIDGES = [42, 57, 74, 90, 106]               # grip lines left and right of the panel


def draw_real(colour=REAL_GREY) -> pygame.Surface:
    big = pygame.Surface((W * S, H * S), pygame.SRCALPHA)
    K = lambda r: pygame.Rect(r[0] * S, r[1] * S, r[2] * S, r[3] * S)    # noqa: E731
    dark, darker, light = _shade(colour, 0.80), _shade(colour, 0.62), _shade(colour, 1.14)
    # body: full width above the waist, 4 px in each side below it; the top-right step cut out
    pygame.draw.rect(big, colour, K((0, 0, W, REAL_WAIST + 20)), border_radius=6 * S)
    pygame.draw.rect(big, colour, K((4, REAL_WAIST, W - 8, H - REAL_WAIST)), border_bottom_left_radius=10 * S,
                     border_bottom_right_radius=10 * S)
    pygame.draw.rect(big, (0, 0, 0, 0), K(REAL_NOTCH))
    pygame.draw.rect(big, colour, K((REAL_NOTCH.x - 10, 0, 10, 30)), border_top_right_radius=5 * S)
    # outline + soft edge shading (light top-left, darker bottom-right)
    edge = pygame.Surface(big.get_size(), pygame.SRCALPHA)
    pygame.draw.line(edge, (*light, 255), (8 * S, 2 * S), ((REAL_NOTCH.x - 6) * S, 2 * S), 2 * S)
    pygame.draw.line(edge, (*light, 255), (2 * S, 8 * S), (2 * S, REAL_WAIST * S), 2 * S)
    pygame.draw.line(edge, (*dark, 255), (12 * S, (H - 3) * S), ((W - 12) * S, (H - 3) * S), 3 * S)
    pygame.draw.line(edge, (*dark, 255), ((W - 6) * S, REAL_WAIST * S), ((W - 6) * S, (H - 10) * S), 3 * S)
    big.blit(edge, (0, 0))
    # grip lines either side of the panel: a dark groove with a light lip under it
    for y in REAL_RIDGES:
        for x0, x1 in ((6, REAL_PANEL.x - 6), (REAL_PANEL.right + 6, W - 6)):
            if x1 > REAL_NOTCH.x and y < REAL_NOTCH.bottom + 4:
                x1 = REAL_NOTCH.x - 4
            pygame.draw.line(big, darker, (x0 * S, y * S), (x1 * S, y * S), 3 * S)
            pygame.draw.line(big, light, (x0 * S, (y + 3) * S), (x1 * S, (y + 3) * S), 2 * S)
    # the raised rounded panel: lit top edge, shadow under it, blank face
    pygame.draw.rect(big, darker, K(REAL_PANEL.move(2, 3)), border_radius=46 * S)
    pygame.draw.rect(big, light, K(REAL_PANEL.move(-1, -1)), border_radius=46 * S)
    pygame.draw.rect(big, colour, K(REAL_PANEL.inflate(-4, -4)), border_radius=44 * S)
    # the label recess: shadow along its top / left inside, light lip at the bottom
    pygame.draw.rect(big, light, K(REAL_RECESS.move(1, 3)), border_radius=8 * S)
    pygame.draw.rect(big, darker, K(REAL_RECESS), border_radius=8 * S)
    pygame.draw.rect(big, dark, K(REAL_RECESS.inflate(-6, -6).move(1, 1)), border_radius=6 * S)
    # the moulded arrow at the bottom, pointing down (an embossed outline)
    tri = [(190 * S, 468 * S), (266 * S, 468 * S), (228 * S, 504 * S)]
    pygame.draw.polygon(big, darker, tri, 3 * S)
    pygame.draw.lines(big, light, False, [(t[0], t[1] + 3 * S) for t in tri[1:]] + [(tri[0][0], tri[0][1] + 3 * S)], 2 * S)
    return pygame.transform.smoothscale(big, (W, H))


def write_assets() -> None:
    """Install the chosen look (owner, 2026-11-22: "C is really nice") as the app's Game Boy cart:
    assets/carts/gb.png + the "gb" entry in carts.json (the AI cart is in ../retired-art-2026-11-20/
    carts-gb-ai-before-code-2026-11-22)."""
    import json
    carts = Path(__file__).resolve().parent.parent / "assets" / "carts"
    pygame.image.save(draw_real(), str(carts / "gb.png"))
    spec_path = carts / "carts.json"
    raw = spec_path.read_bytes()
    spec = json.loads(raw.decode("utf-8"))
    spec["gb"] = {"label": label_fractions("real"), "mode": "rect",
                  "source": "drawn in code (tools/draw_gb.py, look \"real\": measured from the owner's own cart "
                            "photo, nothing copied; blank top panel, no logos); owner chose C 2026-11-22",
                  "slot": "the sunken label recess"}
    out = json.dumps(spec, indent=1)
    spec_path.write_bytes((out.replace("\n", "\r\n") if b"\r\n" in raw else out).encode("utf-8"))
    print("wrote", carts / "gb.png", spec["gb"]["label"])


def main() -> None:
    if sys.argv[1:] == ["--assets"]:
        pygame.init()
        return write_assets()
    out = Path(sys.argv[1])
    looks = sys.argv[2:] or ["moulded", "flat", "real"]
    pygame.init()
    for look in looks:
        img = draw_real() if look == "real" else draw(look)
        pygame.image.save(img, str(out / f"gb_{look}.png"))
        print(look, "label", label_fractions(look))


if __name__ == "__main__":
    sys.exit(main())
