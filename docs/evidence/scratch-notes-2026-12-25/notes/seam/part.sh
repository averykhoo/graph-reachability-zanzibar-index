#!/bin/bash
# part.sh I K TAG : files with line%K==I
cd /tmp/claude-0/s/625499367457/scratchpad/wtseam; export PYTHONPATH=$PWD:$PWD/src
F=$(awk "NR%$2==$1" ../notes/seam/all.txt)
../v313/bin/python -m pytest -c pytest.ini $F -q -p no:cacheprovider --tb=line > ../notes/seam/runs/$3-$1.log 2>&1; echo "rc=$?" >> ../notes/seam/runs/$3-$1.log
