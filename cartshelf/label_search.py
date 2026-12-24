"""Cart Editor > Label looks for more labels while it is open (owner 2026-12-24). The game's own pictures are there at once; the picker's search
for this ONE game (poster_pick.py, as This game > Download art > Choose a picture) runs behind them, and what fills the label of this shape
with its title whole is added at the end of the column as it comes in, small. Load more closes the column while there are more.

A on a found one gets its full picture, cut to the label (cart_pick.py), and prints it: from then on it is the game's own. Leaving the page
deletes every other one, and so does the next start after a crash (poster_pick.clear_fetched). Art that was there before is never touched."""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

from . import cart_pick, give_way, poster_pick
from .scraper import CARD_FULL

log = logging.getLogger(__name__)

MORE = ("more", None)           # the last tile: Load more


def wanted(app, game) -> bool:
    from .art_menus import can_download
    return bool(app.cfg.data_dir and getattr(game, "path", None) and not getattr(game, "uri", "") and can_download(game))


def cut_dir(app, game) -> Path:
    """In the search's own folder, so it goes with it (a folder: the picker looks at files only)."""
    return poster_pick.fetch_dir(app.cfg.data_dir, game.key) / "cut"


class LabelSearch:
    def __init__(self, st):
        self.st, self.app, self.game = st, st.app, st.game
        flow = self.flow = poster_pick.Flow(None, cart_pick.label_shape(st.game.system.media), st.app.mode)
        flow.cart, flow.game, flow.stage = True, st.game, "art"
        self.names = {}                   # a cut picture -> its type's name
        self.of = {}                      # a cut picture -> the preview it was cut from
        self.shown = []                   # the cut pictures in the column, in order
        self.bad = set()                  # previews that couldn't be cut
        self.cutting = None
        self.putting = None               # (poster_pick._Full, the choice before, the cut picture) of the one picked
        self.taken = set()                # cut pictures that were picked: among the game's own now
        self.made = []                    # pictures kept while this page was open
        self.settled = False              # nothing is on its way any more: every picture that fits is in the column
        self.over = False
        self.told = False                 # the full card was said
        poster_pick._get_more(self.app, flow)

    # -- each frame ------------------------------------------------------------------------------------------------------------------

    def tick(self) -> None:
        flow = self.flow
        poster_pick.poll_flow(self.app, flow)
        if not self.told and CARD_FULL in (flow.note or ""):          # (the page has no line for it: SP 4 2026-12-24, it just found nothing)
            self.told = True
            self.app.notify(CARD_FULL, 6)
        busy = flow.busy or flow.more_from is not None        # (asked first: not busy = the list below is whole)
        done = {*self.of.values(), *self.bad}                # (whole copies: the cutting thread adds to both)
        todo = [c for c in flow.cands if c[1] not in done]
        if todo and (self.cutting is None or not self.cutting.is_alive()):
            self.cutting = threading.Thread(target=self._cut, args=(todo,), name="label-cuts", daemon=True)
            self.cutting.start()
        self._show()
        self.settled = not busy and not todo
        if self.putting is not None and self.putting[0].done:
            full, old, cut = self.putting
            self.putting = None
            self._print(full.cut, old, cut)

    def _cut(self, todo) -> None:
        """Each fitting preview cut to the label, into a file of its own (this thread's work, never a frame's)."""
        folder = cut_dir(self.app, self.game)
        with give_way.working():
            for name, path, _where in todo:
                if self.over:
                    return
                try:
                    data = cart_pick.cut(path, self.flow.shape)
                    folder.mkdir(exist_ok=True)              # (not its parents: gone = the page was left)
                    to = folder / (Path(path).stem + ".jpg")
                    to.write_bytes(data)
                except Exception as exc:
                    log.warning("a label not cut (%s)", type(exc).__name__)
                    self.bad.add(path)
                    continue
                self.names[to] = name
                self.of[to] = path

    def _show(self) -> None:
        """The column's found part: best first as long as the person is on the game's own pictures, then new ones only behind the others."""
        flow, st = self.flow, self.st
        by_preview = {path: cut for cut, path in list(self.of.items())}
        order = [by_preview[c[1]] for c in flow.cands if c[1] in by_preview and by_preview[c[1]] not in self.taken]
        own = len(st.choices) - len(self.shown) - (MORE in st.choices)
        if st.printer >= own:
            there = set(order)
            # (one that a better copy replaced goes, but not from under the frame)
            now = [p for i, p in enumerate(self.shown) if p in there or st.printer == own + i]
            order = now + [p for p in order if p not in now]
        more = flow.more_from is not None or bool(order) and poster_pick.can_load_more(flow)
        if order == self.shown and more == (MORE in st.choices):
            return
        at = st.choices[st.printer] if st.printer < len(st.choices) else None
        self.shown = order
        st.choices = st.choices[:own] + [("alt", p) for p in order] + [MORE] * more
        if at is not None and at != MORE and at in st.choices:
            st.printer = st.choices.index(at)
        st.printer = min(st.printer, len(st.choices) - 1)    # (on Load more: the first new one comes under the frame)

    @property
    def words(self) -> str:
        """Beside the page's spinner, "" when nothing is on its way."""
        if self.putting is not None:
            return "Getting it"
        return "" if self.settled else "Looking for more"

    # -- the presses -----------------------------------------------------------------------------------------------------------------

    def press(self, choice, old) -> bool:
        """A on `choice`; True = it is one of the search's. `old`: the label on the cart now."""
        if choice == MORE:
            if self.flow.more_from is None and self.flow.job is None:
                self.flow.more_from = len(self.flow.cands)
                self.flow.sel = len(self.flow.cands)
                poster_pick._load_more(self.flow)
            return True
        preview = self.of.get(choice[1])
        if preview is None or choice[1] not in self.shown:
            return False
        full = getattr(self.flow.fetched or self.flow.job, "full", {}).get(Path(preview).stem, "")
        self.putting = (poster_pick._Full(full, preview, self.flow.shape), old, choice[1])
        return True

    def _print(self, data: bytes, old, cut, peel: bool = True) -> None:
        """Kept among the game's own pictures and printed on the cart."""
        st, app, game = self.st, self.app, self.game
        try:
            if not data:
                raise OSError("the picture couldn't be opened")
            target = cart_pick.keep(app.cfg.labels_dir, game, data)
        except OSError as exc:
            log.warning("label picture not kept: %s", exc)
            app.notify("That picture couldn't be saved", 4)
            return
        self.made.append(target)
        if not any(c[1] == target for c in game.choices):
            game.choices = (*game.choices, ("alt", target))
        st._set(label=str(target), label_shape=game.system.media)
        self.taken.add(cut)
        found = self.shown = [p for p in self.shown if p != cut]
        st._find_label()                                     # (it is one of the game's own now: the frame goes to it)
        st.choices += [("alt", p) for p in found] + [MORE] * poster_pick.can_load_more(self.flow)
        if peel:
            st.peel, st.paint = (time.monotonic(), old, ("alt", target)), None

    def end(self) -> None:
        """The page is left: only the picture in use stays of what was found here."""
        if self.over:
            return
        self.over = True
        st, app, game = self.st, self.app, self.game
        if self.putting is not None:                         # picked and gone at once: the preview, as it was seen
            full, old, cut = self.putting
            try:
                self._print(full.cut or cut.read_bytes(), old, cut, peel=False)
            except OSError:
                pass
        poster_pick._stop(self.flow)
        poster_pick.drop_fetched(app.cfg.data_dir, game.key)
        used = str(st._own().get("label", ""))
        for p in self.made:
            if str(p) != used:
                p.unlink(missing_ok=True)
                game.choices = tuple(c for c in game.choices if c[1] != p)
        for key in [k for k in st.thumbs if k[0][1] in self.of or k[0] == MORE]:
            del st.thumbs[key]
        from . import menu_look
        for key in [k for k in menu_look._cache if k[:1] == ("editor-thumb",) and k[2][1] in self.of]:
            del menu_look._cache[key]
        st._find_label()


def follow(app) -> None:
    """Each frame while the Cart Editor is open: a search as long as its Label page is."""
    st = app.studio
    search = getattr(st, "search", None)
    if search is not None and (st.page != "printer" or st.game.system.media != search.game.system.media):
        st.search = None
        search.end()
    elif search is not None:
        search.tick()
    elif st.page == "printer" and st.game is not None and not getattr(st, "searched", False):
        st.searched = True                                   # (once for each time the page is opened)
        if wanted(app, st.game):
            st.search = LabelSearch(st)
    if st.page != "printer":
        st.searched = False


def leave(app) -> None:
    """The Cart Editor closes."""
    search = getattr(getattr(app, "studio", None), "search", None)
    if search is not None:
        app.studio.search = None
        search.end()


def words(app) -> str:
    search = getattr(getattr(app, "studio", None), "search", None)
    return search.words if search is not None else ""
