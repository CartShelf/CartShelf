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
# Never a hang either (owner 2026-12-03: after StS2's 20:01 end CartShelf hung before its first frame, until a power-off): after a
# game the loop waits for CartShelf's first frame (it writes TMP/cartshelf_first_frame, in RAM, and DATA/handoff/first-frame;
# either one counts) at most FIRST_FRAME_S, looking once a second until then and never after. With none by then it ends that
# CartShelf and starts it once the old way, without the game's record; games are still handed over after that (a hang may be the
# game's memory, not this version). A second hang since power-on writes handoff-off (as above). Before a game, it never waits.
#
# A game that hangs: Knulli's MENU + START double press (knulli-softreset -> knulli-es-swissknife --emukill) ends what runs
# under emulatorlauncher, TERM then kill -9; run.sh is that emulatorlauncher, so this wait ends and CartShelf comes back.
# DATA/handoff/playing holds the loop's pid while it waits for a game; game-exit-key.sh (Knulli's key service, on every
# MENU + START press) then leaves DATA/handoff/exit-pressed. A game that ends with an error after such a press was closed on
# purpose: the result says "forced=1" (CartShelf comes back as after a normal quit, no message) and the plain retry is skipped.
#
# The in-game menu (owner, 2026-12-01: a tap of MENU in a game opens CartShelf's menu in front of it): while the game runs, the loop
# also runs its watcher (APP/cartshelf/ingame/watcher.py, plain python3: it reads the pad and draws only when MENU is tapped) and
# stops it when the game ends. A menu's "Quit game" leaves DATA/handoff/exit-pressed, as MENU + START does. No watcher file: as before.
#
# Nothing here keeps the handheld awake: the loop only waits for its child. Volume / brightness keys, the Wi-Fi watcher and
# Knulli's power handling run on their own, as before. The paths below can be changed for tests (tests/test_handoff_loop.py).
APP=${1:?app folder}
DATA=${2:?data folder}
PY=${CARTSHELF_PYTHON:-python3}
PROC=${CARTSHELF_PROC:-/proc}
TMP=${CARTSHELF_TMP:-/tmp}
COME_BACK_S=${CARTSHELF_COME_BACK_S:-20}
FIRST_FRAME_S=${CARTSHELF_FIRST_FRAME_S:-60}
WATCH=${CARTSHELF_WATCH:-}          # tests: a fake watcher; else "$PY -m cartshelf.ingame.watcher"
CPU=${CARTSHELF_CPU:-/sys/devices/system/cpu/cpufreq/policy0}
DMESG=${CARTSHELF_DMESG:-dmesg}     # tests: a fake kernel log
LAYER_OFF=${CARTSHELF_LAYER_OFF:-}  # tests: a fake "layer --off"; else "$PY -S -m cartshelf.ingame.layer --off"
LEFTOVERS=${CARTSHELF_LEFTOVERS:-}  # tests: a fake; else "$PY -S -m cartshelf.ingame.leftovers TOKEN"
H="$DATA/handoff"
OFF="$DATA/handoff-off"
SHOWN="$TMP/cartshelf_first_frame"   # CartShelf's first frame after a game (in RAM: it can be written with the card full or read-only)
HUNG="$TMP/cartshelf_hung"           # a hang after a game since power-on (the second one turns the handoff off)
GO="$TMP/cartshelf_go.$$"            # after a game: the CartShelf started early may go on (start_early)
SWAPNOTE="$TMP/cartshelf_swaps"      # the swaps on before the game (swaps_note)
EARLY_KB=${CARTSHELF_EARLY_KB:-200000}
LOG="$DATA/boot.log"

log() {
	echo "$(date '+%F %T') $*" >> "$LOG"
}

