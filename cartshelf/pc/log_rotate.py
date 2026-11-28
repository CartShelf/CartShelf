"""retroshelf.log on the PC: started again at about MOST bytes, the one before kept as retroshelf.log.1 (friend report, 2026-11-28: a friend's  [RENAME-STEP2]
log had grown to many MB). The handheld's log is written as ever (main.py uses this on the PC build only).

Windows can't rename a file another program has open (a virus scanner, an editor, report_zip reading it for a moment): then this run goes on
writing to the same file and tries again after another MOST bytes, so no line is ever lost to a failed turn-over."""
from __future__ import annotations

import logging.handlers
import os

MOST = 1 << 20                     # about 1 MB, then a new file
KEEP = 1                           # retroshelf.log.1: the file before  # RENAME-STEP2


class Handler(logging.handlers.RotatingFileHandler):
    def __init__(self, path, most: int = MOST):
        super().__init__(path, maxBytes=most, backupCount=KEEP, encoding="utf-8")
        self._skip_to = 0          # after a failed turn-over: the size to reach before trying again

    def shouldRollover(self, record) -> int:
        if self.stream is not None and self._skip_to:
            try:
                if self.stream.tell() < self._skip_to:
                    return 0
            except (OSError, ValueError):
                return 0
        return super().shouldRollover(record)

    def doRollover(self) -> None:
        try:
            super().doRollover()
            self._skip_to = 0
        except OSError:
            if self.stream is None:
                self.stream = self._open()
            try:
                self.stream.seek(0, os.SEEK_END)
                self._skip_to = self.stream.tell() + self.maxBytes
            except (OSError, ValueError):
                self._skip_to = 0
                self.maxBytes = 0          # (can't even tell its size: no more turn-overs this run)
