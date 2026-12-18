"""RetroArch's own save states and quit for the in-game menu, through RetroArch's network commands (UDP 127.0.0.1:55355). They are
on only while the "In-game menu" setting is: CartShelf writes `global.retroarch.network_cmd_enable=true` into knulli.conf and Knulli
copies it into retroarchcustom.cfg at every launch (SP proof test, 2026-12-01, RetroArch 1.22.2).

The states are RetroArch's own: the same files and slots as MENU + Y / MENU + X (`<rom>.state`, `.state1` ... in
/userdata/saves/<system>, each with a .png; Knulli's incremental savestates make every save a new slot and every load takes the
newest). RetroArch 1.22.2 never answers GET_STATE_SLOT, so "Load state  N min ago" reads the newest state file's time.
A frozen RetroArch reads no commands: the watcher sends them after unfreezing it.
"""
from __future__ import annotations

import os
import re
import time

PORT = 55355
SAVES = "/userdata/saves"
KNULLI_KEY = "global.retroarch.network_cmd_enable"


def command(cmd: str, answer: bool = False, timeout: float = 2.0, host: str = "127.0.0.1", port: int = PORT):
    """Send one command; its answer (one line) when `answer`, else "". None when it couldn't be sent or nothing came back."""
    import socket                               # (here, not at the top: the watcher imports this module inside the tap wait)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(timeout)
            s.sendto(cmd.encode(), (host, port))
            if not answer:
                return ""
            data, _ = s.recvfrom(4096)
            return data.decode("utf-8", "replace").strip()
    except OSError:
        return None


def playing() -> bool:
    """RetroArch answers and has a game."""
    got = command("GET_STATUS", answer=True, timeout=1.0)
    return bool(got) and " PLAYING " in f" {got} "


def newest_state(system: str, rom: str, saves: str = SAVES):
    """The newest `<rom>.state` / `.stateN` file (not .png, not .auto) and its time, or None."""
    stem = os.path.splitext(os.path.basename(rom or ""))[0]
    folder = os.path.join(saves, system or "")
    if not stem or not os.path.isdir(folder):
        return None
    pattern = re.compile(re.escape(stem) + r"\.state\d*$")
    best = None
    for name in os.listdir(folder):
        if pattern.match(name):
            try:
                t = os.path.getmtime(os.path.join(folder, name))
            except OSError:
                continue
            if best is None or t > best[1]:
                best = (name, t)
    return best


def slots(system: str, rom: str, saves: str = SAVES) -> list:
    """[(slot, file time)] of this game's states, by slot: `<rom>.state` is slot 0, `<rom>.stateN` slot N (RetroArch's names)."""
    stem = os.path.splitext(os.path.basename(rom or ""))[0]
    folder = os.path.join(saves, system or "")
    if not stem or not os.path.isdir(folder):
        return []
    pattern = re.compile(re.escape(stem) + r"\.state(\d*)$")
    out = []
    for name in os.listdir(folder):
        m = pattern.match(name)
        if m:
            try:
                out.append((int(m.group(1) or 0), os.path.getmtime(os.path.join(folder, name))))
            except (OSError, ValueError):
                pass
    return sorted(out)


INFO_DIRS = ("/usr/share/libretro/info", "/usr/lib/libretro", "/userdata/system/configs/retroarch/cores")


def core_has_states(core_path: str, info_dirs=INFO_DIRS) -> bool:
    """The running core can save states (its .info: `savestate = "true"`, or a savestate_features line other than "null"). A core
    whose .info can't be found counts as able (RetroArch's own default; the menu then simply tries)."""
    name = os.path.splitext(os.path.basename(core_path or ""))[0]
    if not name:
        return True
    for d in info_dirs:
        path = os.path.join(d, name + ".info")
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        values = {}
        for line in text.splitlines():
            key, eq, value = line.partition("=")
            if eq:
                values[key.strip()] = value.strip().strip('"').lower()
        if values.get("savestate") == "false":
            return False
        if values.get("savestate") == "true":
            return True
        feats = values.get("savestate_features")
        return feats not in ("null", "")
    return True


