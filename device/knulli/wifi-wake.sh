#!/bin/bash
# CartShelf: Wi-Fi back after the handheld wakes up (2026-11-28, SP operator; owner: "Yes, add the watcher").
#
# Why: on the RG34XX-SP (Realtek 8821cs), after a long sleep the router can drop the first reconnection at once
# (a deauth before the WPA handshake), and the driver never tries again. Knulli's menu still says
# "Connected" with the old IP, but nothing gets through until Wi-Fi is switched off and on.
#
# What: started by custom.sh at boot, it sleeps in a loop. Once after the boot and once after each wake it checks:
# if connman says Wi-Fi is on AND connected, but the router (the default gateway) answers none of 3 pings, it
# does what the owner's off/on does: connmanctl disable wifi; connmanctl enable wifi. At most once per wake.
# It never changes anything when:
#   - Wi-Fi is switched off, or connman isn't connected (connman is still at it, or it's off on purpose),
#   - a game started less than a minute ago (it checks again a little later, still once per wake),
#   - system/cartshelf/wifi-wake.off exists (the off switch; delete it to turn the watcher on again).
# It never keeps the handheld awake: between checks it only sleeps, and it presses no keys.
# Log: <settings folder>/wifi-wake.log, kept small.
#
# Usage: wifi-wake.sh run DATA_DIR   (custom.sh starts it in the background)
#        wifi-wake.sh check DATA_DIR (one check now, as after a wake: for tests and by hand)

DATA=${2:-/userdata/system/cartshelf}
LOG="$DATA/wifi-wake.log"
OFF="$DATA/wifi-wake.off"
PIDFILE=${CARTSHELF_WW_PIDFILE:-/var/run/cartshelf-wifi-wake.pid}
TICK=${CARTSHELF_WW_TICK:-20}          # s between looks at the clock
JUMP=${CARTSHELF_WW_JUMP:-60}          # the clock moved this much more than TICK: the handheld slept
SETTLE=${CARTSHELF_WW_SETTLE:-15}      # s after a wake (or boot) before the check: connman reconnects first
GAP=${CARTSHELF_WW_GAP:-3}             # s between the 3 pings
GAME_AGE=${CARTSHELF_WW_GAME_AGE:-60}  # a game younger than this: wait
MAX_LOG=${CARTSHELF_WW_MAX_LOG:-32768}
PROC=${CARTSHELF_WW_PROC:-/proc}

log() {
	echo "$(date '+%F %T') $*" >> "$LOG"
	if [ "$(wc -c < "$LOG" 2>/dev/null || echo 0)" -gt "$MAX_LOG" ]; then
		tail -n 100 "$LOG" > "$LOG.tmp" && mv -f "$LOG.tmp" "$LOG"
	fi
}

# connman's Wi-Fi: "on connected", "on not-connected" or "off"
wifi_state() {
	t=$(connmanctl technologies 2>/dev/null | awk '
		/^\/net\/connman\/technology\// { w = ($0 ~ /\/wifi$/) }
		w && /Powered = / { p = $3 }
		w && /Connected = / { c = $3 }
		END { print p " " c }')
	case "$t" in
		"True True") echo "on connected" ;;
		"True "*) echo "on not-connected" ;;
		*) echo "off" ;;
	esac
}

gateway() {
	ip route 2>/dev/null | awk '$1 == "default" { print $3; exit }'
}

gateway_answers() {   # $1 the gateway: true if any of 3 pings comes back
	for i in 1 2 3; do
		ping -c 1 -W 2 "$1" > /dev/null 2>&1 && return 0
		[ "$i" -lt 3 ] && sleep "$GAP"
	done
	return 1
}

game_starting() {   # true while a game started less than GAME_AGE s ago (emulatorlauncher or a Ports script)
	now=$(date +%s)
	for p in $(pgrep -f "emulatorlauncher|/userdata/roms/ports/.*\.sh" 2>/dev/null); do
		[ "$p" = "$$" ] && continue
		started=$(stat -c %Y "$PROC/$p" 2>/dev/null) || continue   # (a process folder's time = its start)
		[ $((now - started)) -lt "$GAME_AGE" ] && return 0
	done
	return 1
}

# one check: 0 = nothing to do or done, 2 = try again later (a game is starting)
check() {
	[ -e "$OFF" ] && return 0
	state=$(wifi_state)
	[ "$state" = "on connected" ] || return 0
	gw=$(gateway)
	[ -n "$gw" ] || return 0
	gateway_answers "$gw" && return 0
	if game_starting; then
		log "Wi-Fi connected but $gw doesn't answer; a game is starting: checking again later"
		return 2
	fi
	log "Wi-Fi says connected but $gw answers no pings: switching Wi-Fi off and on"
	connmanctl disable wifi > /dev/null 2>&1
	sleep 2
	connmanctl enable wifi > /dev/null 2>&1
	log "Wi-Fi switched on again"
	return 0
}

run() {
	if [ -f "$PIDFILE" ]; then
		read -r old < "$PIDFILE"
		if [ -n "$old" ] && [ "$old" != "$$" ] && grep -q wifi-wake "$PROC/$old/cmdline" 2>/dev/null; then
			exit 0   # already watching
		fi
	fi
	echo $$ > "$PIDFILE"
	due=$(( $(date +%s) + SETTLE ))   # the boot counts as a wake
	last=$(date +%s)
	while :; do
		sleep "$TICK"
		now=$(date +%s)
		if [ $((now - last)) -gt $((TICK + JUMP)) ]; then
			due=$((now + SETTLE))       # it slept: check again (once) for this wake
		fi
		last=$now
		if [ -n "$due" ] && [ "$now" -ge "$due" ]; then
			check
			if [ $? = 2 ]; then
				due=$((now + GAME_AGE))
			else
				due=
			fi
			last=$(date +%s)
		fi
	done
}

case "$1" in
	run) run ;;
	check) check; exit $? ;;
	*) echo "usage: $0 run|check [settings folder]" >&2; exit 1 ;;
esac