watch_start() {   # the in-game menu's watcher beside the game (none when the app has none)
	wpid=""
	[ -f "$APP/cartshelf/ingame/watcher.py" ] || return 0
	if [ -n "$WATCH" ]; then
		"$WATCH" --data "$DATA" < /dev/null > /dev/null 2>&1 &
	else
		"$PY" -S -m cartshelf.ingame.watcher --data "$DATA" < /dev/null > /dev/null 2>&1 &   # -S: no site packages (less memory)
	fi
	wpid=$!
}

layer_wait() {   # the button layer (every game but own-controls ones, owner 12-18) up before the game opens the pad, so it finds
	# only the copy; then run.sh / plain.sh name the copy where they name the real pad's node (hidden while the layer runs)
	[ -n "$wpid" ] && [ -z "$WATCH" ] || return 0   # (tests' fake watchers make no layer)
	i=0
	while [ $i -lt 25 ]; do
		[ -f "$DATA/ingame/layer-ready" ] && break
		[ -f "$DATA/ingame/layer-none" ] && return 0
		kill -0 "$wpid" 2>/dev/null || return 0
		sleep 0.1 2>/dev/null || sleep 1
		i=$((i + 1))
	done
	copy=$(cat "$DATA/ingame/layer-ready" 2>/dev/null)
	if [ -z "$copy" ]; then
		log "button layer not ready after 2.5 s: the game starts anyway"
		return 0
	fi
	for f in "$H/run.sh" "$H/plain.sh"; do
		[ -f "$f" ] || continue
		for p in $(grep -o '/dev/input/event[0-9]*' "$f" | sort -u); do
			if [ ! -e "$p" ]; then
				sed -i "s#$p\([^0-9]\|\$\)#$copy\1#g" "$f"
				log "launch: $p -> the layer's copy $copy"
			fi
		done
	done
}

watch_stop() {   # TERM: the watcher always gives the game, the pad and the screen back first
	local rc
	[ -n "$wpid" ] || return 0
	kill "$wpid" 2>/dev/null
	wait "$wpid" 2>/dev/null
	rc=$?
	wpid=""
	# It ends 0 after a TERM. Anything else (kill -9, the OOM killer) may have left the menu's hardware layer on over the screen:
	# switch it off (layer.py: only ch0 lyr0, never the screen's own layer; nothing when it is already off).
	# The button layer (its own process, so a dead watcher never takes the game's buttons) ends after it; what it couldn't put
	# back of the pad is made again (remap.py --end).
	if [ -f "$APP/cartshelf/ingame/remap.py" ] && [ -z "$WATCH" ]; then
		"$PY" -S -m cartshelf.ingame.remap --data "$DATA" --end now < /dev/null > /dev/null 2>&1
	fi
	if [ "$rc" != 0 ] && [ -f "$APP/cartshelf/ingame/layer.py" ]; then
		log "in-game watcher ended with $rc: hardware layer off"
		if [ -n "$LAYER_OFF" ]; then
			"$LAYER_OFF" < /dev/null > /dev/null 2>&1
		else
			"$PY" -S -m cartshelf.ingame.layer --off < /dev/null > /dev/null 2>&1
		fi
	fi
}

layer_back() {   # CartShelf and its menu watcher killed hard during a game ("Stay open"; SP 4, 2026-12-24): the button layer, a process
	# of its own, ran on with the real pad hidden, and nothing ended it once the game was over. Asked before CartShelf starts and
	# after it ended; never while a game or another CartShelf runs (remap.py). Nothing starts when no layer was left.
	[ -f "$DATA/ingame/layer.pid" ] && [ -f "$APP/cartshelf/ingame/remap.py" ] || return 0
	local out
	out=$("$PY" -S -m cartshelf.ingame.remap --data "$DATA" --end idle < /dev/null 2>/dev/null)
	if [ $? = 3 ]; then      # a game is still closing (SP 4, 2026-12-24, after a heat stop): asked again beside CartShelf until it is gone
		log "button layer left over, but a game still runs: asked again until it has ended"
		(
			out=$("$PY" -S -m cartshelf.ingame.remap --data "$DATA" --end late < /dev/null 2>/dev/null)
			[ -n "$out" ] && log "$out"
		) < /dev/null > /dev/null 2>&1 &
	fi
	[ -n "$out" ] && log "$out"
	return 0
}

