#!/bin/sh
# The kernel's core_pattern helper (CartShelf, 2026-12-21): core_pattern = "|/bin/sh <this file> %p %e <data folder>", set by
# cartshelf/core_dump.py at CartShelf's start. stdin = the crashing program's core (CartShelf's or a game's).
# Why: /userdata is exFAT through FUSE on Knulli, and the kernel can't write a core file there itself (SP 6 12-21: core.python3
# 0 bytes, also for a plain test crash). This script is a normal program, so it can.
# The core is written as a plain ELF file <data folder>/cores/core.<program> (gamelog.py / crash_report.py read it), cut at the cap
# (MB; the data folder's core_dumps file may set it or say off), and only when the card has MIN_FREE_MB + the cap free. If not,
# nothing is written (owner: "if there's no space, oh well"). One core at a time: the others in that folder are deleted after.
PATH=/usr/sbin:/usr/bin:/sbin:/bin
pid="$1"
name=$(printf '%s' "${2:-unknown}" | tr -c 'A-Za-z0-9._-' '_' | cut -c1-40)
data="$3"
MIN_FREE_MB=${CARTSHELF_CORE_MIN_FREE_MB:-2048}   # (tests only: the kernel runs this with no environment)
cap=256

[ -n "$pid" ] && [ -d "$data" ] || exit 0
if [ -f "$data/core_dumps" ]; then
	setting=$(head -c 64 "$data/core_dumps" 2>/dev/null | tr -d ' \r\n' | tr 'A-Z' 'a-z')
	case "$setting" in
		off|no|false|0) exit 0 ;;
		''|*[!0-9]*) ;;
		*) cap=$setting ;;
	esac
fi
[ "$cap" -lt 16 ] && cap=16
[ "$cap" -gt 4096 ] && cap=4096
free_kb=$(df -Pk "$data" 2>/dev/null | awk 'NR == 2 { print $4 }')
case "$free_kb" in ''|*[!0-9]*) exit 0 ;; esac
[ "$free_kb" -ge $(( (MIN_FREE_MB + cap) * 1024 )) ] || exit 0   # (exit without reading: the kernel stops the dump)

dir="$data/cores"
mkdir -p "$dir" || exit 0
core="$dir/core.$name"
if head -c $(( cap * 1024 * 1024 )) > "$core.part" 2>/dev/null && mv -f "$core.part" "$core"; then
	for old in "$dir"/core.*; do                      # one at a time: the newest only
		[ "$old" = "$core" ] || rm -f "$old"
	done
	printf '%s pid %s (%s), cut at %s MB\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$pid" "$name" "$cap" > "$dir/last.txt"
else
	rm -f "$core.part"
fi
exit 0
