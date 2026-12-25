cd /tmp/claude-0/s/625499367457/scratchpad/notes/scale-decide
for a in "jira 1.0 open jo" "confluence 1.0 open cf" "jira 1.0 team jt" "jira 1.0 scoped js"; do set -- $a
 [ -s $4.json ] && continue
 bash py.sh /tmp/claude-0/s/625499367457/scratchpad/notes/scale-decide/gen.py $1 $2 $3 /tmp/claude-0/s/625499367457/scratchpad/notes/scale-decide/data/$4.db > $4.log 2>&1 && bash py.sh /tmp/claude-0/s/625499367457/scratchpad/notes/scale-decide/run.py $1 /tmp/claude-0/s/625499367457/scratchpad/notes/scale-decide/data/$4.db /tmp/claude-0/s/625499367457/scratchpad/notes/scale-decide/data/$4-u.db >> $4.log 2>&1 && tail -1 $4.log > $4.json
 rm -f data/$4.db; ls -l data >> $4.log
 [ $4 = jo ] || [ $4 = cf ] || rm -f data/$4-u.db
done
echo ALLDONE > full.done
