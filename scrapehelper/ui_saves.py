"""CartShelf Helper's "Saves & achievements" tab (2026-12-01, owner: mock-up 1 v2, option A: one Copy button per game).

The data and the work are in gamedata.py; this file only draws. Workers never touch Tk: they leave UI updates in the
window's inbox (Window.poll runs them). Clicks: the tab (1), Copy to SP card (2). No pop-ups: a newer SP save is said
in amber on the row before the click, and Undo appears on the row after it.
"""
from __future__ import annotations

import base64
import io
import logging
import os
import threading
import tkinter as tk
from tkinter import ttk

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame  # noqa: E402

from cartshelf import one_pixel  # noqa: E402,F401 - the guard round pygame's smoothscale (tests/test_one_pixel.py)

from . import achimport, gamedata  # noqa: E402

log = logging.getLogger(__name__)

TITLE = ("Your PC games that are also on the SP card",
         "Copy a game's save and its Steam achievements onto the card, then play on.")
INFO = ("Read only from this PC: the game's own save folder and Steam's saved achievement list for that one game. No "
        "Steam sign-in, no password, and your Steam account number is never shown or saved. The SP's own save is kept "
        "as a backup first, so Undo puts it back. Rarity comes from Steam's public player statistics (only the game's "
        "number is asked for). Nothing is ever sent to Steam: achievements earned on the SP stay on the SP.")
COVER = (52, 78)


def cover_image(path, size=COVER):
    """Steam's own cover for the game (its library cache), as a small Tk picture; None when there is none."""
    if not path:
        return None
    try:
        pic = pygame.image.load(str(path))
        flat = pygame.Surface(pic.get_size(), 0, 24)
        flat.blit(pic, (0, 0))
        small = pygame.transform.smoothscale(flat, size)
        buf = io.BytesIO()
        pygame.image.save(small, buf, "cover.png")
        return tk.PhotoImage(data=base64.b64encode(buf.getvalue()))
    except Exception:                               # a picture never stops the page
        return None


