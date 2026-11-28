"""What the user chose or said yes to on CartShelf's own pages, in a file of its own: emulators.json may be written by hand and isn't touched for it.

<data_dir>/found_emulators.json: {"chosen": {"DOLPHIN": "D:/x/Dolphin.exe"}, "asked": {"MGBA": "D:/y/mGBA.exe"}}"""
from __future__ import annotations

NAME = "found_emulators.json"


def read(cfg, part: str) -> dict:
    from .. import safe_fs
    try:
        got = safe_fs.read_json(cfg.data_dir / NAME).get(part)
    except (OSError, ValueError):
        return {}
    return {str(k).upper(): v for k, v in got.items() if isinstance(v, str) and v} if isinstance(got, dict) else {}


def write(cfg, part: str, emulator: str, program: str) -> bool:
    """"" takes it away."""
    from .. import pc

    def change(data) -> bool:
        got = data.get(part)
        got = data[part] = {str(k).upper(): v for k, v in got.items()} if isinstance(got, dict) else {}
        if program:
            got[emulator] = program
        else:
            got.pop(emulator, None)
        return True
    return pc.change_user_file(cfg, change, NAME)