# How RetroArch is asked for a slot (SP read of RetroArch 1.22.2's commands, 2026-12-01): it has LOAD_STATE_SLOT n, but no
# SAVE_STATE_SLOT, GET_STATE_SLOT or SET_STATE_SLOT; only STATE_SLOT_PLUS / MINUS move the slot it saves into, and it never says
# which slot it is on (the user's own MENU + D-pad Up / Down move it too). So a save first steps the slot down past the lowest
# (RetroArch stops at -1, "auto"), then up: with Knulli's incremental savestates (savestate_auto_index = true) its SAVE_STATE
# moves one up before it saves, so the steps stop one below `slot`; without them it saves into the slot it is on.
#
# How RetroArch 1.22.2 takes them (its source, read 2026-12-04 after G3c wrote slot 3 for slot 1): every frame it reads all the
# commands that came, and a bare STATE_SLOT_PLUS / STATE_SLOT_MINUS / SAVE_STATE is only a key "held" for that one frame,
# counted on a new press (runloop_check_state: old_slot_increase ...). Several sent at once, or in two frames in a row, are ONE
# press; PLUS and MINUS in the same frame: PLUS wins. So each step is sent alone, then STEP_S with none (a frame without the
# key: a release), and only then the next one. LOAD_STATE_SLOT n has its slot with it and runs at once.
DOWN_EXTRA = 3                 # MINUS steps past the highest slot known, for a slot moved with the hotkeys meanwhile
STEP_S = 0.075                 # between two steps: at least one whole frame with none, for a game down to ~27 frames a second
SAVE_CHECK_S = 5.0             # after SAVE_STATE: how long to look for the state file it wrote
CONFIGS = ("/userdata/system/configs/retroarch/retroarchcustom.cfg",)    # Knulli's, when RetroArch's own --config isn't seen


def save_to(slot: int, top: int = 0, auto_index: bool = True) -> list:
    """The commands that save into `slot` (top = the highest slot that may be current: the game's highest state, or more;
    auto_index = RetroArch's savestate_auto_index, Knulli's "incremental savestates"). Send them with send_paced."""
    up = int(slot) if auto_index else int(slot) + 1        # from -1: one below (SAVE_STATE adds one), or the slot itself
    return ["STATE_SLOT_MINUS"] * (max(int(top), int(slot)) + 1 + DOWN_EXTRA) + ["STATE_SLOT_PLUS"] * up + ["SAVE_STATE"]


def wait(seconds: float) -> None:
    """The pause between steps (a fake RetroArch in the tests has its own, on its own clock)."""
    time.sleep(seconds)


def send_paced(ra, cmds: list, step: float = STEP_S) -> bool:
    """Send `cmds` one by one with `step` between them (RetroArch counts a step only on a new press). True when all went."""
    pause = getattr(ra, "wait", wait)
    sent = True
    for i, c in enumerate(cmds):
        if i:
            pause(step)
        sent = ra.command(c) is not None and sent
    return sent


def auto_index(configs, default: bool = True) -> bool:
    """savestate_auto_index from RetroArch's config files (--config, then each --appendconfig: the last one that sets it wins).
    `default` when none says (Knulli turns it on unless "incremental savestates" is off)."""
    got = None
    for path in configs:
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    key, eq, value = line.partition("=")
                    if eq and key.strip() == "savestate_auto_index":
                        got = value.strip().strip('"').lower() == "true"
        except OSError:
            continue
    return default if got is None else got


def config_value(configs, key: str, default: str = "") -> str:
    """One setting from RetroArch's config files (the last file that sets it wins), unquoted, lower case."""
    got = None
    for path in configs:
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    k, eq, value = line.partition("=")
                    if eq and k.strip() == key:
                        got = value.strip().strip('"').lower()
        except OSError:
            continue
    return default if got is None else got


