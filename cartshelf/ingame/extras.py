"""CartShelf's side of the in-game menu's stage 3 (owner 2026-12-01: "pulling up a minimized view of their achievements"; picks: C
tabs, the RA refresh only when the Achievements tab opens; then "I just want the first 2 tabs": no This game tab).

Before a game (`game_data`, CartShelf has everything loaded): the game's achievements (RetroAchievements from CartShelf's own cache;
a port's achievements.json), into <data>/ingame/game.json with the name line (kit.prepare writes it). The watcher never writes
CartShelf's own files: a newer RA answer it leaves in ach-fresh.json, and CartShelf saves it when it is back (`apply_changes`, from
App._game_ended: both "While playing" modes; one writer). changes.json (the This game tab's edits, fe55035 only) is still applied
once if one was left behind.
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

log = logging.getLogger(__name__)

CHANGES = "changes.json"
FRESH = "ach-fresh.json"


def _folder(data_dir) -> Path:
    from . import kit
    return kit.folder(data_dir)


def achievements(app, game):
    """The game's achievements for the mini view, or None: {"source": "port" | "ra", "items": [...], "note", ...}."""
    if getattr(getattr(game, "system", None), "id", "") == "ports":
        return _port(app, game)
    return _ra(app, game)


NOT_COPIED = {"source": "port", "items": [], "status": "not_copied"}


def _port(app, game):
    """A port's achievements as the This game page finds them (port_menus: our own ports and PortMaster's, by port.json, with
    the game's own new unlocks recorded first). A port CartShelf knows without a list yet: status "not_copied" (the tab says to
    use CartShelf Helper; owner 2026-12-02). None: nothing known for it."""
    from .. import port_achievements as pa, port_menus
    script = Path(str(getattr(game, "path", "") or "")).name
    try:
        data = port_menus.load(game)
        folder = port_menus.where(game)[2] if data is not None else None
    except Exception as exc:       # noqa: BLE001
        log.warning("in-game menu: port achievements not read: %s", exc)
        return None
    rows = pa.rows(data) if data else []
    if not rows:
        return dict(NOT_COPIED) if data is not None or script in pa.PORTS else None
    items = []
    for r in rows:
        t = r.get("t")
        icon = str(folder / pa.ICONS / r["icon"]) if folder is not None and r.get("icon") else ""
        items.append({"id": r["api"], "title": r["title"], "desc": "" if r.get("hidden") and t is None else r["description"],
                      "earned": t is not None, "date": time.strftime("%Y-%m-%d", time.localtime(t)) if t else "",
                      "pct": r.get("pct"), "icon": icon})
    steam = sum(1 for r in rows if r.get("where") == "steam")
    sp = sum(1 for r in rows if r.get("where") == "sp")
    note = "  ·  ".join(w for w in (f"{steam} from Steam" if steam else "", f"{sp} on this SP" if sp else "") if w)
    return {"source": "port", "items": items, "note": note}


def _ra(app, game):
    from .. import ra_menus, ra_progress
    active = ra_progress._active
    if active is None:
        return None
    rid = active.ra_id(getattr(game, "key", ""))
    if rid is None:
        return _why_none(active, game)
    user = ra_menus.web_user(app)                  # as the RA pages: accounts.json ra_user, else Knulli's user name (the SP)
    detail = ra_progress.RAStore(app.cfg.data_dir).load_game(user, rid) if user else {}
    items = [{"id": str(a.get("id")), "title": a.get("title", ""), "desc": a.get("description", ""), "earned": bool(a.get("earned")),
              "date": str(a.get("earned") or "")[:10], "hard": bool(a.get("hardcore")), "points": a.get("points")}
             for a in (detail.get("achievements") or []) if isinstance(a, dict)]
    return {"source": "ra", "items": items, "ra_id": rid, "user": user, "fetched_at": detail.get("fetched_at"),
            "accounts": str(ra_menus.accounts_path(app))}


WHY = {"wrong_version": "wrong_version", "unsupported": "cant_check", "error": "cant_check", "pending": "not_checked",
       "no_list": "no_list"}            # why_none's status -> the tab's line (kit.WHY_WORDS); no_set / off: None ("No achievements")


def _why_none(active, game):
    """No RA game for this file: say why on the tab (owner 2026-12-18, Mario vs. Donkey Kong (USA) has none because RA supports
    only the Europe file). source "ra_why": the watcher fetches nothing for it; ach["words"] is drawn into game.kit (kit.prepare), else the tab falls back
    to "No achievements". None = "No achievements" (RA has no game of that name, or RA isn't set up)."""
    sys_id = getattr(getattr(game, "system", None), "id", "") or ""
    why = active.why_none(getattr(game, "key", ""), sys_id, getattr(game, "path", "") or "", getattr(game, "title", "") or "")
    status = WHY.get(why.get("status"))
    if status is None:
        return None
    from . import kit
    words = kit.wrong_version_words(why.get("versions") or []) if status == "wrong_version" else kit.WHY_WORDS[status]
    return {"source": "ra_why", "items": [], "status": status, "words": words}


