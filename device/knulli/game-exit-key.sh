#!/bin/sh
# CartShelf: a game closed with MENU + START while CartShelf is closed is a normal quit, not an error (owner, 2026-11-30:
# "Hold-key way back"; manager: drop the hold, Knulli's own double press already ends a hung game).
#
# How a game that hangs is ended: Knulli's knulli-softreset, a MENU + START DOUBLE press (its rule BTN_TR+BTN_TL2+ in
# multimedia_keys.conf; on the RG SP's pad START is BTN_TR (311) and MENU BTN_TL2 (312), BTN_START (315) is the R2 trigger).
# With EmulationStation off it runs knulli-es-swissknife --emukill: TERM to every process under the newest emulatorlauncher,
# deepest first, and kill -9 to any still there after about 4 s (SP operator, 2026-11-30). In "Close CartShelf while playing"
# (cartshelf/handoff.py) the start loop's run.sh is that emulatorlauncher, so the loop's wait ends and CartShelf comes back.
#
# What this adds: Knulli's key service also runs this on every MENU + START press. While the start loop waits for a game
# (DATA/handoff/playing, cartshelf-loop.sh) it leaves DATA/handoff/exit-pressed; a game that then ends with an error code
# was closed on purpose (the double press; also an emulator whose own MENU + START exit ends with a code), so the loop
# writes "forced=1" and CartShelf comes back as after a normal quit (play time, no message). Nothing else: no wait,
# no signal, nothing while a game runs unless these keys are pressed, nothing at all when CartShelf is in front.
# Undo: delete system/configs/multimedia_keys.conf (Knulli's own keys come back) or this file (the rules then do nothing).

DATA=${CARTSHELF_DATA:-$(cd "$(dirname "$0")" && pwd)}
H="$DATA/handoff"
TMP=${CARTSHELF_TMP:-/tmp}

case "$1" in
	pressed)
		: > "$TMP/cartshelf_exit_pressed" 2>/dev/null   # (in RAM, every press: a game's log says it was closed this way, gamelog.py)
		[ -f "$H/playing" ] || exit 0       # no handed-over game: CartShelf is in front (or Stay open runs it)
		: > "$H/exit-pressed" 2>/dev/null
		exit 0
		;;
	*)
		echo "usage: $0 pressed" >&2
		exit 1
		;;
esac