# Rewind (owner's pick A, 2026-12-18). RetroArch's network REWIND is "one frame when sent as a command" (command.h): each one steps
# back one stored state (rewind_granularity frames; Knulli sets 2). So "10 seconds" = 10 * 60 / 2 commands, one a frame: the game
# plays backwards for as long as holding MENU + Left would. Knulli turns rewind on only for systems not in its systemNoRewind.
from ..emu_rows import NO_REWIND    # noqa: E402 - Knulli never rewinds these (configgen systemNoRewind)
FRAME_S = 1 / 60


def rewind_on(configs) -> bool:
    return config_value(configs, "rewind_enable", "false") == "true"


def rewind_steps(seconds: float, configs=()) -> int:
    try:
        gran = max(1, int(config_value(configs, "rewind_granularity", "1") or 1))
    except ValueError:
        gran = 1
    return max(1, round(seconds * 60 / gran))


def rewind(ra, steps: int, stop=None, step: float = FRAME_S) -> int:
    """Send `steps` REWIND commands, one a frame; ends early when `stop()` says so (the menu opened again). Returns how many went."""
    pause = getattr(ra, "wait", wait)
    sent = 0
    for i in range(int(steps)):
        if stop is not None and stop():
            break
        if i:
            pause(step)
        if ra.command("REWIND") is None:
            break
        sent += 1
    return sent


def config_paths(argv: list) -> list:
    """RetroArch's config files from its command line: --config / -c, then --appendconfig (several, "|" between them)."""
    out, more = [], []
    for i, a in enumerate(argv[:-1]):
        if a in ("--config", "-c"):
            out.append(argv[i + 1])
        elif a == "--appendconfig":
            more += [p for p in argv[i + 1].split("|") if p]
    return (out or [p for p in CONFIGS if os.path.exists(p)]) + more


def state_files(system: str, rom: str, saves: str = SAVES) -> dict:
    """slot -> (size, mtime in ns) of this game's state files (`<rom>.state` = slot 0, `.stateN`; not .png, not .auto)."""
    stem = os.path.splitext(os.path.basename(rom or ""))[0]
    folder = os.path.join(saves, system or "")
    out = {}
    if not stem or not os.path.isdir(folder):
        return out
    pattern = re.compile(re.escape(stem) + r"\.state(\d*)$")
    for name in os.listdir(folder):
        m = pattern.match(name)
        if m:
            try:
                st = os.stat(os.path.join(folder, name))
            except OSError:
                continue
            out[int(m.group(1) or 0)] = (st.st_size, st.st_mtime_ns)
    return out


def written_slots(ra, system: str, rom: str, before: dict, saves: str = SAVES, limit: float = SAVE_CHECK_S,
                  step: float = 0.1) -> list:
    """The slots whose state file is new or changed since `before` (what SAVE_STATE wrote), looked for up to `limit` s; [] if
    none. A light check while the game runs: one folder listing every `step`, only until the file is there."""
    pause = getattr(ra, "wait", wait)
    looks = max(0, round(limit / step))
    for i in range(looks + 1):
        if i:
            pause(step)
        changed = sorted(n for n, v in state_files(system, rom, saves).items() if before.get(n) != v)
        if changed:
            return changed
    return []


def load_from(slot: int, top: int = 0) -> list:
    return [f"LOAD_STATE_SLOT {int(slot)}"]


def age_words(when, now: float | None = None) -> str:
    """"None yet" / "Just now" / "12 min ago" / "3 h ago" / "2 days ago"."""
    if when is None:
        return "None yet"
    secs = max(0.0, (time.time() if now is None else now) - when)
    if secs < 60:
        return "Just now"
    if secs < 3600:
        return f"{int(secs // 60)} min ago"
    if secs < 86400:
        return f"{int(secs // 3600)} h ago"
    days = int(secs // 86400)
    return f"{days} day ago" if days == 1 else f"{days} days ago"
