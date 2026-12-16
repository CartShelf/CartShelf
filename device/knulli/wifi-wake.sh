#!/bin/bash
# CartShelf: Wi-Fi back by itself: after the handheld wakes up (2026-11-28, SP operator; owner: "Yes, add the watcher") and
# after the router dropped it (2026-12-16, owner; "A dropped connection" below).
#
# Why: on the RG SP (Realtek 8821cs), after a long sleep the router can drop the first reconnection at once
# (a deauth before the WPA handshake), and the driver never tries again. Knulli's menu still says
# "Connected" with the old IP, but nothing gets through until Wi-Fi is switched off and on.
#
# What: started by custom.sh at boot, it sleeps in a loop. Once after the boot and once after each wake it checks:
# if connman says Wi-Fi is on AND connected, but the router (the default gateway) answers none of 3 pings, it
# does what the owner's off/on does: connmanctl disable wifi; connmanctl enable wifi. At most once per wake.
# It never changes anything when:
#   - Wi-Fi is switched off, or connman isn't connected (that is the other job, below),
#   - a game started less than a minute ago (it checks again a little later, still once per wake),
#   - system/cartshelf/wifi-wake.off exists (the off switch; delete it to turn the watcher on again).
#
# A dropped connection: when the router's 5 GHz Wi-Fi went away for a moment (SP 1 and SP 4, 2026-12-10 and 12-16), connman tried
# once about 2 s later, failed, and then only kept scanning: it leaves a network that failed alone until Wi-Fi goes off and on.
# So at each look at the clock the route table is read (/proc/net/route, no program started). With no way out for LOST s, and only
# when Wi-Fi is on in Knulli's settings with a network chosen, connman says on + not connected, and that network is in range:
# the same off / on, then again after 1, 2, 5, 10 and every 15 minutes while it doesn't help. Out of range: one try every FAR s
# (a hidden network never shows as in range). It waits
#   - while any game runs (games first): the try comes within a minute after the game,
#   - while CartShelf itself scans, joins or switches Wi-Fi off (its BUSY file; cartshelf/device.py, wifi_busy),
#   - while connman is joining.
# A network whose password isn't kept gets two tries per drop. Only connman's Wi-Fi switch is used: no setting is written, and
# File sharing, its timer and SSH run on untouched (the router normally gives the same address again).
# It never keeps the handheld awake: between checks it only sleeps, and it presses no keys.
# Log: <settings folder>/wifi-wake.log, kept small.
#
# Usage: wifi-wake.sh run DATA_DIR   (custom.sh starts it in the background)
#        wifi-wake.sh check DATA_DIR (one check now, as after a wake: for tests and by hand)
#        wifi-wake.sh lost DATA_DIR  (one look now for a dropped connection, without the LOST wait: for tests and by hand)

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
ROUTES=${CARTSHELF_WW_ROUTES:-/proc/net/route}
LOST=${CARTSHELF_WW_LOST:-40}          # s without a way out before the first try: connman's own retry comes first
GAPS=${CARTSHELF_WW_GAPS:-60 120 300 600 900}   # s until the next try; the last one repeats
FAR=${CARTSHELF_WW_FAR:-900}           # the network isn't in range: s between tries
GAME_LOOK=${CARTSHELF_WW_GAME_LOOK:-60} # s between looks while a game runs
BUSY=${CARTSHELF_WIFI_BUSY:-/var/run/cartshelf-wifi-busy}   # CartShelf is using Wi-Fi's switch (cartshelf/device.py)
BUSY_MAX=180                           # ... an older file was left behind: ignored
CONFS=${CARTSHELF_WW_CONFS:-/userdata/system/knulli.conf /userdata/system/batocera.conf}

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

# -- a dropped connection --------------------------------------------------------------------------------------------
# true while there is a way out (a default route, over anything). Only bash reads: this runs every TICK s, also beside a game.
has_route() {
	local dev dest rest
	[ -r "$ROUTES" ] || return 0             # can't tell: nothing to repair
	while read -r dev dest rest; do
		[ "$dest" = "00000000" ] && return 0
	done < "$ROUTES"
	return 1
}

# Knulli's setting $1 (the last line that isn't a comment), as CartShelf reads it
conf() {
	local f
	for f in $CONFS; do
		[ -f "$f" ] || continue
		awk -v k="$1" '
			{ line = $0; sub(/\r$/, "", line); p = index(line, "="); if (!p) next
			  key = substr(line, 1, p - 1); gsub(/^[ \t]+|[ \t]+$/, "", key)
			  if (key == k) { v = substr(line, p + 1); gsub(/^[ \t]+|[ \t]+$/, "", v) } }
			END { print v }' "$f"
		return
	done
}

wanted() {   # Wi-Fi is on in Knulli's settings with a network chosen: the user wants to be connected
	[ "$(conf wifi.enabled)" = "1" ] && [ -n "$(conf wifi.ssid)" ]
}

