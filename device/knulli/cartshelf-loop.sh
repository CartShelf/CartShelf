#!/bin/bash
# CartShelf's start loop (owner, 2026-11-29: "Close CartShelf while playing", memory option #2).
#   cartshelf-loop.sh APP DATA        (custom.sh's start and CartShelf.sh run CartShelf through it)
#
# It runs CartShelf (python3 main.py in APP). When CartShelf ends with 75 and DATA/handoff/run.sh is there, CartShelf
# has handed a game over (cartshelf/handoff.py): the loop runs the game, writes DATA/handoff/result
# ("code=N start=UPTIME end=UPTIME avail=KB"; avail = MemAvailable just before the game, left out when unknown), answers
# a remote launch ("exited N" in /tmp/cartshelf_launch.result) and starts CartShelf again with CARTSHELF_AFTER_GAME=1;
# it comes back where the user was. Any other end of CartShelf ends the loop with CartShelf's own exit code, so the caller does what it did before (custom.sh: EmulationStation, power off ...).
#
# Never a black screen: when CartShelf doesn't come back after a game (it ends with an error within COME_BACK_S), the
# loop writes DATA/handoff-off (launches then stay inside CartShelf, as before this change) and starts it once more the old
# way, without the game's record. If that fails too, the loop ends with its code and the caller starts EmulationStation.
# A newer app (APP/main.py newer than handoff-off) tries the handoff again.
#
# A game that hangs: Knulli's MENU + START double press (knulli-softreset -> knulli-es-swissknife --emukill) ends what runs
# under emulatorlauncher, TERM then kill -9; run.sh is that emulatorlauncher, so this wait ends and CartShelf comes back.
# DATA/handoff/playing holds the loop's pid while it waits for a game; game-exit-key.sh (Knulli's key service, on every
# MENU + START press) then leaves DATA/handoff/exit-pressed. A game that ends with an error after such a press was closed on
# purpose: the result says "forced=1" (CartShelf comes back as after a normal quit, no message) and the plain retry is skipped.
#
# Nothing here keeps the handheld awake: the loop only waits for its child. Volume / brightness keys, the Wi-Fi watcher and
# Knulli's power handling run on their own, as before. The paths below can be changed for tests (tests/test_handoff_loop.py).
APP=${1:?app folder}
DATA=${2:?data folder}
PY=${CARTSHELF_PYTHON:-python3}
PROC=${CARTSHELF_PROC:-/proc}
TMP=${CARTSHELF_TMP:-/tmp}
COME_BACK_S=${CARTSHELF_COME_BACK_S:-20}
H="$DATA/handoff"
OFF="$DATA/handoff-off"
LOG="$DATA/boot.log"

log() {
	echo "$(date '+%F %T') $*" >> "$LOG"
}

up() {
	cut -d' ' -f1 "$PROC/uptime" 2>/dev/null || echo 0
}

secs() {   # whole seconds of an uptime value
	echo "${1%%.*}"
}

avail() {   # MemAvailable in kB (empty when unknown): what the game can get, with CartShelf closed
	local k v rest
	[ -r "$PROC/meminfo" ] || return 0
	while read -r k v rest; do
		[ "$k" = "MemAvailable:" ] && [ -n "$v" ] && [ -z "${v//[0-9]/}" ] && { echo "$v"; return 0; }
	done < "$PROC/meminfo"
	return 0
}

[ -f "$OFF" ] && [ "$APP/main.py" -nt "$OFF" ] && rm -f "$OFF" && log "a newer CartShelf: games are handed over again"

rm -f "$H/playing" "$H/exit-pressed"      # (left by a power cut during a game)
after=0
cd "$APP" || exit 1
while :; do
	if [ -f "$OFF" ]; then handoff=0; else handoff=1; fi
	began=$(up)
	CARTSHELF_HANDOFF=$handoff CARTSHELF_AFTER_GAME=$after "$PY" main.py
	code=$?
	if [ "$code" = 75 ] && [ -f "$H/run.sh" ]; then
		# a game handed over: run it, write down how it ended, bring CartShelf back
		mem=$(avail)
		g0=$(up)
		log "game handed over: CartShelf closed while it runs${mem:+ ($(( mem / 1024 )) MB available)}"
		rm -f "$H/exit-pressed"
		echo "$$" > "$H/playing"          # game-exit-key.sh: a MENU + START press during the game leaves exit-pressed
		/bin/bash "$H/run.sh"
		gc=$?
		g1=$(up)
		forced=""
		if [ "$gc" != 0 ] && [ -f "$H/exit-pressed" ]; then
			forced=" forced=1"            # MENU + START was pressed and the game ended with an error: closed on purpose
			log "the game was closed with MENU + START (exit $gc)"
		fi
		if [ "$gc" = 2 ] && [ $(( $(secs "$g1") - $(secs "$g0") )) -lt 5 ] && [ -f "$H/plain.sh" ] && [ -z "$forced" ]; then
			log "emulatorlauncher refused the controller arguments: started without them"
			/bin/bash "$H/plain.sh"
			gc=$?
			g1=$(up)
		fi
		rm -f "$H/playing" "$H/exit-pressed"
		printf 'code=%s start=%s end=%s%s%s\n' "$gc" "$g0" "$g1" "${mem:+ avail=$mem}" "$forced" > "$H/result.part" && mv -f "$H/result.part" "$H/result"
		rm -f "$H/run.sh" "$H/plain.sh"
		if [ -f "$H/remote" ]; then
			printf 'exited %s\n' "$gc" > "$TMP/cartshelf_launch.result.tmp" && mv -f "$TMP/cartshelf_launch.result.tmp" "$TMP/cartshelf_launch.result"
		fi
		if [ -e "$TMP/shutdown.please" ] || [ -e "$TMP/restart.please" ]; then
			log "the game ended for a power off / restart: CartShelf isn't started again"
			exit 0
		fi
		after=1
		continue
	fi
	if [ "$after" = 1 ] && [ "$code" != 0 ] && [ "$code" != 75 ] && [ $(( $(secs "$(up)") - $(secs "$began") )) -lt "$COME_BACK_S" ]; then
		# CartShelf didn't come back after a game: never a black screen. The old way from now on, once more without the record.
		log "CartShelf didn't start again after a game (exit $code): games stay inside it from now on; starting it the old way"
		touch "$OFF"
		mkdir -p "$H" && mv -f "$H/place.json" "$H/place.failed.json" 2>/dev/null
		after=0
		CARTSHELF_HANDOFF=0 CARTSHELF_AFTER_GAME=0 "$PY" main.py
		exit $?
	fi
	exit "$code"
done
