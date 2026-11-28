"""Resume / Start over (owner approved the idea 2026-11-22; our own design, nothing copied from MinUI).

Knulli facts (checked read-only on the SP, 2026-11-22, notes: sp-savestates-check-2026-11-22.md):
  * With `global.autosave=1` (or `<system>.autosave=1`) RetroArch saves a state when the game closes and loads it
    at the next start: /userdata/saves/<system>/<rom stem>.state.auto (+ `.state.auto.png`, the picture the
    emulator took), next to the .srm. Absent key = off.
  * `emulatorlauncher -autosave 0|1` overrides that for one launch (libretroConfig sets savestate_auto_save and
    savestate_auto_load together, so -autosave 0 would NOT save on exit either).

So:
  Resume      = launch with `-autosave 1`: loads the state, saves again on exit.
  Start over  = MOVE the state (and its picture) aside as `<name>.state.auto.old-YYYYMMDD-HHMMSS[.png]` (only the
                3 newest sets per game are kept; older .old-* sets are removed, nothing else ever), then launch with `-autosave 1`: nothing to load, a new state is saved on
                exit. If the move fails the game is NOT started and a message says why.
  Switch off  = `global.autosave` removed / 0: no prompt, launches exactly as before.

The app (UI session) only wires:   prompt = resume.check(cfg, conf, game)          -> ResumePrompt | None
                                   prompt.handle(action) -> None | "resume" | "start_over" | "cancel"
                                   prompt.draw(canvas)
                                   resume.apply(cmd, choice, prompt) -> (cmd, error)   (moves the state for start over)
                                   resume.autosave_on(conf) / resume.set_autosave(conf, on)   (the menu switch)
Everything is drawn in the handheld's units through scale.px().
"""
from __future__ import annotations

import logging
import re
import time
from pathlib import Path

import pygame

from . import scale
from .art import font, text
from .scale import px as Px

log = logging.getLogger(__name__)

DEVICE_SAVES = Path("/userdata/saves")
STATE_SUFFIX = ".state.auto"
KEEP_BACKUPS = 3              # newest .old-<timestamp> sets kept per game (owner, 2026-11-22)
MIN_STATE_BYTES = 16          # an empty / stub file is not a save

RESUME, START_OVER, CANCEL = "resume", "start_over", "cancel"
CHOICES = (RESUME, START_OVER)
LABELS = {RESUME: "Resume", START_OVER: "Start over"}


# -- the switch (batocera.conf / knulli.conf via device.BatoceraConf) ---------------------------------------------

def autosave_on(conf, system_id: str | None = None) -> bool:
    """Is auto save / load on? The system's own key wins over the global one; absent = off (Batocera's default)."""
    for key in ((f"{system_id}.autosave",) if system_id else ()) + ("global.autosave",):
        value = (conf.get(key) or "").strip().lower()
        if value in ("1", "true", "yes", "on"):
            return True
        if value in ("0", "false", "no", "off"):
            return False
    return False


def set_autosave(conf, on: bool) -> None:
    """The global switch. Per-system overrides are left alone (Game Settings > Per-system settings owns those)."""
    conf.set("global.autosave", "1" if on else "0")


# -- finding the state ---------------------------------------------------------------------------------------------

def saves_dir(cfg) -> Path:
    from .profiles import PROFILES
    prof = PROFILES.get(getattr(cfg, "profile", None) or "")
    if prof is not None and prof.device:
        return DEVICE_SAVES
    return Path(cfg.data_dir) / "saves"      # the PC dev run: dev_data/saves


def state_path(saves: Path, game) -> Path:
    return Path(saves) / game.system.id / (Path(game.path).stem + STATE_SUFFIX)


class SavedState:
    def __init__(self, path: Path, mtime: float, size: int):
        self.path = Path(path)
        self.mtime = mtime
        self.size = size

    @property
    def picture(self) -> Path:
        return self.path.with_name(self.path.name + ".png")


def find_state(saves: Path, game) -> SavedState | None:
    path = state_path(saves, game)
    try:
        st = path.stat()
    except OSError:
        return None
    if not path.is_file() or st.st_size < MIN_STATE_BYTES:
        return None
    return SavedState(path, st.st_mtime, st.st_size)