# the chosen network, as connman lists it: "seen", "joining" or "far" (its name is never logged)
network_state() {
	local hex
	hex=$(printf '%s' "$(conf wifi.ssid)" | od -An -v -tx1 | tr -d ' \n')
	connmanctl services 2>/dev/null | awk -v h="_${hex}_" '
		index(tolower($NF), "wifi_") == 1 && index(tolower($NF), h) { seen = 1; if (substr($0, 1, 3) ~ /[ac]/) joining = 1 }
		END { print (joining ? "joining" : (seen ? "seen" : "far")) }'
}

busy() {   # CartShelf is scanning, joining or switching Wi-Fi off right now
	local t
	[ -e "$BUSY" ] || return 1
	t=$(stat -c %Y "$BUSY" 2>/dev/null) || return 1
	[ $(($(date +%s) - t)) -lt "$BUSY_MAX" ]
}

game_running() {   # any game, as custom.sh's game_running: one grep over every command line, then only the matches
	local f a
	for f in $(grep -l -a -s -F "/userdata/roms/" "$PROC"/[0-9]*/cmdline 2>/dev/null); do
		a=$(tr '\0' ' ' < "$f" 2>/dev/null) || continue
		case "$a" in
			*[Cc]art[Ss]helf*|*[Rr]etro[Ss]helf*|*custom.sh*|*ffmpeg*) continue ;;  # OLD-NAME: RetroShelf too
			*/userdata/roms/*) return 0 ;;
		esac
	done
	return 1
}

gap() {   # $1 = tries made: s until the next one
	local n=0 g
	for g in $GAPS; do
		n=$((n + 1))
		[ "$n" -ge "$1" ] && break
	done
	echo "$g"
}

switch_on() {   # after our own "disable": on again, and once more if connman didn't take it
	local i
	for i in 1 2 3; do
		connmanctl enable wifi > /dev/null 2>&1
		sleep 2
		[ "$(wifi_state)" != "off" ] && { ours_off=; return 0; }
	done
	log "Wi-Fi didn't come on again: trying later"
	return 1
}

# One look, no way out for a while now. Sets `next` = s until the next look; `tries`, `joins`, `far_at` and `ours_off` are kept
# between looks (run clears them when the connection is back).
lost() {
	local state net now
	next=$TICK
	[ -e "$OFF" ] && { next=$GAME_LOOK; return; }
	busy && return
	wanted || { ours_off=; next=120; return; }   # (before the game check: the cheaper of the two)
	if game_running; then
		next=$GAME_LOOK
		return
	fi
	state=$(wifi_state)
	if [ "$state" = "off" ] && [ -n "$ours_off" ]; then   # our own off / on was cut short
		switch_on || next=60
		return
	fi
	[ "$state" = "on not-connected" ] || { next=300; return; }   # off in connman only, or connected without a way out: not ours
	if [ "$(conf cartshelf.wifi.unsaved)" = "$(conf wifi.ssid)" ] && [ "${tries:-0}" -ge 2 ]; then
		next=$FAR                              # no kept password (or a wrong one): connman may not know it any more
		return
	fi
	net=$(network_state)
	now=$(date +%s)
	if [ "$net" = "joining" ] && [ "${joins:-0}" -lt 3 ]; then
		joins=$((${joins:-0} + 1))
		return
	fi
	joins=0
	if [ "$net" = "far" ]; then
		[ -n "$far_at" ] || far_at=$now
		if [ $((now - far_at)) -lt "$FAR" ]; then
			next=60                             # (connman keeps scanning by itself: only its list is read)
			return
		fi
	fi
	far_at=$now
	tries=$((${tries:-0} + 1))
	log "Wi-Fi lost its connection ($net): switching Wi-Fi off and on (try $tries)"
	ours_off=1
	connmanctl disable wifi > /dev/null 2>&1
	sleep 2
	if ! wanted; then                          # switched off by hand meanwhile: that counts
		ours_off=
		log "Wi-Fi was turned off meanwhile: left off"
		return
	fi
	switch_on
	next=$(gap "$tries")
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
	lost_due=                         # no way out: when to look closer (empty: connected)
	while :; do
		sleep "$TICK"
		now=$(date +%s)
		if [ $((now - last)) -gt $((TICK + JUMP)) ]; then
			due=$((now + SETTLE))       # it slept: check again (once) for this wake
			lost_due=                   # ... and connman reconnects first
		fi
		[ "$now" -lt "$last" ] && lost_due=   # the clock was set back: count again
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
		if has_route; then
			[ "${tries:-0}" -gt 0 ] && log "Wi-Fi is connected again"
			lost_due= tries=0 joins=0 far_at= ours_off=
		elif [ -z "$lost_due" ]; then
			lost_due=$((now + LOST))
		elif [ "$now" -ge "$lost_due" ]; then
			lost
			last=$(date +%s)
			lost_due=$((last + next))
		fi
	done
}

case "$1" in
	run) run ;;
	check) check; exit $? ;;
	lost) lost; exit 0 ;;
	*) echo "usage: $0 run|check|lost [settings folder]" >&2; exit 1 ;;
esac
