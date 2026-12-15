#!/bin/sh
# CartShelf: RetroArch's network commands only from the handheld itself.
#
# Why (2026-12-01, owner: "Build the firewall fix"): RetroArch 1.22.2 listens for its network commands on ALL
# interfaces (command.c: socket_init(..., NULL host, AF_INET) = 0.0.0.0:55355, UDP), with no password and no
# setting for the address. CartShelf's in-game menu turns them on (knulli.conf global.retroarch.network_cmd_enable)
# for save / load state and quit, so while a RetroArch game ran, anything on the same Wi-Fi could have sent it
# QUIT, LOAD_CORE, WRITE_CORE_MEMORY ... This drops UDP to that port unless it comes in on lo (the handheld itself).
# IPv4 only: RetroArch's socket is AF_INET.
#
#   ensure   the rule is there (added once; never twice); exit 0 = it is there now
#   check    exit 0 = the rule is there
#
# iptables first (legacy or nft-backed), else nft (table inet cartshelf). CartShelf writes the knulli.conf line only
# while `ensure` answers 0 (cartshelf/ingame/setting.py: no rule, no line). Run at boot by custom.sh and before every
# game by CartShelf; Linux forgets the rule at power-off, so both add it again.
# Undo: reboot (the rule isn't stored), and turn System > Advanced > In-game menu Off.

PORT=${CARTSHELF_RA_PORT:-55355}
IPT=${CARTSHELF_IPTABLES:-iptables}
NFT=${CARTSHELF_NFT:-nft}

have() {
	command -v "$1" > /dev/null 2>&1
}

ipt_rule() {   # $1 = -C (is it there) or -I (add it first in INPUT)
	"$IPT" "$1" INPUT -p udp --dport "$PORT" ! -i lo -j DROP 2> /dev/null
}

check() {
	if have "$IPT" && ipt_rule -C; then
		return 0
	fi
	if have "$NFT" && "$NFT" list chain inet cartshelf input 2> /dev/null | grep -q "udp dport $PORT .*drop"; then
		return 0
	fi
	return 1
}

ensure() {
	check && return 0
	if have "$IPT"; then
		ipt_rule -I
		check && return 0
	fi
	if have "$NFT"; then
		"$NFT" add table inet cartshelf 2> /dev/null
		"$NFT" add chain inet cartshelf input '{ type filter hook input priority -10 ; policy accept ; }' 2> /dev/null
		"$NFT" add rule inet cartshelf input iifname != lo udp dport "$PORT" drop 2> /dev/null
		check && return 0
	fi
	return 1
}

case "$1" in
	ensure) ensure ;;
	check) check ;;
	*)
		echo "usage: $0 ensure|check" >&2
		exit 2
		;;
esac
