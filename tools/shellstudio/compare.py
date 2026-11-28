"""Compare two cart pictures as NUMBERS: a render against a target (another render, today's asset, or a
photo). Each side can be a spec (.json, rendered here) or a picture; B is resized to A's size.

Reports: silhouette IoU and where the outlines differ (rects, "B extra" / "B missing"), mean colour of
each and the difference, mean pixel difference where both are cart and where it's big (rects), and the
label rects' error in A's pixels when both sides have one (a spec's label, carts.json beside a PNG, or
given). Text, so a session can check a change without looking at a picture.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame

from . import render

ALPHA_MIN = 128
BIG = 40                 # a pixel difference that counts as "different"


def load(path, label=None):
    """(surface, label fractions or None) from a spec .json or a picture (label from carts.json beside it)."""
    path = Path(path)
    if path.suffix.lower() == ".json":
        spec = render.load(path)
        return render.render(spec), render.label_fractions(spec)
    surf = pygame.image.load(str(path))
    surf = surf.convert_alpha() if pygame.display.get_surface() else surf
    if label is None:
        cj = path.parent / "carts.json"
        try:
            label = json.loads(cj.read_bytes()).get(path.stem, {}).get("label") if cj.is_file() else None
        except (OSError, ValueError):
            label = None
    return surf, label


def _rgba(surf):
    if not surf.get_flags() & pygame.SRCALPHA:
        out = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
        out.blit(surf, (0, 0))
        surf = out
    return pygame.image.tobytes(surf, "RGBA")


def _regions(mask: pygame.mask.Mask, n=5, min_px=6):
    parts = sorted(mask.connected_components(min_px), key=lambda m: -m.count())[:n]
    out = []
    for p in parts:
        r = p.get_bounding_rects()[0]
        out.append({"rect": [r.x, r.y, r.w, r.h], "px": p.count()})
    return out


def compare(a: pygame.Surface, b: pygame.Surface, label_a=None, label_b=None) -> dict:
    w, h = a.get_size()
    resized = b.get_size() != (w, h)
    if resized:
        b = pygame.transform.smoothscale(b, (w, h))
    A, B = _rgba(a), _rgba(b)
    only_a, only_b, bigd = (pygame.mask.Mask((w, h)) for _ in range(3))
    both = inter = union = 0
    diff_sum = 0
    ca, cb = [0, 0, 0], [0, 0, 0]
    for i in range(0, w * h * 4, 4):
        ia, ib = A[i + 3] >= ALPHA_MIN, B[i + 3] >= ALPHA_MIN
        if ia or ib:
            union += 1
        if ia and ib:
            inter += 1
            d = max(abs(A[i] - B[i]), abs(A[i + 1] - B[i + 1]), abs(A[i + 2] - B[i + 2]))
            diff_sum += d
            for c in range(3):
                ca[c] += A[i + c]
                cb[c] += B[i + c]
            if d >= BIG:
                p = i // 4
                bigd.set_at((p % w, p // w))
        elif ia:
            p = i // 4
            only_a.set_at((p % w, p // w))
        elif ib:
            p = i // 4
            only_b.set_at((p % w, p // w))
    both = max(1, inter)
    mean_a = [round(v / both) for v in ca]
    mean_b = [round(v / both) for v in cb]
    out = {"size": [w, h], "b_resized_from": None if not resized else "different size",
           "iou": round(inter / max(1, union), 4), "a_only_px": only_a.count(), "b_only_px": only_b.count(),
           "b_missing": _regions(only_a), "b_extra": _regions(only_b),
           "mean_colour_a": "#%02x%02x%02x" % tuple(mean_a), "mean_colour_b": "#%02x%02x%02x" % tuple(mean_b),
           "colour_delta": [mean_b[c] - mean_a[c] for c in range(3)],
           "mean_pixel_diff": round(diff_sum / both, 2), "big_diff_px": bigd.count(),
           "big_diff_share": round(bigd.count() / both, 4), "big_diff_regions": _regions(bigd)}
    if label_a and label_b:
        ra = [label_a[0] * w, label_a[1] * h, label_a[2] * w, label_a[3] * h]
        rb = [label_b[0] * w, label_b[1] * h, label_b[2] * w, label_b[3] * h]
        out["label_a_px"] = [round(v) for v in ra]
        out["label_b_px"] = [round(v) for v in rb]
        out["label_error_px"] = [round(rb[i] - ra[i], 1) for i in range(4)]
        out["label_error_frac"] = [round(label_b[i] - label_a[i], 4) for i in range(4)]
    return out


def summary(r: dict) -> str:
    """compare()'s result as ONE line (the default output; report() is the -v detail)."""
    parts = [f"IoU {r['iou']}", f"mean diff {r['mean_pixel_diff']}/255",
             f"big diff {round(r['big_diff_share'] * 100, 2)}%"]
    if "label_error_px" in r:
        parts.append(f"label err {max(abs(v) for v in r['label_error_px']):g} px {r['label_error_px']}")
    parts.append(f"colour delta {r['colour_delta']}")
    worst = sorted([("B missing", g) for g in r["b_missing"]] + [("B extra", g) for g in r["b_extra"]],
                   key=lambda t: -t[1]["px"])
    if worst:
        name, g = worst[0]
        parts.append(f"outline off most: {name} {g['px']} px at {g['rect']} (-v for all)")
    return ", ".join(parts)


def report(r: dict) -> str:
    lines = [f"size {r['size'][0]} x {r['size'][1]}" + (" (B resized to A)" if r["b_resized_from"] else ""),
             f"silhouette IoU {r['iou']}   A only {r['a_only_px']} px   B only {r['b_only_px']} px"]
    for key, name in (("b_missing", "B missing"), ("b_extra", "B extra")):
        for g in r[key]:
            lines.append(f"  {name}: {g['px']} px in rect {g['rect']}")
    lines.append(f"mean colour A {r['mean_colour_a']}  B {r['mean_colour_b']}  delta RGB {r['colour_delta']}")
    lines.append(f"mean pixel diff {r['mean_pixel_diff']}/255 where both are cart; "
                 f"{r['big_diff_px']} px ({round(r['big_diff_share'] * 100, 2)}%) differ by >= {BIG}")
    for g in r["big_diff_regions"]:
        lines.append(f"  differs: {g['px']} px in rect {g['rect']}")
    if "label_error_px" in r:
        lines.append(f"label A {r['label_a_px']}  B {r['label_b_px']}  error px {r['label_error_px']}  "
                     f"frac {r['label_error_frac']}")
    return "\n".join(lines)
