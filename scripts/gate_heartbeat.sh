#!/bin/bash
# The gate lock's heartbeat (TK-319, 2026-12-11). Started by formal/verify.sh once it holds
# its locks:
#
#   bash scripts/gate_heartbeat.sh <owner-pid> <owner-token> <interval-s> <lockfile>...
#
# Every <interval-s> it re-stamps the mtime of each lock file whose body still says
# `owner=<owner-token>`; scripts/gate_lock.py judges staleness by the newer of `started`
# and that mtime, so a live run's lock never ages out however long the run takes, and a
# killed run's lock ages out DEFAULT_STALE_AFTER_S after its last beat.
#
# It cannot outlive its run. It exits 0 on its own, within one sleep step (<= 5 s), when:
#   * the owner pid is gone (`kill -0` fails: verify.sh exited, or was killed hard), or
#   * none of the lock files is still this owner's (released, or stolen).
# verify.sh's EXIT trap also kills it before releasing the locks.
# `touch -c` never creates a file, so a beat racing a release cannot resurrect a lock.
# Pinned by tests/test_gate_lock.py (section 7).
owner_pid="$1" owner="$2" interval="$3"
shift 3
[ -n "$owner_pid" ] && [ -n "$owner" ] && [ "$interval" -gt 0 ] 2>/dev/null || {
  echo "usage: gate_heartbeat.sh <owner-pid> <owner-token> <interval-s> <lockfile>..." >&2
  exit 2
}
step=5
[ "$interval" -lt "$step" ] && step="$interval"

mine() { [ -f "$1" ] && tr -d '\r' < "$1" | grep -qxF "owner=$owner"; }

while :; do
  kill -0 "$owner_pid" 2>/dev/null || exit 0
  held=0
  for f in "$@"; do
    if mine "$f"; then
      touch -c "$f" 2>/dev/null
      held=1
    fi
  done
  [ "$held" = 1 ] || exit 0
  slept=0
  while [ "$slept" -lt "$interval" ]; do
    sleep "$step"
    slept=$((slept + step))
    kill -0 "$owner_pid" 2>/dev/null || exit 0
  done
done
