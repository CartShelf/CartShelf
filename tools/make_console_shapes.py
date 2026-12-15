"""Writes cartshelf/console_shapes.py from assets/console_shells (which do not ship on Android): run it after a console drawing changed.
    python tools/make_console_shapes.py"""
import glob
import json
import os

IDS = {"md": "megadrive", "sms": "mastersystem"}
# the specs' colours that are the body's own plastic beside its "colour" (the rest: screens, buttons, lights, vents stay)
FAM = {"n64": ("38383e",), "gba": ("4d4290", "3a3070"), "gc": ("2e2d6e", "3f3d8e", "2a2966"), "wii": ("d4d4d8",), "ps2": ("2c2c32",),
       "gb": ("c4c4cc", "9c9ca6", "8e8f99"), "nes": ("d9d7d3",), "psx": ("cdccd1", "b3b2b8"), "megadrive": ("141416", "17171a"), "sega32x": ("141416", "17171a"),
       "mastersystem": ("3a3a40",), "snes": ("b9b8be", "a9a8ae"), "dreamcast": ("f3f2ef",), "pcenginecd": ("f2f1ec",),
       "ps3": ("26262b",), "nds": ("1d1d20",), "n3ds": ("23262d", "3a3e48"), "switch": ("2b2b30",), "xbox": ("2a2a2e", "16161a"),
       "segacd": ("2b2b31",), "ports": ("1b1b1e",)}
INK = {"megadrive": "c9a43a", "sega32x": "c9a43a", "nes": "c8102e", "pcengine": "e0402a", "pcenginecd": "e0402a", "gb": "2b2f80"}        # printed words that keep their colour
out = ['"""The body of each drawn console (assets/console_shells), for console_colours.recolour. Made by tools/make_console_shapes.py (the specs do not ship on',
       'Android): size in mm, the body\'s colour, its parts in drawing order (x, y, w, h, r, 1 = body / 0 = stays), printed words that stay."""', "", "SHAPES = {"]
for f in sorted(glob.glob("assets/console_shells/*.json")):
    sid = IDS.get(os.path.basename(f)[:-5], os.path.basename(f)[:-5])
    d = json.load(open(f, encoding="utf-8"))
    parts = []
    for m in d["marks"]:
        if m["type"] != "window":
            continue
        own = m["colour"].lstrip("#").lower() in FAM.get(sid, ()) or m["colour"].lower() == d["colour"].lower()
        x, y, w, h = (round(v, 2) for v in m["rect"])
        parts.append((x, y, w, h, round(m.get("r", 0), 2), int(own)))
    while parts and all(p[5] for p in parts):          # nothing stays: no parts needed
        parts = []
    head = f'    "{sid}": (({d["size_mm"][0]}, {d["size_mm"][1]}), "{d["colour"]}", ('
    rows, cur = [], "        "
    for p in parts:
        piece = "(" + ", ".join(f"{v:g}" for v in p) + "), "
        if len(cur) + len(piece) > 140:
            rows.append(cur.rstrip())
            cur = "        "
        cur += piece
    rows.append(cur.rstrip())
    ink = f'"#{INK[sid]}"' if sid in INK else "None"
    out.append(head)
    if parts:
        out += rows
    out.append(f"    ), {ink}),")
# consoles drawn in code, not by a spec (tools/draw_arcade.py): their size (the picture's px), body colour and the parts that stay, measured
# from that drawing: the arcade cabinet's lit marquee, its screen and bezel, the control panel, the coin door
DRAWN = {"arcade": ((211, 440), "#26223c", ((29.5, 13.2, 151.9, 44, 4, 0), (29.5, 66, 151.9, 123.2, 6, 0), (4.2, 228.8, 202.6, 26.4, 0, 0),
                                           (71.7, 308, 67.5, 70.4, 3, 0)), None)}
for sid, (size, colour, parts, ink) in sorted(DRAWN.items()):
    out.append(f'    "{sid}": (({size[0]}, {size[1]}), "{colour}", (')
    out.append("        " + " ".join("(" + ", ".join(f"{v:g}" for v in p) + ")," for p in parts))
    out.append(f"    ), {ink}),")
out.append("}")
open("cartshelf/console_shapes.py", "w", encoding="utf-8", newline="\n").write("\n".join(out) + "\n")
print(len(out), "lines")
