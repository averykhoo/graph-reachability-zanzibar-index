. /tmp/claude-0/s/625499367457/scratchpad/notes/glue3-recheck1-s3/env.sh; Q=$N/lane4.txt
j(){ l=$1; shift; "$@" > $N/$l.log 2>&1; echo "$l rc=$? $(tail -1 $N/$l.log)" >> $Q; }
export TMPDB=$N/tmp/d
j edgepg env DSN=$PGD/tri $PY $N/edge.py
j dropAll env DROP=Node,Edge,Residue,ResidueRef,IndexEntity,DeltaOutbox $PY $N/h.py 5 12
j dropEdge env DROP=Edge $PY $N/h.py 5 18
j dropResidue env DROP=Residue $PY $N/h.py 5 18
j dropRef env DROP=ResidueRef,IndexEntity $PY $N/h.py 5 18
echo done >> $Q
