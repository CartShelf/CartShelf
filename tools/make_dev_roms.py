"""Create empty placeholder ROM files in ./dev_roms so the UI can be tried on a PC.

The names are homebrew, freeware or made-up titles; the files are empty.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "dev_roms"

GAMES = {
    "nes": ["Micro Mages.nes", "Nova the Squirrel.nes", "Lizard.nes", "Battle Kid (USA).nes",
            "Alter Ego.nes", "Driar.nes"],
    "snes": ["Super Boss Gaiden.sfc", "Twin Dragons Demo.sfc", "Sky Garden.sfc"],
    "megadrive": ["Xeno Crisis.md", "Tanglewood.md", "Old Towers.md", "Demons of Asteborg.md"],
    "mastersystem": ["Silver Valley.sms", "Astro Force.sms"],
    "gb": ["Tobu Tobu Girl.gb", "Deadeus.gb", "uCity.gb", "Dino's Offline Adventure.gb"],
    "gbc": ["Dangan GB.gbc", "Tobu Tobu Girl Deluxe.gbc", "Petris.gbc"],
    "gba": ["Goodboy Galaxy.gba", "Anguna.gba", "Butano Fighter.gba", "Notris.gba"],
    "nds": ["Homebrew Menu Demo.nds", "Sandbox Paint.nds"],
    "n64": ["Flappy Bird 64.z64", "N64 Homebrew Racer.z64", "Tiny Tower 64.z64"],
    "psx": ["Homebrew Disc One.chd", "Puzzle Station.chd"],
    "pico8": ["Celeste Classic.p8.png", "Jelpi.p8", "Low Mem Sky.p8.png"],
    "ports": ["Cave Story.sh", "SuperTux.sh", "OpenTTD.sh", "Quake.sh"],
}


def ensure() -> Path:
    """The sample ROM folder, made first when it is missing: dev_roms/ is gitignored, so a fresh clone has none and
    the render tools (preview.py, animation_strips.py, the SP guard's --tree snaps) would open an empty library."""
    if not ROOT.is_dir():
        main()
    return ROOT


def main():
    for system, names in GAMES.items():
        folder = ROOT / system
        folder.mkdir(parents=True, exist_ok=True)
        for name in names:
            (folder / name).touch()
    print(f"created sample ROM folders in {ROOT}")


if __name__ == "__main__":
    main()
