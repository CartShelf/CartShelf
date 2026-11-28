"""A made-up PC of oddly named folders, to see that CartShelf finds what is in them (owner, 2026-11-25: "creating fake weird named folder structures on my
PC ... Delete these afterwards").

    python tools/dev/detection_test.py            make, check, remove (removed also when the check fails)
    python tools/dev/detection_test.py remove     only remove what an interrupted run left

Everything is in ONE folder of its own (ROOT below), made only if it isn't there. `remove` deletes only the files on its own list whose content is still the
one written, then the empty folders from the inside out (never a folder with something in it), and fails loudly when anything is left. The programs are EMPTY
files: found by name, never started. No other folder, no registry, no shortcut of this PC is looked at.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent.parent / "detection-test"          # beside the project's folder
LIST = "made-by-detection-test.json"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

# path -> the emulator it is, or "" = must not be found
PROGRAMS = {
    r"Emus\dolphin-x64-5.0-20000\Dolphin.exe": "DOLPHIN", r"Emus\KDE apps\Dolphin.exe": "", r"Emus\Nintendo stuff (old)\mGBA-0.10.3-win64\mGBA.exe": "MGBA",
    r"Emus\Nintendo stuff (old)\snes\snes9x-x64.exe": "SNES9X", r"Emus\Spiele Ü\Mesen 2\Mesen.exe": "MESEN", r"Emus\ゲーム\melonDS.exe": "MELONDS",
    r"Emus\[N64] RMG (portable)\RMG.exe": "ROSALIES-MUPEN-GUI", r"Emus\cemu_2.6\Cemu.exe": "CEMU", r"Emus\PCSX2 nightly\pcsx2-qtx64-avx2.exe": "PCSX2",
    r"Emus\duck\duckstation-qt-x64-ReleaseLTCG.exe": "DUCKSTATION", r"Emus\a\b\c\too deep\ares.exe": "", r"Emus\node_modules\xemu.exe": "",
    r"Emus\steamapps\ryujinx.exe": "", r"Emus\notes\dolphin.exe.txt": "", r"Emus\tools\unins000.exe": "", r"Emus\snes\snes9x-setup.exe": "",
    r"Emus\DeSmuME\desmume-0.9.13-installer.exe": "", r"Emus\RetroArch-Win64\retroarch.exe": "RETROARCH",
}
BESIDE = (r"Emus\dolphin-x64-5.0-20000\Sys\made-up.txt",)

# games: path -> (made-up first bytes, the system it is, or "" = not on a shelf). Headers only: no game. Roms\ is the ROM folder, More\ a further one.
GC = b"GALE01" + bytes(0x16) + bytes.fromhex("c2339f3d") + bytes(0x40)
WII = b"RSBE01" + bytes(0x12) + bytes.fromhex("5d1c9ea3") + bytes(0x44)
GBA = bytes(4) + bytes.fromhex("24ffae51699aa221") + bytes(0xB2 - 12) + b"\x96" + bytes(16)
RAR = (b"Rar!\x1a\x07\x01\x00" + bytes(4) + bytes([3, 1, 0, 0]) + bytes(4) + bytes([27, 2, 2, 1, 4, 1, 0x20]) + bytes(4) + bytes([0, 0, 14])
       + b"Sable Path.sfc" + b"x" + bytes(4) + bytes([3, 5, 0, 0]))                 # RAR 5: main header, one file (1 byte), the end
GAMES = {
    r"Roms\GC and Wii\Amber Coast.iso": (GC, "gc"), r"Roms\GC and Wii\Birch Lake.rvz": (b"RVZ\x01" + bytes(0x44) + bytes.fromhex("00000002") + bytes(32), "wii"),
    r"Roms\GC and Wii\Windows 11.iso": (bytes(0x8000) + b"\x01CD001", ""), r"Roms\GC and Wii\readme.txt": (b"x", ""),
    r"Roms\GameCube ISOs\Copper Mill.gcz": (bytes.fromhex("01c00bb1") + bytes(4) + bytes(64), "gc"), r"Roms\n64 roms (USA)\Dune Post.z64": (bytes.fromhex("80371240"), "n64"),
    r"Roms\My Games\psx\Elm Harbor.cue": (b'FILE "Elm Harbor.bin" BINARY', "psx"), r"Roms\Nintendo - Super Nintendo Entertainment System\Fern Gate.sfc": (b"x", "snes"),
    r"Roms\Sega\Glass Bay.md": (b"x", ""), r"Roms\ROMS (backup) 2\Harbor Tale.chd": (b"MComprHD", ""), r"Roms\Spiele Ü\Wii\Iris Hill.wbfs": (b"WBFS" + bytes(64), "wii"),
    r"Roms\a\b\c\too deep\GameCube\Jade Run.iso": (GC, ""), r"Roms\gc\Kite Field.iso": (GC, ""),       # (the ROM folder's own gc: library.scan's)
    r"More\Wii U\Lumen.wua": (b"x", "wiiu"), r"More\Mixed\disc1.iso": (bytes(40000), ""), r"More\Mixed\Moss Way.iso": (WII, "wii"),
    # cartridges by their own header (the folder's name says nothing, or "Sega" for several), and a RAR's list of names
    r"Roms\Stuff from Tom\Quill.bin": (b"NES\x1a" + bytes(32), "nes"), r"Roms\Stuff from Tom\Reed.gba": (GBA, "gba"),
    r"Roms\Stuff from Tom\Sable Path.rar": (RAR, "snes"), r"Roms\Stuff from Tom\blank.bin": (bytes(0x8000), ""),
    r"Roms\Sega\Nova Deck.md": (bytes(0x100) + b"SEGA MEGA DRIVE " + bytes(64), "megadrive"),
}


def make() -> None:
    if ROOT.exists():
        raise SystemExit(f"{ROOT} is there already: not touched (remove it with: detection_test.py remove)")
    ROOT.mkdir()
    made = {}
    for rel, data in [*((r, b"") for r in (*PROGRAMS, *BESIDE)), *((r, d) for r, (d, _) in GAMES.items())]:
        p = ROOT / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        made[rel] = hashlib.sha256(data).hexdigest()
        (ROOT / LIST).write_text(json.dumps(made, ensure_ascii=False, indent=1), encoding="utf-8")


class Here:
    """This made-up PC: only the one folder."""
    app_paths = installed = shortcut_folders = steam = staticmethod(lambda: [])

    @staticmethod
    def usual():
        return [ROOT / "Emus"]


def check() -> list:
    """What is wrong."""
    import subprocess
    from cartshelf.pc import emulator_places
    real_popen = real = subprocess.Popen

    def started(*a, **k):
        raise AssertionError("something was started")
    subprocess.Popen = started
    try:
        found = emulator_places.Index(Here()).found
    finally:
        subprocess.Popen = real
    got = {str(p.relative_to(ROOT)): e for e, ps in found.items() for p in ps}
    want = {rel: e for rel, e in PROGRAMS.items() if e}
    from types import SimpleNamespace
    from cartshelf.pc import rom_places
    data = ROOT / "data"
    cfg = SimpleNamespace(roms_dir=ROOT / "Roms", data_dir=data, labels_dir=data / "labels")
    real = rom_places.extra_folders
    rom_places.extra_folders = lambda d: [ROOT / "More"]
    try:
        shelves = rom_places.games(cfg)
    finally:
        rom_places.extra_folders = real
        subprocess.Popen = real_popen
    got.update({str(g.path.relative_to(ROOT)): sid for sid, gs in shelves.items() for g in gs})
    want.update({rel: sid for rel, (_, sid) in GAMES.items() if sid})
    return [f"{rel}: {got.get(rel, 'not found')} (should be {want.get(rel, 'left alone')})" for rel in sorted(set(got) | set(want)) if got.get(rel) != want.get(rel)]


def remove() -> list:
    """What couldn't be removed. Nothing but the files made, as they were made, and the folders they were in."""
    if not ROOT.exists():
        return []
    if not (ROOT / LIST).is_file():
        return [f"{ROOT} has no list of what was made: not touched"]
    made = json.loads((ROOT / LIST).read_text(encoding="utf-8"))
    left = []
    for rel, sha in made.items():
        p = ROOT / rel
        if ".." in Path(rel).parts or Path(rel).is_absolute() or not p.is_file() or p.is_symlink():
            if p.exists():
                left.append(rel)
            continue
        if hashlib.sha256(p.read_bytes()).hexdigest() != sha:
            left.append(f"{rel} (changed)")
            continue
        p.unlink()
    others = [str(Path(d, f)) for d, _, fs in os.walk(ROOT) for f in fs if Path(d, f) != ROOT / LIST]
    if left or others:
        return left + others
    (ROOT / LIST).unlink()
    for d, _, _ in sorted(os.walk(ROOT, topdown=False), key=lambda x: -len(Path(x[0]).parts)):
        os.rmdir(d)                      # (an empty folder only: anything in it is an error here)
    return []


def main(argv) -> int:
    if argv == ["remove"]:
        left = remove()
        print("\n".join(left) or "removed")
        return bool(left)
    if argv:
        print(__doc__)
        return 2
    make()
    try:
        wrong = check()
    finally:
        left = remove()
    for line in wrong:
        print("WRONG", line)
    for line in left:
        print("LEFT", line)
    gone = not ROOT.exists()
    print(f"{len(PROGRAMS)} programs, {len(GAMES)} games, {len(wrong)} wrong; folder removed: {gone}")
    return bool(wrong or left or not gone)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