leftovers() {   # the game's processes still running after it ended (its own mark, CARTSHELF_GAME, in their environment):
	# TERM, then kill -9 after 2 s (leftovers.py; G3 2026-12-04: SlayTheSpire2 outlived its game with 422 MB, re-parented to init).
	# Never CartShelf, this loop, SSH or Knulli's services. One line in the log when it ended anything.
	local out
	if [ -n "$LEFTOVERS" ]; then
		out=$("$LEFTOVERS" "$1" < /dev/null 2>/dev/null)
	elif [ -f "$APP/cartshelf/ingame/leftovers.py" ]; then
		out=$("$PY" -S -m cartshelf.ingame.leftovers "$1" < /dev/null 2>/dev/null)
	fi
	[ -n "$out" ] && log "$out"
	return 0
}

swaps_note() {   # Before a game: which swaps are on (cartshelf/ingame/swaps.py). First whatever an earlier game left on and
	# couldn't be turned off yet; the note from before that game then stays the one to go by.
	[ -f "$APP/cartshelf/ingame/swaps.py" ] && [ -r "$PROC/swaps" ] || return 0
	if [ -f "$SWAPNOTE" ]; then
		[ -n "$swpid" ] && kill "$swpid" 2>/dev/null      # (its python goes by itself: the note is a new one then)
		swaps_back --now
	fi
	swpid=""
	if [ -f "$SWAPNOTE" ]; then
		cp "$SWAPNOTE" "$SWAPNOTE.part" && mv -f "$SWAPNOTE.part" "$SWAPNOTE"      # (a new file: a round still at the game before sees it and ends)
	else
		cat "$PROC/swaps" > "$SWAPNOTE" 2>/dev/null
	fi
}

swaps_back() {   # After a game: compressed swap it turned on and left on goes off (a launcher that was killed; SP 4, 2026-12-28).
	# Nothing starts when there is none.
	[ -f "$SWAPNOTE" ] || return 0
	local name out more=""
	while read -r name _; do
		case "$name" in /dev/zram[0-9]*) grep -q "^$name[[:space:]]" "$SWAPNOTE" || more=1 ;; esac
	done < "$PROC/swaps"
	if [ -z "$more" ]; then
		log "swap after the game: its own still on: none"
		rm -f "$SWAPNOTE"
		return 0
	fi
	"$PY" -S -m cartshelf.ingame.swaps "$SWAPNOTE" "$@" < /dev/null 2>/dev/null | while IFS= read -r out; do log "$out"; done
	return 0
}

orphans() {   # $1 = CartShelf's exit code. After it ended with an error, a game it had started itself ("Stay open") may still run
	# with no parent (gift SP 3, 2026-12-14: a crash during a RetroArch game left RetroArch running, then EmulationStation drew
	# into the same screen: both mixed in blocks). Every process with a game mark (leftovers.py --any) is ended before anything
	# else starts. Not after 0 (a normal close), 75/76 (handoff, update), 77 (another CartShelf runs, maybe its game) or 137/143
	# (stopped on purpose: tests and installs let the game play on and CartShelf comes back after it).
	local out
	case "$1" in 0|75|76|77|137|143) return 0 ;; esac
	if [ -n "$LEFTOVERS" ]; then
		out=$("$LEFTOVERS" --any < /dev/null 2>/dev/null)
	elif [ -f "$APP/cartshelf/ingame/leftovers.py" ]; then
		out=$("$PY" -S -m cartshelf.ingame.leftovers --any < /dev/null 2>/dev/null)
	fi
	[ -n "$out" ] && log "CartShelf ended with $1: $out"
	return 0
}

