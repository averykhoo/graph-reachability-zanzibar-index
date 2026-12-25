S=/tmp/claude-0/s/625499367457/scratchpad; N=$S/notes/glue3-recheck1-s3; W=${W:-$S/wt-rc1s3}; PY="nice $S/v313/bin/python"; cd $W; export PYTHONPATH=$W:$W/src:$N TMPDB=$N/tmp/h
PGD=postgresql+psycopg2://postgres@127.0.0.1:55936
