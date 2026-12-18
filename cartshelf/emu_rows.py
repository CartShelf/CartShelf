"""Settings rows that belong to one emulator or core (owner 2026-12-18: "every console gets settings that work unique to their
consoles"; no rows that do nothing). Each row is a knulli.conf option that Knulli's configgen really reads for that emulator /
core (es_features.yml + configgen, knulli-cfw/distribution); the choices are the ones that make sense on the RG SP (H700: no
4x renders; the SP has no sticks). "" = Knulli's own default (the row says "<system>: ..." / "Every game: ...").

ROWS[name] -> [(label, key, [(value, words), ...], help)]; name = the RetroArch core for RetroArch systems, else the emulator.
"""
from __future__ import annotations

ON_OFF = [("1", "On"), ("0", "Off")]

ROWS = {
    # PlayStation (RetroArch pcsx_rearmed; libretroConfig.py controller1_pcsx, libretroOptions.py)
    "pcsx_rearmed": [
        ("Controller", "controller1_pcsx", [("1", "Digital"), ("517", "DualShock")],
         "DualShock: rumble, and games that want an analog pad (the SP has no sticks: the D-pad still steers)."),
        ("Multitap", "pcsx_rearmed_multitap", [("disabled", "Off"), ("port 1 only", "Port 1")],
         "Up to 4 players in games that support it (party games)."),
        ("Sharper 3D", "neon_enhancement", [("disabled", "Off"), ("enabled", "On"), ("enabled_with_speedhack", "On, faster")],
         "Draws 3D at twice the resolution. Uses more power; some games glitch."),
        ("Frame skip", "frameskip_pcsx", [("0", "Off"), ("1", "1"), ("2", "2")],
         "Skips frames to keep slow games at full speed. Motion gets choppier."),
    ],
    # Nintendo 64 (RetroArch parallel_n64)
    "parallel_n64": [
        ("Controller Pak", "parallel-n64-pak1", [("memory", "Memory Pak"), ("rumble", "Rumble Pak"), ("auto_rumble", "Rumble (auto)"),
                                                ("none", "None")],
         "Memory Pak saves in games that need it; Rumble Pak shakes. Auto: Rumble unless the game needs the Memory Pak."),
        ("Resolution", "parallel-n64-screensize", [("320x240", "1x"), ("640x480", "2x")],
         "2x is sharper but slower on the SP."),
        ("Textures", "parallel-n64-filtering", [("automatic", "Auto"), ("N64 3-point", "N64"), ("bilinear", "Smooth"),
                                                ("nearest", "Sharp")],
         "How textures are smoothed."),
        ("Frame rate", "parallel-n64-framerate", [("original", "Original"), ("fullspeed", "Full speed")],
         "Full speed can look smoother but breaks some games."),
    ],
    # Dreamcast (RetroArch flycastvl)
    "flycastvl": [
        ("Resolution", "reicast_internal_resolution", [("640x480", "1x"), ("800x600", "1.25x"), ("960x720", "1.5x")],
         "Higher is sharper but slower on the SP."),
        ("Frame skip", "reicast_frame_skipping", [("disabled", "Off"), ("1", "1"), ("2", "2")],
         "Skips frames to keep slow games at full speed."),
        ("Region", "reicast_region", [("Default", "Auto"), ("Usa", "USA"), ("Europe", "Europe"), ("Japan", "Japan")],
         "The console's region; some games only start on theirs."),
    ],
    # Nintendo DS (advanced_drastic, standalone; advanced_drasticGenerator.py)
    "advanced_drastic": [
        ("Sharper 3D", "adv_drastic_hires", ON_OFF, "Draws 3D at twice the resolution. Slower."),
        ("Threaded 3D", "adv_drastic_threaded", ON_OFF, "Faster 3D games; can cause glitches."),
        ("Frame skip", "adv_drastic_frameskip_type", ON_OFF, "Skips frames to keep slow games at full speed."),
    ],
    # PSP (PPSSPP, standalone; ppssppConfig.py)
    "ppsspp": [
        ("Resolution", "internal_resolution", [("1", "1x"), ("2", "2x")], "2x is sharper but slower on the SP."),
        ("Frame skip", "frameskip", [("0", "Off"), ("1", "1"), ("2", "2"), ("3", "3")],
         "Skips frames to keep slow games at full speed."),
        ("Auto frame skip", "autoframeskip", ON_OFF, "Skips only when the game falls behind."),
        ("Textures", "texture_filtering", [("2", "Sharp"), ("3", "Smooth"), ("4", "Best")], "How textures are smoothed."),
    ],
}

# RetroArch's own rows (Aspect ratio, Integer scaling, Smooth, Shader, Rewind, Resume prompt) that also work with an emulator
# outside RetroArch (es_features "shared" for it)
SHARED = {"ppsspp": ("ratio",), "advanced_drastic": (), "lexaloffle": (), "yabasanshiro": ()}

# Knulli's default core where es_systems.cfg can't be read (the PC dev run); SP 1, 4 and 6 (2026-12-18)
KNULLI_CORE = {"psx": "pcsx_rearmed", "n64": "parallel_n64", "dreamcast": "flycastvl"}


def name_for(app, sid: str, game=None) -> str:
    """The ROWS key for what runs it: the core for RetroArch, else the emulator."""
    from .game_panel import emulator_of
    from .menus import game_key
    emu = emulator_of(app, sid, game)
    if emu != "libretro":
        return emu
    conf = app.device.conf
    core = (conf.get(game_key(game, "core")) if game is not None else "") or conf.get(f"{sid}.core") or ""
    if core:
        return core
    for e, c in app.device.cores().get(sid) or []:
        if e == "libretro" and c:
            return c
    return KNULLI_CORE.get(sid, "")


def rows_for(app, sid: str, game=None) -> list:
    return ROWS.get(name_for(app, sid, game), [])