closed_after_all() {   # CartShelf crashed (a signal of its own) after it had saved everything and noted how it was about to end
	# (cartshelf/ending.py, 2026-12-25): `code` becomes that, so a game that was being started still starts. Once per end: the note
	# goes at each start and here, and without the note, or with anything else in it, the crash counts as before.
	local want
	case "$code" in 132|134|135|136|139) ;; *) return 0 ;; esac
	want=$(cat "$H/closing" 2>/dev/null)
	rm -f "$H/closing"
	case "$want" in 0|75|76|143) ;; *) return 0 ;; esac
	log "CartShelf crashed while closing (exit $code), everything was saved: going on as after exit $want"
	code=$want
}

clocks_back() {   # CartShelf ended without putting its CPU values back (killed, a segfault: its notes are still in TMP): done here, so
	# EmulationStation and its games don't run on under the rest cap (cartshelf/cpu_boost.py; a new CartShelf does the same itself).
	# Only while the value still looks like ours: a maximum at or under the rest cap's ceiling, a minimum above the noted one.
	local old now
	if [ -f "$TMP/cartshelf_cpu_top" ]; then
		old=$(cat "$TMP/cartshelf_cpu_top" 2>/dev/null); now=$(cat "$CPU/scaling_max_freq" 2>/dev/null)
		if [ "$now" -le 816000 ] 2>/dev/null && [ "$old" -gt "$now" ] 2>/dev/null; then
			echo "$old" > "$CPU/scaling_max_freq" && log "CPU top clock put back to $old kHz (CartShelf ended while resting)"
		fi
		rm -f "$TMP/cartshelf_cpu_top"
	fi
	if [ -f "$TMP/cartshelf_cpu_warm" ]; then      # ("max-before ours": the gentler clock while a warm handheld loads)
		local ours
		read -r old ours < "$TMP/cartshelf_cpu_warm"; now=$(cat "$CPU/scaling_max_freq" 2>/dev/null)
		if [ -n "$ours" ] && [ "$now" = "$ours" ] && [ "$old" -gt "$now" ] 2>/dev/null; then
			echo "$old" > "$CPU/scaling_max_freq" && log "CPU top clock put back to $old kHz (CartShelf ended while warm)"
		fi
		rm -f "$TMP/cartshelf_cpu_warm"
	fi
	if [ -f "$TMP/cartshelf_cpu_floor" ]; then
		old=$(cat "$TMP/cartshelf_cpu_floor" 2>/dev/null); now=$(cat "$CPU/scaling_min_freq" 2>/dev/null)
		if [ "$old" -lt "$now" ] 2>/dev/null; then
			echo "$old" > "$CPU/scaling_min_freq" && log "CPU minimum put back to $old kHz (CartShelf ended during a press)"
		fi
		rm -f "$TMP/cartshelf_cpu_floor"
	fi
	return 0
}

game_clocks_back() {   # $1 = when. After a game, however it ended: the CPU's lowest and highest speed noted just before it
	# (cartshelf/cpu_boost.py, for_game). SP 6 2026-12-23: a port's launcher, ended by the in-game menu's Quit, left the lowest at
	# 1008 MHz for hours. The kernel refuses a maximum under the minimum: whichever makes room goes first. No note: nothing touched.
	local low top a b n="$TMP/cartshelf_game_clocks"
	[ -f "$n" ] || return 0
	read -r low top < "$n"
	a=$(cat "$CPU/scaling_min_freq" 2>/dev/null); b=$(cat "$CPU/scaling_max_freq" 2>/dev/null)
	if [ "$low" -gt 0 ] 2>/dev/null && [ "$top" -ge "$low" ] 2>/dev/null && [ "$a" -gt 0 ] 2>/dev/null && [ "$b" -gt 0 ] 2>/dev/null; then
		if [ "$a $b" != "$low $top" ]; then
			if [ "$low" -gt "$b" ]; then
				echo "$top" > "$CPU/scaling_max_freq"; echo "$low" > "$CPU/scaling_min_freq"
			else
				echo "$low" > "$CPU/scaling_min_freq"; echo "$top" > "$CPU/scaling_max_freq"
			fi 2>/dev/null
			log "CPU clocks put back $1: $low-$top kHz (were left at $a-$b)"
			[ "$(cat "$CPU/scaling_min_freq" "$CPU/scaling_max_freq" 2>/dev/null | tr '\n' ' ')" = "$low $top " ] || return 0   # (kept: CartShelf tries again)
		fi
	fi
	rm -f "$n"
	return 0
}