class SavesPage:
    def __init__(self, win):
        self.win = win
        c, px = win.c, win.px
        s = win.settings
        self.frame = ttk.Frame(win.root, style="Bg.TFrame", padding=(20, 10, 20, 14))
        self.rows: list = []
        self.results: dict = {}                     # script -> Copy's result (for Undo)
        self.busy: set = set()
        self.loaded_for = None
        self.images: list = []
        self.v_saves = tk.BooleanVar(value=bool(s["copy_saves"]))
        self.v_ach = tk.BooleanVar(value=bool(s["copy_achievements"]))
        from .ui import FONT

        ttk.Label(self.frame, text=TITLE[0], style="Page.TLabel").pack(anchor="w")
        ttk.Label(self.frame, text=TITLE[1], style="Sub.TLabel").pack(anchor="w", pady=(0, 10))

        card = win._panel(self.frame)
        line = ttk.Frame(card, style="Card.TFrame")
        line.pack(fill="x")
        ttk.Label(line, text="SP card:", style="Dim.TLabel").pack(side="left")
        self.place_l = ttk.Label(line, text="", font=(FONT, 11, "bold"))
        self.place_l.pack(side="left", padx=(8, 12))
        win._link(line, "Change", "", command=self.change_place).pack(side="left")
        ttk.Checkbutton(line, text="Achievements", variable=self.v_ach, command=self._ticks).pack(side="right")
        ttk.Checkbutton(line, text="Saves", variable=self.v_saves, command=self._ticks).pack(side="right", padx=(0, 18))
        ttk.Label(line, text="Copy:", style="Dim.TLabel").pack(side="right", padx=(0, 10))

        self.info_l = ttk.Label(self.frame, text=INFO, style="Sub.TLabel", wraplength=px(1000), justify="left")
        self.info_l.pack(side="bottom", anchor="w", pady=(10, 0))
        holder = ttk.Frame(self.frame, style="Bg.TFrame")
        holder.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(holder, bg=c["bg"], highlightthickness=0, bd=0)
        bar = ttk.Scrollbar(holder, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.list_f = ttk.Frame(self.canvas, style="Bg.TFrame")
        self._win_id = self.canvas.create_window(0, 0, window=self.list_f, anchor="nw")
        self.list_f.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._win_id, width=e.width))
        self.canvas.bind("<MouseWheel>", lambda e: self.canvas.yview_scroll(-1 if e.delta > 0 else 1, "units"))
        self.status_l = ttk.Label(self.list_f, text="", style="Sub.TLabel")

    # -- the place ----------------------------------------------------------------------------------------------------
    def change_place(self):
        """The card is the Art tab's place (one setting): open it there."""
        self.win.show_tab("art")
        self.win.show(1)

    def _ticks(self):
        s = self.win.settings
        s["copy_saves"], s["copy_achievements"] = self.v_saves.get(), self.v_ach.get()
        try:
            s.save()
        except OSError as exc:
            log.info("settings not saved: %s", exc)

    # -- filling --------------------------------------------------------------------------------------------------------
    def show(self):
        place = self.win.place()
        if place is None or getattr(place, "kind", "card") != "card":
            self.place_l.configure(text="none found")
            self._message("Put the SD card in this PC, or choose it on the Art tab (Change).")
            return
        self.place_l.configure(text=str(place.label or place.root))
        if self.loaded_for == str(place.root):
            return
        self.loaded_for = str(place.root)
        self._message("Looking for your games...")
        threading.Thread(target=self._collect, args=(place.root,), daemon=True).start()

    def _steam_root(self):
        from cartshelf.pc import steam
        return steam.find_root()

    def _collect(self, card_root):
        steam_root = self._steam_root()
        if steam_root is None:
            self.win._inbox.append(lambda: self._message("Steam isn't on this PC, so there is nothing to copy."))
            return
        try:
            rows = gamedata.collect(card_root, steam_root)
        except Exception as exc:                    # the page says it; the log has the type only
            log.info("saves page: %s", type(exc).__name__)
            rows, err = None, "Couldn't read the card."
        else:
            err = ""
        self.win._inbox.append(lambda: self._fill(card_root, steam_root, rows, err))

    def _message(self, text):
        for w in self.list_f.winfo_children():
            if w is not self.status_l:
                w.destroy()
        self.status_l.configure(text=text)
        self.status_l.pack(anchor="w", pady=10)

    def _fill(self, card_root, steam_root, rows, err):
        self.card_root, self.steam_root = card_root, steam_root
        if err or rows is None:
            self._message(err or "Couldn't read the card.")
            return
        if not rows:
            self._message("None of the ports on this card is one of your Steam games on this PC.")
            return
        self.status_l.pack_forget()
        self.rows = rows
        self.images = []
        for w in self.list_f.winfo_children():
            if w is not self.status_l:
                w.destroy()
        from cartshelf.pc import steam
        for row in rows:
            pic = cover_image(steam.cover(steam_root, str(row.appid))) if row.appid else None
            self.images.append(pic)
            self._row(row, pic)

    def _row(self, row, pic):
        win, c = self.win, self.win.c
        f = win._panel(self.list_f, fill="x")
        row.widget = f
        if pic is not None:
            tk.Label(f, image=pic, bg=c["panel"], bd=0).pack(side="left", padx=(0, 16))
        right = ttk.Frame(f, style="Card.TFrame")
        right.pack(side="right")
        text = ttk.Frame(f, style="Card.TFrame")
        text.pack(side="left", fill="x", expand=True)
        ttk.Label(text, text=row.title, style="Big.TLabel").pack(anchor="w")
        words, amber = gamedata.save_words(row)
        ttk.Label(text, text=words, style="Why.TLabel" if amber else "TLabel").pack(anchor="w", pady=(4, 0))
        ach = ttk.Frame(text, style="Card.TFrame")
        ach.pack(anchor="w", pady=(2, 0))
        ttk.Label(ach, text=gamedata.achievement_words(row), style="Dim.TLabel").pack(side="left")
        if row.rarity_old and row.script not in self.busy:
            win._link(ach, "Refresh rarity", "", command=lambda r=row: self.refresh(r)).pack(side="left", padx=(10, 0))
        if row.appid is None:
            self._pick_line(text, row)
        self._buttons(right, row)

    def _pick_line(self, parent, row):
        line = ttk.Frame(parent, style="Card.TFrame")
        line.pack(anchor="w", pady=(6, 0))
        names = [f"{n}  ({a})" for a, n in row.candidates]
        box = ttk.Combobox(line, values=names, state="readonly", width=40)
        box.pack(side="left")
        if names:
            box.current(0)
        ttk.Button(line, text="Use this game",
                   command=lambda: self._pick(row, row.candidates[box.current()][0] if names else None)).pack(
            side="left", padx=(8, 0))

    def _buttons(self, parent, row):
        for w in parent.winfo_children():
            w.destroy()
        if row.script in self.busy:
            ttk.Label(parent, text="Working...", style="Head.TLabel").pack()
            return
        done = self.results.get(row.script)
        if done:
            ttk.Button(parent, text="Undo", command=lambda: self.undo(row)).pack(side="right")
            ttk.Label(parent, text=f"✓ Copied {done['when']}", style="Ok.TLabel").pack(side="right", padx=(0, 12))
            return
        can = row.appid is not None and ((self.v_saves.get() and row.can_save and row.pc_save) or
                                         (self.v_ach.get() and row.total))
        ttk.Button(parent, text="Copy to SP card", style="Go.TButton", command=lambda: self.copy(row),
                   state="normal" if can else "disabled").pack()

    def _redraw(self):
        self._fill(self.card_root, self.steam_root, self.rows, "")

    # -- actions (each in a worker thread) ------------------------------------------------------------------------------
    def copy(self, row):
        if row.script in self.busy:
            return
        self.busy.add(row.script)
        self._redraw()
        saves_on, ach_on = self.v_saves.get(), self.v_ach.get()

        def work():
            try:
                res, err = gamedata.copy(row, self.card_root, self.steam_root, saves_on, ach_on), ""
                gamedata._fill(row, self.card_root, self.steam_root, None, None)
            except Exception as exc:
                log.info("copy for %s: %s", row.title, type(exc).__name__)
                res, err = None, f"Couldn't copy {row.title}: {exc}"

            def done():
                self.busy.discard(row.script)
                if res is not None:
                    self.results[row.script] = res
                self._redraw()
                if err:
                    self.status_l.configure(text=err)
                    self.status_l.pack(anchor="w", pady=10)
            self.win._inbox.append(done)
        threading.Thread(target=work, daemon=True).start()

    def undo(self, row):
        res = self.results.pop(row.script, None)
        if not res:
            return
        try:
            gamedata.undo(row, self.card_root, res)
            gamedata._fill(row, self.card_root, self.steam_root, None, None)
        except (OSError, ValueError) as exc:
            log.info("undo for %s: %s", row.title, type(exc).__name__)
        self._redraw()

    def refresh(self, row):
        self.busy.add(row.script)
        self._redraw()

        def work():
            achimport.refresh_rarity(row.folder, row.appid)
            gamedata._fill(row, self.card_root, self.steam_root, None, None)

            def done():
                self.busy.discard(row.script)
                self._redraw()
            self.win._inbox.append(done)
        threading.Thread(target=work, daemon=True).start()

    def _pick(self, row, appid):
        if appid is None:
            return
        gamedata.pick(row, appid, self.card_root, self.steam_root)
        self._redraw()