def eligible(cfg, game) -> bool:
    """Only emulatorlauncher games have states: not store links, PortMaster scripts or the PC emulator table."""
    from .launcher import _launcher_kind
    if getattr(game, "uri", None) or Path(game.path).suffix.lower() == ".sh":
        return False
    if game.system.id == "ports":
        return False
    return _launcher_kind(cfg) == "emulatorlauncher"


def age_words(mtime: float, now: float | None = None) -> str:
    """'just now', '5 minutes ago', '3 hours ago', 'yesterday', '4 days ago', '3 weeks ago', '2 months ago'."""
    secs = max(0.0, (time.time() if now is None else now) - mtime)
    if secs < 90:
        return "just now"
    mins = int(secs // 60)
    if mins < 60:
        return f"{mins} minutes ago"
    hours = mins // 60
    if hours < 24:
        return f"{hours} hour{'s' if hours != 1 else ''} ago"
    days = hours // 24
    if days == 1:
        return "yesterday"
    if days < 14:
        return f"{days} days ago"
    if days < 60:
        return f"{days // 7} weeks ago"
    return f"{days // 30} months ago"


def check(cfg, conf, game, now: float | None = None) -> "ResumePrompt | None":
    """The prompt to show before launching `game`, or None (switch off, no state, or a game without states)."""
    if not eligible(cfg, game) or not autosave_on(conf, game.system.id):
        return None
    state = find_state(saves_dir(cfg), game)
    if state is None:
        return None
    return ResumePrompt(game.title, state, now)


# -- start over: move aside, never delete --------------------------------------------------------------------------

def move_aside(state: SavedState, now: float | None = None) -> Path:
    """Rename the state (and its picture) to `.old-YYYYMMDD-HHMMSS`; returns the new state path. Never overwrites:
    a name already taken gets -2, -3 ... Raises OSError when the move fails (then nothing was changed)."""
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(time.time() if now is None else now))
    target = state.path.with_name(f"{state.path.name}.old-{stamp}")
    n = 1
    while target.exists() or target.with_name(target.name + ".png").exists():
        n += 1
        target = state.path.with_name(f"{state.path.name}.old-{stamp}-{n}")
    pic, pic_target = state.picture, target.with_name(target.name + ".png")
    state.path.rename(target)
    if pic.exists():
        try:
            pic.rename(pic_target)
        except OSError:
            target.rename(state.path)      # undo: keep the pair together
            raise
    return target


def prune_backups(state_path: Path, keep: int = KEEP_BACKUPS) -> list:
    """Remove all but the `keep` newest `<state>.old-YYYYMMDD-HHMMSS[-N]` sets (state + its .png) next to
    `state_path`. Only files whose whole name matches that pattern are ever touched: never the live state, the .srm
    or anything else. Returns the removed paths; a file that can't be removed is skipped (and logged)."""
    state_path = Path(state_path)
    pat = re.compile(re.escape(state_path.name) + r"\.old-(\d{8}-\d{6})(?:-(\d+))?(\.png)?\Z")
    sets: dict = {}
    try:
        names = list(state_path.parent.iterdir())
    except OSError:
        return []
    for f in names:
        m = pat.match(f.name)
        if m and f.is_file():
            sets.setdefault((m.group(1), int(m.group(2) or 1)), []).append(f)
    removed = []
    for key in sorted(sets, reverse=True)[max(0, keep):]:
        for f in sets[key]:
            try:
                f.unlink()
                removed.append(f)
            except OSError as exc:
                log.warning("backup %s not removed: %s", f.name, exc)
    return removed


def apply(cmd: list, choice: str, prompt: "ResumePrompt", now: float | None = None) -> tuple:
    """The launch command for the chosen answer -> (cmd, error). error is a message (and cmd is None) when
    Start over couldn't move the old save aside: the game must then not start."""
    if choice == START_OVER:
        try:
            move_aside(prompt.state, now)
            prune_backups(prompt.state.path)
        except OSError as exc:
            log.warning("start over: could not move %s aside: %s", prompt.state.path.name, exc)
            return None, "Couldn't set your save aside, so nothing was started."
    return with_autosave(cmd), None


def with_autosave(cmd: list) -> list:
    """`-autosave 1` right after emulatorlauncher (the controller args go there too); other launches unchanged."""
    cmd = list(cmd)
    if cmd and Path(cmd[0]).name == "emulatorlauncher" and "-autosave" not in cmd:
        cmd[1:1] = ["-autosave", "1"]
    return cmd


# -- the page ------------------------------------------------------------------------------------------------------

