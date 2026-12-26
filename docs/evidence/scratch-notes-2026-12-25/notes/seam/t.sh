#!/bin/bash
# t.sh TAG files...   one log per file, sequential
cd /tmp/claude-0/s/625499367457/scratchpad/wtseam; export PYTHONPATH=$PWD:$PWD/src
tag=$1; shift; mkdir -p ../notes/seam/runs/$tag
for f in "$@"; do b=$(basename $f .py)
 ../v313/bin/python -W ignore -m pytest -c pytest.ini $f -q -p no:cacheprovider --tb=short > ../notes/seam/runs/$tag/$b.log 2>&1; rc=$?
 echo "$rc $b $(tail -1 ../notes/seam/runs/$tag/$b.log)" >> ../notes/seam/runs/$tag.sum
done; echo ALLDONE >> ../notes/seam/runs/$tag.sum
