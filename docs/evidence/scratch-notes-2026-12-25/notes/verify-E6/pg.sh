#!/bin/bash
B=/usr/lib/postgresql/16/bin; F=/tmp/claude-0/s/625499367457/scratchpad/notes/verify-E6/pgdir
if [ "$1" = start ]; then
 D=$(mktemp -d /var/tmp/vE6pg-XXXXXX); echo $D > $F; chown postgres $D
 su postgres -c "$B/initdb -D $D/data -A trust -U postgres >/dev/null && taskset -c 3 $B/pg_ctl -D $D/data -o '-p 55736 -k $D -c fsync=off -c deadlock_timeout=300ms -c log_line_prefix=\"%m %a \"' -l $D/log -w start && $B/createdb -h 127.0.0.1 -p 55736 -U postgres v && $B/createdb -h 127.0.0.1 -p 55736 -U postgres t"
else D=$(cat $F); su postgres -c "$B/pg_ctl -D $D/data -m immediate stop"; rm -rf "$D"; fi
