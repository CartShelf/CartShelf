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
# connman is asked to join it; when that doesn't help the same off / on and asked again (see try); then again after the GAPS: often in
# the first half hour (a router's restart takes minutes), then every 15 minutes. Not connected since the start or the last
# wake, and not in range: one try every FAR s (a hidden network never shows as in range). It waits
#   - while any game runs (games first): after it CartShelf asks for a try at the next look (its NOW file; cartshelf/device.py,
#     wifi_back_soon), else it comes within a minute,
#   - while CartShelf itself scans, joins or switches Wi-Fi off (its BUSY file; cartshelf/device.py, wifi_busy),
#   - while connman is joining.
# Another saved network (2026-12-25): when the chosen one is out of connman's list and another saved one, with its password, is in it, that
# one is joined (cartshelf/wifi_saved.py, other) and is the chosen one from then on. After two looks OTHER s apart when the chosen one was
# never there since the start or the wake; after two tries when it was (a router's restart). Never while the chosen one is in the list, during
# a game, or twice within FAR s when it failed. It costs no scan of its own: connman's list is read as before.
# A way out over a link that is down counts as none: connman can go on saying "online" (SP 4, 2026-12-16, after the link was cut).
# So does a connection without an address (2026-12-18): connman says connected, but the network never gave one.
# A test handheld can have the tries during games too: an empty file system/cartshelf/wifi-wake.games.
# A network whose password isn't kept gets two tries per drop. No setting is written, and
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
GAMES="$DATA/wifi-wake.games"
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
NET=${CARTSHELF_WW_NET:-/sys/class/net}
GAPS=${CARTSHELF_WW_GAPS:-60 60 120 180 300 300 600 900}   # s until the next try; the last one repeats
FAR=${CARTSHELF_WW_FAR:-900}           # the network isn't in range: s between tries
OTHER=${CARTSHELF_WW_OTHER:-30}        # ... when another saved network is there: s until the second look
GAME_LOOK=${CARTSHELF_WW_GAME_LOOK:-60} # s between looks while a game runs
BUSY=${CARTSHELF_WIFI_BUSY:-/var/run/cartshelf-wifi-busy}   # CartShelf is using Wi-Fi's switch (cartshelf/device.py)
NOW=${CARTSHELF_WIFI_NOW:-/var/run/cartshelf-wifi-now}      # ... and asks for a try now: a game has ended
BUSY_MAX=180                           # ... an older file was left behind: ignored
INIT=${CARTSHELF_WW_INIT:-/etc/init.d/S*connman}   # Knulli's network service (S20connman)
LISTED=${CARTSHELF_WW_LISTED:-20}      # s for the network to show up in connman's list
VERBOSE=${CARTSHELF_WW_VERBOSE:-}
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
# true while there is a way out (a default route, over anything whose link is up). Only bash reads: this runs every TICK s, also
# beside a game. $stale = 1: there is one, but only over a link that is down.
has_route() {
	local dev dest rest up
	stale=
	[ -r "$ROUTES" ] || return 0             # can't tell: nothing to repair
	while read -r dev dest rest; do
		[ "$dest" = "00000000" ] || continue
		[ -e "$NET/$dev/carrier" ] || { stale=; return 0; }
		up=
		{ read -r up < "$NET/$dev/carrier"; } 2>/dev/null   # (an error when the interface is off)
		[ "$up" = 1 ] && { stale=; return 0; }
		stale=1
	done < "$ROUTES"
	return 1
}