game_speeds_back() {   # $1 = when. The graphics chip's speeds and the governors as noted before the game (cartshelf/speed_note.py), one
	# "path value" a line. Twice: a lowest speed over the highest is refused until the other one has moved. No note: nothing touched.
	local p v now left="" n="$TMP/cartshelf_game_speeds" turn
	[ -f "$n" ] || return 0
	for turn in 1 2; do
		left=""
		while read -r p v; do
			[ -n "$v" ] && [ -w "$p" ] || continue
			case "$p" in */governor|*/scaling_governor|*/min_freq|*/max_freq) ;; *) continue ;; esac
			now=$(cat "$p" 2>/dev/null)
			[ "$now" != "$v" ] || continue
			echo "$v" 2>/dev/null > "$p"
			if [ "$(cat "$p" 2>/dev/null)" = "$v" ]; then
				log "speed put back $1: ${p##*/devfreq/} $v (was left at $now)"
			else
				left=1
			fi
		done < "$n"
		[ -n "$left" ] || break
	done
	[ -n "$left" ] || rm -f "$n"      # (kept: CartShelf tries again)
	return 0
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

# The kernel's log around a game (owner 2026-12-03: StS2 ended with 247 = killed by signal 9 and no MENU + START press, then
# CartShelf hung; the kernel's out-of-memory kill, if it was one, was gone after the reboot). Read once before the game (its last
# "[seconds]" stamp) and once after it; nothing while it plays.
kstamp() {
	$DMESG 2>/dev/null | awk '/^\[ *[0-9]+\.[0-9]+\]/ { s = $0; sub(/^\[ */, "", s); sub(/\].*/, "", s); t = s }
		END { print (t == "" ? 0 : t) }'
}

after_game_note() {   # $1 = kstamp before the game, $2 = its exit code: the memory left and the kernel's out-of-memory lines since
	local m line
	m=$(avail)
	log "the game ended (exit $2)${m:+: $(( m / 1024 )) MB available}${early:+, CartShelf started early}"
	$DMESG 2>/dev/null | awk -v t0="$1" '/^\[ *[0-9]+\.[0-9]+\]/ { s = $0; sub(/^\[ */, "", s); sub(/\].*/, "", s)
		if (s + 0 > t0 + 0 && tolower($0) ~ /out of memory|oom-kill|oom_reaper|killed process/) print }' | tail -n 4 |
	while IFS= read -r line; do log "kernel during the game: $line"; done
}

start_early() {   # The game is over: CartShelf's program is read while the loop still cleans up (main.py, wait_for_go: imports only, until the
	# file $GO is there; it ends by itself when this loop does). Not with little memory: a game's leftovers may still hold theirs.
	# Sets early to its pid. Whatever goes wrong with it, start_cartshelf starts one as ever.
	local m
	early=""
	rm -f "$GO"
	[ ! -e "$TMP/shutdown.please" ] && [ ! -e "$TMP/restart.please" ] || return 0
	m=$(avail)
	[ -n "$m" ] && [ "$m" -ge "$EARLY_KB" ] || return 0
	CARTSHELF_GO="$GO" CARTSHELF_READ="$DATA/cache" CARTSHELF_FIRST_FRAME="$SHOWN" CARTSHELF_HANDOFF=$handoff CARTSHELF_AFTER_GAME=1 "$PY" main.py <&0 &
	early=$!
}

