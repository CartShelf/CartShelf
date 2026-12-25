"""Cart Editor > Label: the column's small pictures, made on a thread (SP 4 and SP 5, 2026-12-24: a press took 28 to 32 ms, one in
twenty over 50, because each picture was opened, cut and scaled in the frame that first showed it).

The frame asks for the ones it shows and a few beside them, nearest first (`want`), and gets the finished ones at its next drawing (`adopt`,
into menu_look's cache, which belongs to the drawing thread). `news`: some are waiting, the still page is to be drawn again."""
from __future__ import annotations

import logging
import threading
import time

import pygame

from . import give_way

log = logging.getLogger(__name__)

NEWS_S = 1.0             # a finished one asks for a drawing this long (a page that covers the column never takes it)
BESIDE = 8               # so many either side of the chosen one are made ahead


def small(src: pygame.Surface, w: int, h: int) -> pygame.Surface:
    k = min(w / src.get_width(), h / src.get_height())
    return pygame.transform.smoothscale(src, (max(1, int(src.get_width() * k)), max(1, int(src.get_height() * k))))


def dimmed(pic: pygame.Surface) -> pygame.Surface:
    pic = pic.copy()
    pic.fill((120, 120, 120), special_flags=pygame.BLEND_RGB_MULT)
    return pic


class Thumbs:
    def __init__(self, st):
        self.st = st
        self.lock = threading.Lock()
        self.todo: list = []             # [(key, choice, w, h)], the next one first
        self.done: list = []             # [(key, picture, dimmed)]
        self.failed: set = set()
        self.running = False
        self.at = float("-inf")          # when the last one was finished

    def want(self, jobs: list) -> None:
        with self.lock:
            ready = {d[0] for d in self.done} | self.failed
            self.todo = [j for j in jobs if j[0] not in ready]
            if self.todo and not self.running:
                self.running = True
                threading.Thread(target=self._work, name="label-thumbs", daemon=True).start()

    def adopt(self, cache: dict) -> None:
        with self.lock:
            done, self.done = self.done, []
        for key, pic, dim in done:
            cache[key] = pic
            cache[key + ("dim",)] = dim

    def news(self) -> bool:
        return bool(self.done) and time.monotonic() - self.at < NEWS_S

    def _work(self) -> None:
        with give_way.working():
            while True:
                with self.lock:
                    if not self.todo:
                        self.running = False
                        return
                    key, choice, w, h = self.todo.pop(0)
                    if any(d[0] == key for d in self.done):
                        continue
                try:
                    pic = small(self.st.make_label(choice), w, h)
                    got = (key, pic, dimmed(pic))
                except Exception as exc:  # noqa: BLE001 - a plain card stays
                    log.warning("a label's small picture not made: %s", exc)
                    with self.lock:
                        self.failed.add(key)
                    continue
                with self.lock:
                    self.done.append(got)
                    self.at = time.monotonic()
