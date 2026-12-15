"""A fake RetroArch for the PC tests that takes network commands the way RetroArch 1.22.2 really does (its source, read 2026-12-04
after G3c: the menu's Save of slot 1 wrote slot 3 on the SP, because the old fake counted every command):

- once a frame it takes every command that came since the last frame (command_network_poll drains the socket);
- a bare STATE_SLOT_PLUS / STATE_SLOT_MINUS / SAVE_STATE is a key held for that one frame and counts only on a new press: the same
  command in this frame and the frame before is one press (runloop_check_state's old_slot_increase ...);
- PLUS and MINUS in one frame: PLUS wins; the slot runs -1 ("auto") to 999; slot steps come before SAVE in the same frame;
- SAVE_STATE with savestate_auto_index saves into slot + 1 (and stays there), without it into the slot itself;
- LOAD_STATE_SLOT n and SHOW_MSG text run at once.

Time is its own clock: `wait(s)` (what retroarch.send_paced and the watcher use when the RetroArch object has one) runs the frames
in those s. A save writes `<rom>.stateN` (`.state` for 0, `.state.auto` for -1) into `folder`.
"""
from __future__ import annotations

import os


class RealisticRA:
    def __init__(self, folder=None, stem="Game", slot=0, auto_index=True, frame=1 / 60, phase=0.0):
        self.folder, self.stem = folder, stem
        self.slot, self.auto_index, self.frame = slot, auto_index, frame
        self.t, self.next_frame = 0.0, phase          # (phase: where the first frame falls in the first gap)
        self.queue, self.held = [], set()
        self.sent, self.saved, self.loaded, self.messages, self.frames = [], [], [], [], 0

    # -- what the watcher calls ------------------------------------------------------------------------------------------------
    def command(self, cmd, answer=False, timeout=2.0):
        self.sent.append(cmd)
        name, _, arg = cmd.partition(" ")
        if name == "LOAD_STATE_SLOT":
            self.loaded.append(int(arg))
        elif name == "SHOW_MSG":
            self.messages.append(arg)
        elif not arg:
            self.queue.append(name)
        return ""

    def wait(self, seconds):
        end = self.t + seconds
        while self.next_frame <= end:
            self.t = self.next_frame
            self._frame()
            self.next_frame += self.frame
        self.t = end

    @staticmethod
    def save_to(slot, top=0, auto_index=True):
        from cartshelf.ingame import retroarch
        return retroarch.save_to(slot, top, auto_index=auto_index)

    @staticmethod
    def load_from(slot, top=0):
        from cartshelf.ingame import retroarch
        return retroarch.load_from(slot, top)

    # -- one frame -------------------------------------------------------------------------------------------------------------
    def _frame(self):
        self.frames += 1
        now, self.queue = set(self.queue), []
        new = now - self.held
        if "STATE_SLOT_PLUS" in new:
            self.slot = 0 if self.slot >= 999 else self.slot + 1
        elif "STATE_SLOT_MINUS" in new:
            self.slot = max(-1, self.slot - 1)
        if "SAVE_STATE" in new:
            if self.auto_index:
                self.slot += 1
            self.saved.append(self.slot)
            if self.folder:
                suffix = ".auto" if self.slot < 0 else ("" if self.slot == 0 else str(self.slot))
                path = os.path.join(self.folder, f"{self.stem}.state{suffix}")
                with open(path, "ab") as f:                       # (a new or a changed file: size and time change)
                    f.write(b"state %d\n" % self.frames)
        self.held = now