early_off() {   # it isn't wanted after all
	[ -n "$early" ] || return 0
	kill "$early" 2>/dev/null
	wait "$early" 2>/dev/null
	early=""
}

start_cartshelf() {   # $1 = handoff, $2 = after a game. Sets hung=1 when, after a game, no first frame came within FIRST_FRAME_S
	hung=0
	if [ "$2" != 1 ]; then
		CARTSHELF_HANDOFF=$1 CARTSHELF_AFTER_GAME=0 "$PY" main.py
		return $?
	fi
	rm -f "$H/first-frame" "$SHOWN"
	local pid="$early" waited=0 n
	early=""
	if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null && : > "$GO"; then
		:                                 # (started while the loop cleaned up: it goes on now)
	else
		if [ -n "$pid" ]; then
			kill "$pid" 2>/dev/null
			wait "$pid" 2>/dev/null
			log "CartShelf's early start ended by itself (exit $?): started again"
		fi
		CARTSHELF_FIRST_FRAME="$SHOWN" CARTSHELF_HANDOFF=$1 CARTSHELF_AFTER_GAME=1 "$PY" main.py <&0 &
		pid=$!
	fi
	while [ ! -e "$SHOWN" ] && [ ! -e "$H/first-frame" ] && kill -0 "$pid" 2>/dev/null; do
		if [ "$waited" -ge "$FIRST_FRAME_S" ]; then
			hung=1
			log "CartShelf showed nothing within ${FIRST_FRAME_S} s after the game: ended it, starting it the old way"
			kill "$pid" 2>/dev/null
			for n in 1 2 3; do
				kill -0 "$pid" 2>/dev/null || break
				sleep 1
			done
			kill -9 "$pid" 2>/dev/null
			wait "$pid" 2>/dev/null
			rm -f "$GO"
			return 1
		fi
		sleep 1
		waited=$((waited + 1))
	done
	rm -f "$H/first-frame" "$SHOWN" "$GO"
	wait "$pid"
}

[ -f "$OFF" ] && [ "$APP/main.py" -nt "$OFF" ] && rm -f "$OFF" && log "a newer CartShelf: games are handed over again"

