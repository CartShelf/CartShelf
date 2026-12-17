"""SP-side proof test for the button mapper's layer (cartshelf/ingame/remap.py). Run ON the handheld, as root, with no game running:

    cd /userdata/system/cartshelf/app && python3 tools/dev/remap_probe.py [--seconds 20] [--no-hide]

It makes the copy of the pad (A set to B), hides the real pad's node, and checks what a game would see:
1. /proc/bus/input/devices: the copy is listed with the real pad's name, bus, vendor, product and version;
2. SDL (pygame, a separate process, like a game): how many pads, their names and GUIDs. PASS = exactly one pad, the copy's GUID
   equal to the real pad's (so es_input.cfg / RetroArch autoconfig match it);
3. after the stop: the real node is back (same device number) and the pad opens and answers again.
During the --seconds wait, presses on the pad go through the copy (A comes out as B); `evtest` on the copy shows it.
Prints one line per check and PASS / FAIL at the end. Never starts a game, never touches CartShelf's files.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from cartshelf.ingame import pad as P, remap  # noqa: E402

SDL_LIST = ("import os; os.environ['SDL_VIDEODRIVER']='dummy'; os.environ['PYGAME_HIDE_SUPPORT_PROMPT']='1'\n"
            "import pygame; pygame.init(); pygame.joystick.init()\n"
            "for i in range(pygame.joystick.get_count()):\n"
            "    j = pygame.joystick.Joystick(i); print(i, j.get_guid(), j.get_name(), j.get_numbuttons(), j.get_numhats())\n")


def pads(devices="/proc/bus/input/devices") -> list:
    out = []
    with open(devices, encoding="utf-8", errors="replace") as f:
        for block in f.read().split("\n\n"):
            if P.NAME in block:
                ident = next((ln for ln in block.splitlines() if ln.startswith("I:")), "")
                ev = [w for w in block.replace("=", " ").split() if w.startswith("event")]
                out.append((ident.strip(), ev))
    return out


def sdl() -> list:
    r = subprocess.run([sys.executable, "-c", SDL_LIST], capture_output=True, text=True, timeout=30)
    return [ln for ln in r.stdout.splitlines() if ln.strip()]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=20)
    ap.add_argument("--no-hide", action="store_true")
    a = ap.parse_args(argv)
    fails = []
    before = pads()
    sdl_before = sdl()
    print("before: pads", before)
    print("before: SDL", sdl_before)
    stop, lines = threading.Event(), []
    t = threading.Thread(target=remap.run, kwargs={"mapping": {"A": "B"}, "stop": stop.is_set, "hide": not a.no_hide,
                                                    "log": lines.append}, daemon=True)
    t0 = time.monotonic()
    t.start()
    time.sleep(1.5)
    during, sdl_during = pads(), sdl()
    print("layer:", *lines, sep="\n  ")
    print("during: pads", during)
    print("during: SDL", sdl_during)
    if len(during) != len(before) + 1:
        fails.append("the copy is not listed next to the real pad")
    if len({i for i, _ in during}) != 1:
        fails.append("the copy's I: line (bus/vendor/product/version) differs from the real pad's")
    if len(sdl_during) != 1:
        fails.append(f"SDL sees {len(sdl_during)} pads (want 1)")
    elif sdl_before and sdl_during[0].split()[1] != sdl_before[0].split()[1]:
        fails.append("the copy's SDL GUID differs from the real pad's")
    print(f"press buttons now for {a.seconds:.0f} s if you like (A comes out as B on the copy)")
    time.sleep(max(0.0, a.seconds - (time.monotonic() - t0)))
    stop.set()
    t.join(5)
    if t.is_alive():
        fails.append("the layer did not stop within 5 s")
    after = pads()
    print("after: pads", after)
    try:
        p = P.Pad()
        p.keys_down()
        p.close()
        print("after: the pad opens and answers")
    except OSError as e:
        fails.append(f"the pad does not open after the stop: {e}")
    if after != before:
        fails.append("the pad list after the stop differs from before")
    print("FAIL: " + "; ".join(fails) if fails else "PASS")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