INK = (24, 24, 30)
PANEL = (34, 36, 48)
EDGE = (84, 88, 104)
CREAM = (244, 238, 224)
GREY = (170, 172, 182)
GOLD = (236, 190, 70)
BLUE = (88, 150, 230)


class ResumePrompt:
    def __init__(self, title: str, state: SavedState, now: float | None = None):
        self.title = title
        self.state = state
        self.when = age_words(state.mtime, now)
        self.index = 0                 # Resume is the default: A straight away continues
        self._thumb = None
        self._thumb_done = False

    @property
    def choice(self) -> str:
        return CHOICES[self.index]

    def handle(self, action: str):
        """None while choosing; "resume" / "start_over" / "cancel" when done. B cancels: nothing starts."""
        if action in ("left", "up"):
            self.index = (self.index - 1) % len(CHOICES)
        elif action in ("right", "down"):
            self.index = (self.index + 1) % len(CHOICES)
        elif action in ("a", "start"):
            return self.choice
        elif action == "b":
            return CANCEL
        return None

    def thumb(self, box: tuple):
        """The emulator's own picture of the state, scaled to fit `box`; None when there is none."""
        if not self._thumb_done:
            self._thumb_done = True
            try:
                img = pygame.image.load(str(self.state.picture))
                self._thumb = img.convert() if pygame.display.get_surface() else img
            except (pygame.error, OSError, FileNotFoundError):
                self._thumb = None
        img = self._thumb
        if img is None:
            return None
        w, h = img.get_size()
        k = min(box[0] / w, box[1] / h)
        return pygame.transform.smoothscale(img, (max(1, int(w * k)), max(1, int(h * k))))

    def draw(self, c: pygame.Surface) -> None:
        draw_prompt(c, self)


def draw_prompt(c: pygame.Surface, prompt: ResumePrompt) -> None:
    """Dim whatever is behind, then a centred card: picture (or a plain tile) left, title / when / two buttons right."""
    W, H = c.get_size()
    veil = pygame.Surface((W, H), pygame.SRCALPHA)
    veil.fill((0, 0, 0, 170))
    c.blit(veil, (0, 0))

    cw, ch = Px(600), Px(250)
    card = pygame.Rect((W - cw) // 2, (H - ch) // 2, cw, ch)
    pygame.draw.rect(c, PANEL, card, border_radius=Px(16))
    pygame.draw.rect(c, EDGE, card, width=max(1, Px(2)), border_radius=Px(16))

    pad = Px(20)
    box = pygame.Rect(card.x + pad, card.y + pad, Px(240), Px(180))
    pygame.draw.rect(c, INK, box, border_radius=Px(8))
    img = prompt.thumb((box.w, box.h))
    if img is not None:
        c.blit(img, img.get_rect(center=box.center))
    else:
        label = text(Px(15), "No picture", GREY)
        c.blit(label, label.get_rect(center=box.center))
    pygame.draw.rect(c, EDGE, box, width=max(1, Px(1)), border_radius=Px(8))

    x = box.right + pad
    right_w = card.right - pad - x
    head = _fit(prompt.title, Px(22), right_w)
    c.blit(text(Px(22), head, CREAM), (x, card.y + pad))
    c.blit(text(Px(15), "Saved " + prompt.when, GREY), (x, card.y + pad + Px(32)))

    by = card.y + pad + Px(76)
    for i, key in enumerate(CHOICES):
        r = pygame.Rect(x, by + i * Px(52), right_w, Px(44))
        chosen = i == prompt.index
        pygame.draw.rect(c, GOLD if chosen else (52, 55, 70), r, border_radius=Px(10))
        word = text(Px(20), LABELS[key], INK if chosen else CREAM)
        c.blit(word, word.get_rect(midleft=(r.x + Px(16), r.centery)))

    note = "Your old save is kept aside." if prompt.choice == START_OVER else "Carry on where you stopped."
    c.blit(text(Px(13), note, GREY), (box.x, box.bottom + Px(14)))
    hint = text(Px(13), "A choose    B back", GREY)
    c.blit(hint, hint.get_rect(bottomright=(card.right - pad, card.bottom - Px(10))))


def _fit(words: str, size: int, width: int) -> str:
    f = font(size)
    if f.size(words)[0] <= width:
        return words
    while len(words) > 1 and f.size(words + "…")[0] > width:
        words = words[:-1]
    return words.rstrip() + "…"