def game_data(app, game) -> dict:
    """Everything stage 3 needs, for game.json. Never raises (a plainer menu, never a failed launch)."""
    out = {"key": getattr(game, "key", "")}
    try:
        from .. import motion
        out["animate"] = motion.level(app.cfg) != "off"     # CartShelf's one Animations setting covers the in-game menu (owner)
    except Exception:              # noqa: BLE001 - as On
        out["animate"] = True
    out["clock_24h"] = getattr(app.cfg, "clock_24h", True) is not False   # the in-game clock as the shelves' (owner's pick A)
    try:                           # the Controls tab and the button layer (controls.py; owner 2026-12-17)
        from . import controls
        sysm = getattr(game, "system", None)
        out["controls"] = controls.for_game(app.cfg.data_dir, out["key"], getattr(sysm, "id", ""), getattr(sysm, "name", ""),
                                            str(getattr(game, "path", "") or ""))
        controls.write_port_file(out["controls"])      # (a port with hold rows: its file as the store says, before it starts)
    except Exception as exc:       # noqa: BLE001 - no layer, the game's own buttons
        log.warning("in-game menu: controls not prepared: %s", exc)
    try:                           # Settings / Shortcuts tabs (owner 2026-12-18): what runs it, its rows (emu_rows) and level names
        out["settings"] = settings_data(app, game)
    except Exception as exc:       # noqa: BLE001 - the menu without those two tabs
        log.warning("in-game menu: settings not prepared: %s", exc)
    try:
        out["ach"] = achievements(app, game)
    except Exception as exc:       # noqa: BLE001
        log.warning("in-game menu: This game / achievements not prepared: %s", exc)
    return out


def settings_data(app, game) -> dict | None:
    """{"sid", "short", "file", "ra", "rows"}: None for ports (owner 2026-12-18: Controls only) and games CartShelf doesn't run
    through Knulli (a PC's own, demo games)."""
    from .. import emu_rows
    sysm = getattr(game, "system", None)
    sid = getattr(sysm, "id", "")
    if not sid or sid == "ports" or getattr(game, "demo", False) or getattr(game, "path", None) is None:
        return None
    conf, cores, file = app.device.conf, app.device.cores(), game.path.name
    return {"sid": sid, "short": getattr(sysm, "short", sid), "file": file,
            "ra": emu_rows.is_retroarch(conf, cores, sid, file), "rows": emu_rows.spec(conf, cores, sid, file),
            "ds": emu_rows.emulator(conf, cores, sid, file) == "advanced_drastic",      # DraStic's own shortcuts (drastic_keys)
            "sys_rows": emu_rows.spec(conf, cores, sid, "")}


# -- back in CartShelf ------------------------------------------------------------------------------------------------------------

def _game(app, key: str):
    for games in (getattr(app, "library", None) or {}).values():
        for g in games:
            if g.key == key:
                return g
    return None


def apply_changes(app) -> list:
    """What the menu changed during the game, applied once (then the files go). Returns what was done, for the log."""
    from .. import handoff
    done = []
    d = _folder(app.cfg.data_dir)
    path = d / CHANGES
    try:
        ch = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        ch = None
    if isinstance(ch, dict):
        try:
            path.unlink()
        except OSError:
            pass
        game = _game(app, str(ch.get("key", "")))
        if game is not None:
            if isinstance(ch.get("favorite"), bool):
                app.set_favorite(game, ch["favorite"])
                done.append("favorite")
            if ch.get("while") in ("", "exit", "stay"):
                handoff.set_game(app.cfg, game, ch["while"])
                done.append("while playing")
            if isinstance(ch.get("emulator"), str):
                try:
                    from .. import menus
                    item = menus.game_emulator(app, game).items[0]
                    if item.kind == "choice" and item.set and any(str(v) == ch["emulator"] for v, _ in item.options):
                        item.set(ch["emulator"])
                        done.append("emulator")
                except Exception as exc:       # noqa: BLE001
                    log.warning("in-game menu: emulator not changed: %s", exc)
    fresh = d / FRESH
    try:
        got = json.loads(fresh.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        got = None
    if isinstance(got, dict):
        try:
            fresh.unlink()
        except OSError:
            pass
        try:
            from .. import ra_menus, ra_progress
            user = ra_menus.web_user(app)
            if user and str(got.get("user", "")).lower() == user.lower() and isinstance(got.get("achievements"), list):
                ra_progress.RAStore(app.cfg.data_dir).save_game(user, int(got["ra_id"]), str(got.get("title", "")),
                                                                got["achievements"])
                done.append("achievements")
        except Exception as exc:       # noqa: BLE001
            log.warning("in-game menu: achievements not saved: %s", exc)
    if done:
        log.info("in-game menu changes applied: %s", ", ".join(done))
    return done
