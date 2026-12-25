PS="/usr/lib/postgresql/16/bin/psql -h 127.0.0.1 -p 56411 -U postgres -v ON_ERROR_STOP=1"; P=$S/v313/bin/python; NEW=$S/wtglue4:$S/wtglue4/src; O=$S/notes/g4s1-old
Q=$(mktemp -d ./sq-XXXXXX)
for v in 0.1.0 0.1.3; do D=w${v//./}; $PS -qc "create database $D"; U=postgresql+psycopg2://postgres@127.0.0.1:56411/$D
 for u in $U sqlite:///$Q/$D.sqlite; do echo "== $v $u"; PYTHONPATH=$O/$v $P walk.py $u create 0; PYTHONPATH=$NEW $P walk.py $u bare 4 2>&1 | tail -1 | cut -c1-200; PYTHONPATH=$NEW $P walk.py $u reuse 4;
  [ $u = $U ] && { bash dump.sh $D > $D.before; grep -n "FOREIGN\|INDEX" $D.before | cut -c1-150; $PS -q -d $D -f upgrade.sql && $PS -q -d $D -f upgrade.sql; echo upgrade twice rc $?; bash dump.sh $D > $D.after; }
  PYTHONPATH=$NEW $P walk.py $u reuse 8;  PYTHONPATH=$O/$v $P walk.py $u reuse 12; done; done
$PS -qc "create database fresh"; PYTHONPATH=$NEW $P walk.py postgresql+psycopg2://postgres@127.0.0.1:56411/fresh create 0; bash dump.sh fresh > fresh.sql; diff fresh.sql w013.after && echo SAME; diff fresh.sql w010.after && echo SAME; grep "FOREIGN\|INDEX" fresh.sql