rm -f "$H/playing" "$H/exit-pressed"      # (left by a power cut during a game)
early=""
swpid=""
after=0
cd "$APP" || exit 1
layer_back
while :; do
	if [ -f "$OFF" ]; then handoff=0; else handoff=1; fi
	began=$(up)
	rm -f "$H/closing"
	start_cartshelf "$handoff" "$after"
	code=$?
	[ "$hung" = 1 ] || closed_after_all
	[ "$code" = 77 ] || clocks_back       # (77: another CartShelf runs, and the notes are that one's)
	[ "$hung" = 1 ] || orphans "$code"
	[ "$code" = 75 ] || layer_back
	case "$code" in 75|77|137|143) ;; *) game_speeds_back "after CartShelf ended"; game_clocks_back "after CartShelf ended" ;; esac   # (75: the game comes now; the others: one may play on)
	if [ "$hung" = 1 ]; then              # the old way once (no record: it may be what it hung on); later games as ever
		mkdir -p "$H" && mv -f "$H/place.json" "$H/place.failed.json" 2>/dev/null
		if [ -e "$HUNG" ]; then           # the second time since power-on: games stay inside CartShelf, as when it didn't come back
			log "CartShelf hung after a game for the second time since power-on: games stay inside it from now on"
			printf 'games stay inside CartShelf until a newer CartShelf is installed\n' > "$OFF"
		else
			echo 1 > "$HUNG"
		fi
		after=0
		continue
	fi
	if [ "$code" = 75 ] && [ -f "$H/run.sh" ]; then
		# a game handed over: run it, write down how it ended, bring CartShelf back
		mem=$(avail)
		k0=$(kstamp)
		g0=$(up)
		log "game handed over: CartShelf closed while it runs${mem:+ ($(( mem / 1024 )) MB available)}"
		rm -f "$H/exit-pressed"
		echo "$$" > "$H/playing"          # game-exit-key.sh: a MENU + START press during the game leaves exit-pressed
		tok="$$-$(secs "$(up)")-$RANDOM"   # this game's mark, inherited by everything it starts (leftovers)
		rm -f "$DATA/ingame/layer-ready" "$DATA/ingame/layer-none"
		swaps_note
		watch_start
		layer_wait
		CARTSHELF_GAME="$tok" /bin/bash "$H/run.sh"
		gc=$?
		g1=$(up)
		forced=""
		if [ "$gc" != 0 ] && [ -f "$H/exit-pressed" ]; then
			forced=" forced=1"            # MENU + START was pressed and the game ended with an error: closed on purpose
			log "the game was closed with MENU + START (exit $gc)"
		fi
		if [ "$gc" = 2 ] && [ $(( $(secs "$g1") - $(secs "$g0") )) -lt 5 ] && [ -f "$H/plain.sh" ] && [ -z "$forced" ]; then
			log "emulatorlauncher refused the controller arguments: started without them"
			CARTSHELF_GAME="$tok" /bin/bash "$H/plain.sh"
			gc=$?
			g1=$(up)
		fi
		start_early
		watch_stop                        # (after a Quit from the in-game menu it ends once its close sweep is done)
		leftovers "$tok"
		game_speeds_back "after the game"      # (first: a governor put back may set the speeds itself)
		game_clocks_back "after the game"
		swaps_back < /dev/null > /dev/null 2>&1 &      # (beside CartShelf's start: it may wait for the port's own clean-up)
		swpid=$!
		rm -f "$H/playing" "$H/exit-pressed"
		printf 'code=%s start=%s end=%s%s%s\n' "$gc" "$g0" "$g1" "${mem:+ avail=$mem}" "$forced" > "$H/result.part" && mv -f "$H/result.part" "$H/result"
		after_game_note "$k0" "$gc"
		rm -f "$H/run.sh" "$H/plain.sh"
		if [ -f "$H/remote" ]; then
			printf 'exited %s\n' "$gc" > "$TMP/cartshelf_launch.result.tmp" && mv -f "$TMP/cartshelf_launch.result.tmp" "$TMP/cartshelf_launch.result"
		fi
		if [ -e "$TMP/shutdown.please" ] || [ -e "$TMP/restart.please" ]; then
			log "the game ended for a power off / restart: CartShelf isn't started again"
			early_off
			exit 0
		fi
		after=1
		continue
	fi
	# (76: CartShelf ends to restart into an update it staged; the start script does that, it isn't a failed return)
	if [ "$after" = 1 ] && [ "$code" != 0 ] && [ "$code" != 75 ] && [ "$code" != 76 ] && [ "$code" != 137 ] && [ "$code" != 143 ] && [ $(( $(secs "$(up)") - $(secs "$began") )) -lt "$COME_BACK_S" ]; then
		# CartShelf didn't come back after a game: never a black screen. The old way from now on, once more without the record.
		log "CartShelf didn't start again after a game (exit $code): games stay inside it from now on; starting it the old way"
		# written, not touched: a plain touch on the SP's /userdata gives mtime 0 (2026-12-02), and main.py -nt it would always be true
		printf 'games stay inside CartShelf until a newer CartShelf is installed\n' > "$OFF"
		mkdir -p "$H" && mv -f "$H/place.json" "$H/place.failed.json" 2>/dev/null
		after=0
		CARTSHELF_HANDOFF=0 CARTSHELF_AFTER_GAME=0 "$PY" main.py
		code=$?
		clocks_back
		exit "$code"
	fi
	exit "$code"
done
