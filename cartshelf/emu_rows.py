"""Settings rows that belong to one emulator or core (owner 2026-12-18: "every console gets settings that work unique to their
consoles"; no rows that do nothing). Each row is a knulli.conf option that Knulli's configgen really reads for that emulator /
core (es_features.yml + configgen, knulli-cfw/distribution); the choices are the ones that make sense on the RG SP (H700: no
4x renders; the SP has no sticks). "" = Knulli's own default (the row says "<system>: ..." / "Every game: ...").

ROWS[name] -> [(label, key, [(value, words), ...], help)]; name = the RetroArch core for RetroArch systems, else the emulator.
"""
from __future__ import annotations

ON_OFF = [("1", "On"), ("0", "Off")]
# RetroArch's rows for every RetroArch system (the old Game Settings page's; menus.RATIOS / SHADERS without their Default)
RATIOS = [("auto", "Auto"), ("4/3", "4:3"), ("16/9", "16:9"), ("3/2", "3:2"), ("core", "Core provided"),
          ("squarepixel", "Square pixels"), ("full", "Full screen")]
SHADERS = [("none", "None"), ("sharp-bilinear-simple", "Sharp bilinear"), ("scanlines", "Scanlines"), ("retro", "Retro"),
           ("enhanced", "Enhanced"), ("curvature", "Curvature"), ("zfast", "zfast CRT")]
COMMON = [("Aspect ratio", "ratio", RATIOS, "Shape of the game picture."),
          ("Integer scaling", "integerscale", ON_OFF, "Whole-pixel scaling: sharpest, may leave borders."),
          ("Smooth picture", "smooth", ON_OFF, "Bilinear filtering. Only with Shader set to None: Knulli turns it off under a shader."),
          ("Shader", "shaderset", SHADERS, "Screen effects such as scanlines."),
          ("Rewind", "rewind", ON_OFF, "Hold MENU + Left in a game to go back. Uses a little more power."),
          ("Resume prompt", "autosave", ON_OFF, "Saves when you quit a game; next time asks Resume or Start over.")]
# Knulli never rewinds these (configgen libretroConfig.systemNoRewind): the row is left out (owner 2026-12-18)
NO_REWIND = ("sega32x", "psx", "zxspectrum", "n64", "dreamcast", "atomiswave", "naomi", "saturn")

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


# Knulli's default emulator where it isn't RetroArch (es_systems.cfg on SP 1, 4 and 6, 2026-12-18; SP 6's fake08 PICO-8 is
# RetroArch, which es_systems.cfg tells us on that SP)
KNULLI_DEFAULT = {"nds": "advanced_drastic", "psp": "ppsspp", "pico8": "lexaloffle", "scummvm": "scummvm",
                  "saturn": "yabasanshiro", "ports": "sh"}


# -- without pygame: CartShelf's panel (game_panel.py) and the in-game menu's Settings / Shortcuts tabs (the watcher) ---------------

def game_key(sid: str, file: str, key: str) -> str:
    """Knulli's per-game key: <system>["<rom file name>"].<key> (menus.game_key)."""
    return f'{sid}["{file}"].{key}'


def emulator(conf, cores: dict, sid: str, file: str = "") -> str:
    """The emulator that will run it: this game's line, the system's, else es_systems.cfg's default (`cores` = device.cores())."""
    emu = (conf.get(game_key(sid, file, "emulator")) if file else "") or conf.get(f"{sid}.emulator") or ""
    if emu:
        return emu
    got = cores.get(sid) or []
    return got[0][0] if got else KNULLI_DEFAULT.get(sid, "libretro")


def is_retroarch(conf, cores, sid: str, file: str = "") -> bool:
    return sid != "ports" and emulator(conf, cores, sid, file) == "libretro"


def name_of(conf, cores, sid: str, file: str = "") -> str:
    """The ROWS key for what runs it: the core for RetroArch, else the emulator."""
    emu = emulator(conf, cores, sid, file)
    if emu != "libretro":
        return emu
    core = (conf.get(game_key(sid, file, "core")) if file else "") or conf.get(f"{sid}.core") or ""
    if core:
        return core
    for e, c in cores.get(sid) or []:
        if e == "libretro" and c:
            return c
    return KNULLI_CORE.get(sid, "")


def words_of(options, value) -> str:
    return next((w for v, w in options if v == value), str(value))


def spec(conf, cores, sid: str, file: str = "") -> list:
    """The Settings rows for what runs this game (`file`) or the system: [(label, key, options, help)]. Only rows this emulator really
    reads (owner 2026-12-18). Plain lists, so game.json can carry them to the in-game menu."""
    ra = is_retroarch(conf, cores, sid, file)
    shared = None if ra else SHARED.get(emulator(conf, cores, sid, file), ())
    rows = []
    for label, key, options, help_text in COMMON:
        if key == "rewind" and sid in NO_REWIND:
            continue                   # (owner 2026-12-18: leave it off and hidden where Knulli never rewinds)
        if shared is not None and key not in shared:
            continue                   # (owner: no rows that do nothing; this emulator doesn't read it)
        rows.append((label, key, options, help_text))
    rows += ROWS.get(name_of(conf, cores, sid, file), [])
    return [[label, key, [list(o) for o in options], help_text] for label, key, options, help_text in rows]


def values(rows: list, conf, sid: str, short: str, file: str = "") -> list:
    """The rows' values at a level (`file`: this game, else the system): each {"key", "label", "options", "here" (the knulli.conf
    key at this level), "value" (set here, "" = not), "inherit" (the first choice's words: "<short>: <value above>" / "Every
    game: <value>"), "help"}."""
    out = []
    for label, key, options, help_text in rows:
        options = [tuple(o) for o in options]
        here = game_key(sid, file, key) if file else f"{sid}.{key}"
        above = (conf.get(f"{sid}.{key}") or conf.get(f"global.{key}")) if file else conf.get(f"global.{key}")
        out.append({"key": key, "label": label, "options": options, "here": here, "value": conf.get(here) or "",
                    "inherit": inherit_words(short, options, above, bool(file)), "help": help_text})
    return out


def inherit_words(short: str, options, above, game_level: bool) -> str:
    words = words_of(options, above) if above else "Default"
    return f"{short}: {words}" if game_level else f"Every game: {words}"


def all_words(rows: list, short: str) -> list:
    """Every value words the rows can show, at both levels (the in-game menu's pieces: kit.draw_set_pieces)."""
    out = [scope_words("game", short), scope_words("system", short), "All shortcuts"]
    for _, _, options, _ in rows:
        options = [tuple(o) for o in options]
        for game_level in (True, False):
            for above in [""] + [v for v, _ in options]:
                out.append(inherit_words(short, options, above, game_level))
        out += [w for _, w in options]
    return list(dict.fromkeys(out))


def model(conf, cores, sid: str, short: str, file: str = "", scope: str = "game") -> list:
    """spec + values at a level (scope "game" with `file`, else the system)."""
    file = file if scope == "game" else ""
    return values(spec(conf, cores, sid, file), conf, sid, short, file)


def scope_words(scope: str, short: str) -> str:
    return "This game" if scope == "game" else f"Every {short} game"