# Knulli's Wi-Fi settings, read in one go: $on, $ssid, $unsaved (the last line of each that isn't a comment, as CartShelf reads them)
settings() {
	local f was=$ssid
	on= ssid= unsaved=
	for f in $CONFS; do
		[ -f "$f" ] || continue
		{ IFS= read -r on; IFS= read -r ssid; IFS= read -r unsaved; } < <(awk '
			{ line = $0; sub(/\r$/, "", line); p = index(line, "="); if (!p) next
			  key = substr(line, 1, p - 1); gsub(/^[ \t]+|[ \t]+$/, "", key)
			  if (key == "wifi.enabled" || key == "wifi.ssid" || key == "cartshelf.wifi.unsaved") {
				v = substr(line, p + 1); gsub(/^[ \t]+|[ \t]+$/, "", v); got[key] = v } }
			END { print got["wifi.enabled"]; print got["wifi.ssid"]; print got["cartshelf.wifi.unsaved"] }' "$f")
		break
	done
	[ "$ssid" = "$was" ] && [ -n "$hex" ] || hex=$(printf '%s' "$ssid" | od -An -v -tx1 | tr -d ' \n')
}

wanted() {   # Wi-Fi is on in Knulli's settings with a network chosen: the user wants to be connected
	settings
	[ "$on" = "1" ] && [ -n "$ssid" ]
}

# the chosen network ($hex, from settings), as connman lists it: "seen", "joining" or "far" (its name is never logged), then its
# service id
network() {
	connmanctl services 2>/dev/null | awk -v h="_${hex}_" '
		index(tolower($NF), "wifi_") == 1 && index(tolower($NF), h) { id = $NF; if (substr($0, 1, 3) ~ /[ac]/) joining = 1 }
		END { print (joining ? "joining" : (id != "" ? "seen" : "far")), id }'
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

has_address() {   # an IPv4 address from a network (169.254...: only the handheld's own stand-in)
	ip -o -4 addr show 2>/dev/null | awk '$2 != "lo" && $3 == "inet" && $4 !~ /^169\.254\./ { f = 1 } END { exit !f }'
}

gap() {   # $1 = tries made: s until the next one
	local n=0 g
	for g in $GAPS; do
		n=$((n + 1))
		[ "$n" -ge "$1" ] && break
	done
	echo "$g"
}

note() {   # what a look found: into the log when it is something new (every look with CARTSHELF_WW_VERBOSE=1, for a check)
	[ "$1" = "$noted" ] && [ -z "$VERBOSE" ] && return
	noted=$1
	log "no connection: $1"
}

theirs() {   # the user, or CartShelf for them, is at Wi-Fi's switch now: hands off
	busy || ! wanted
}

back() {   # $1 s: wait for a way out
	local t=0
	while ! has_route; do
		[ "$t" -ge "$1" ] && return 1
		sleep 1
		t=$((t + 1))
	done
}

# connman is asked to join the chosen network, up to LISTED s for it to be listed (after a switch-on its list is empty until the first
# scan is done). True = connected.
join() {
	local t=0 state= id= said= limit=
	command -v timeout > /dev/null && limit="timeout 25"
	while :; do
		read -r state id <<< "$(network)"
		[ -n "$id" ] && break
		[ "$t" -ge "$LISTED" ] && { log "  the network isn't listed after $t s"; return 1; }
		[ "$t" = 0 ] && connmanctl scan wifi > /dev/null 2>&1
		sleep 4
		t=$((t + 4))
		has_route && return 0                  # it joined by itself meanwhile
	done
	[ "$state" = "joining" ] || said=$($limit connmanctl connect "$id" 2>&1 < /dev/null | sed 's/wifi_[^ :]*/(network)/g' | head -n 1)
	back 15 && return 0
	log "  asked to join (listed after $t s): ${said:-no answer}; not connected"
	return 1
}

off_on() {   # true = on again. Only a switch-off in the settings keeps Wi-Fi off after our own "disable"
	connmanctl disable wifi > /dev/null 2>&1
	sleep 2
	wanted || { log "Wi-Fi was turned off meanwhile: left off"; return 1; }
	switch_on
}

switch_on() {   # after our own "disable": on again, and once more if connman didn't take it
	local i
	for i in 1 2 3; do
		connmanctl enable wifi > /dev/null 2>&1
		sleep 2
		[ "$(wifi_state)" != "off" ] && return 0
	done
	log "Wi-Fi didn't come on again: trying later"
	return 1
}

restart_connman() {   # Knulli's own network service, as after a boot (wifi_saved.py's switch does the same)
	local s
	for s in $INIT; do
		[ -f "$s" ] || continue
		log "  restarting the network service"
		"$s" stop > /dev/null 2>&1 < /dev/null
		"$s" start > /dev/null 2>&1 < /dev/null
		sleep 3
		return 0
	done
	return 1
}

# One try, gentlest first, each step only when the one before didn't bring the connection back: ask connman to join; Wi-Fi off
# and on, then ask; the same once more (on SP 4 the first off / on left connman scanning, 2026-12-16; the second one joined).
# From the third try on the network service is restarted instead.
try() {
	log "Wi-Fi lost its connection ($1): try $tries"
	as_wpa2 && join && return 0                # (it couldn't be done at power-on: it would never get in)
	if [ -z "$stale" ]; then                   # (connman thinks it is connected: asking would do nothing)
		join && return 0
		theirs && return 1
	fi
	if [ "$tries" -ge 3 ] && restart_connman; then
		join
		return
	fi
	off_on || return 1
	join && return 0
	theirs && return 1
	off_on || return 1
	join
}

# One look, no way out for a while now. Sets `next` = s until the next look; `tries`, `joins`, `seen`, `far_at`, `noway` and `noted`
# are kept between looks (run clears them when the connection is back).
lost() {
	local state net id now
	next=$TICK
	[ -e "$OFF" ] && { next=$GAME_LOOK; return; }
	busy && { note "CartShelf is using Wi-Fi"; return; }
	wanted || { next=120; tries=0; note "Wi-Fi is off in the settings, or no network chosen"; return; }   # (before the game check: cheaper)
	if [ ! -e "$GAMES" ] && game_running; then
		next=$GAME_LOOK
		[ -n "$asked" ] && next=$TICK          # (the last one is still closing)
		note "a game is running: after it"
		return
	fi
	state=$(wifi_state)
	if [ "$state" = "off" ]; then
		note "Wi-Fi is off in connman"
		if [ "${tries:-0}" -gt 0 ]; then           # our own off / on was cut short: never left off
			switch_on || next=60
		else
			next=300                               # not ours
		fi
		return
	fi
	if [ "$state" = "on connected" ] && [ -n "$stale" ]; then
		note "connman says connected, but the link is down"
	elif [ "$state" = "on connected" ]; then         # no way out all the same: a network without one, or an address still to come
		note "connman says connected, but there is no way out"
		noway=$((${noway:-0} + 1))
		if has_address; then
			[ "${tries:-0}" = 0 ] && { next=300; return; }
			[ "$noway" -lt 4 ] && return
		else
			[ "$noway" -lt 3 ] && return           # an address can take a moment
			stale=1                                # connected in name only
		fi
	fi
	noway=0
	if [ "$unsaved" = "$ssid" ] && [ "${tries:-0}" -ge 2 ]; then
		next=$FAR                              # no kept password (or a wrong one): connman may not know it any more
		note "two tries, and its password isn't kept: no more"
		return
	fi
	read -r net id <<< "$(network)"
	now=$(date +%s)
	if [ "$net" = "joining" ] && [ "${joins:-0}" -lt 3 ]; then
		joins=$((${joins:-0} + 1))
		note "connman is joining"
		return
	fi
	joins=0
	[ "$net" = "far" ] || seen=1
	if [ -z "$seen" ]; then                    # never there since the start or the wake. (Else, a router that went dark drops out of
		# the list within a minute, and the list is empty after our own off / on: the network is tried all the same)
		if other_there; then
			if [ -n "$gone" ]; then
				gone=
				join_other && return
			elif [ -z "$other_at" ] || [ $((now - other_at)) -ge "$FAR" ]; then
				gone=1 next=$OTHER                  # once more before leaving it
				return
			fi
		else
			gone=
		fi
		[ -n "$far_at" ] || far_at=$now
		if [ $((now - far_at)) -lt "$FAR" ]; then
			next=60                             # (connman keeps scanning by itself: only its list is read)
			note "the network isn't in range"
			return
		fi
	fi
	[ "$net" = "far" ] && [ "${tries:-0}" -ge 2 ] && other_there && join_other && return
	tries=$((${tries:-0} + 1))
	noted=
	if try "$net"; then
		log "Wi-Fi is connected again (try $tries)"
		return
	fi
	far_at=$(date +%s)
	next=$(gap "$tries")
	log "not back: the next try in $next s or later"
}

other_there() {   # another saved network (its password kept) is in connman's list, the chosen one ($hex) isn't. No Python for this
	local f list name h
	list=$(connmanctl services 2>/dev/null | tr 'A-F' 'a-f')
	case "$list" in *"_${hex}_"*) return 1 ;; esac
	for f in $CONFS; do
		[ -f "$f" ] || continue
		while IFS= read -r name; do
			h=$(printf '%s' "$name" | od -An -v -tx1 | tr -d ' \n')
			[ -n "$h" ] && case "$list" in *"_${h}_"*) return 0 ;; esac
		done < <(awk '
			{ line = $0; sub(/\r$/, "", line); p = index(line, "="); if (!p) next
			  key = substr(line, 1, p - 1); gsub(/^[ \t]+|[ \t]+$/, "", key)
			  if (key ~ /^(cartshelf\.wifi\.[1-8]|wifi[23])\.(ssid|key)$/) {
				v = substr(line, p + 1); gsub(/^[ \t]+|[ \t]+$/, "", v)
				n = key; sub(/\.[a-z]*$/, "", n)
				if (key ~ /ssid$/) name[n] = v; else pass[n] = v } }
			END { for (n in name) if (name[n] != "" && pass[n] != "") print name[n] }' "$f")
		break
	done
	return 1
}

join_other() {   # true = connected over another saved network
	local app
	[ -n "$other_at" ] && [ $(($(date +%s) - other_at)) -lt "$FAR" ] && return 1
	app=$(cd "$(dirname "$0")/../.." 2>/dev/null && pwd) || return 1
	log "the chosen network is gone and another saved one is here: joining that one"
	other_at=$(date +%s)
	(cd "$app" && python3 -m cartshelf.wifi_saved other "$DATA") > /dev/null 2>&1 < /dev/null || { log "  not joined"; return 1; }
	other_at= seen=1 hex=
	log "  joined"
}

as_wpa2() {   # the chosen network mixes WPA2 and WPA3 and was joined as WPA2 (cartshelf/wifi_wpa2.py): connman forgot that at power-on
	# true = put in place now, and connman started again
	local f app
	app=$(cd "$(dirname "$0")/../.." 2>/dev/null && pwd) || return 1
	for f in $CONFS; do
		[ -f "$f" ] || continue
		grep -q '^[ \t]*cartshelf\.wifi\.wpa2=.' "$f" || return 1
		busy && return 1
		if (cd "$app" && python3 -m cartshelf.wifi_wpa2 boot "$f") > /dev/null 2>&1 < /dev/null; then
			log "the chosen network has WPA2 and WPA3: joining it as WPA2"
			restart_connman
			return
		fi
		return 1
	done
	return 1
}

run() {
	if [ -f "$PIDFILE" ]; then
		read -r old < "$PIDFILE"
		if [ -n "$old" ] && [ "$old" != "$$" ] && grep -q wifi-wake "$PROC/$old/cmdline" 2>/dev/null; then
			exit 0   # already watching
		fi
	fi
	echo $$ > "$PIDFILE"
	as_wpa2
	due=$(( $(date +%s) + SETTLE ))   # the boot counts as a wake
	last=$(date +%s)
	lost_due=                         # no way out: when to look closer (empty: connected)
	while :; do
		sleep "$TICK"
		now=$(date +%s)
		if [ $((now - last)) -gt $((TICK + JUMP)) ]; then
			due=$((now + SETTLE))       # it slept: check again (once) for this wake
			lost_due= gone= other_at=   # ... and connman reconnects first
			seen=                       # ... and it may have woken up somewhere else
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
		asked=
		if has_route; then
			[ -e "$NOW" ] && rm -f "$NOW"
			[ -n "$noted" ] && log "Wi-Fi is connected again"
			lost_due= tries=0 joins=0 seen=1 far_at= noway=0 noted= gone=
		elif [ -e "$NOW" ]; then               # CartShelf is back from a game and there is no connection
			rm -f "$NOW"
			asked=1 seen=1 noted=
			lost
			last=$(date +%s)
			lost_due=$((last + next))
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
