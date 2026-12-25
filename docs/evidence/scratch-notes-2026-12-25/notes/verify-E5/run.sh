#!/bin/bash
# run.sh mut module [args]
D=/tmp/claude-0/s/625499367457/scratchpad/notes/verify-E5; cd ${TREE:-$D/../../vE5}
mut=$1; mod=$2; shift 2
V5MUT=$mut V5OUT=$D/guard.out PYTHONPATH=$PWD:$PWD/src:$D HYPOTHESIS_PROFILE=sabotage $D/../../v313/bin/python -m pytest -c pytest.ini -p v5plug tests/$mod.py -q -p no:cacheprovider --hypothesis-seed=${SEED:-1} "$@" > $D/$mut-$mod.log 2>&1
rc=$?; echo "$mut $mod rc=$rc $(tail -1 $D/$mut-$mod.log)"; grep -E "^E  +.*(Error|Failed|disagree|parity|leaked|bitmap)" $D/$mut-$mod.log | head -2 | cut -c1-260; grep -E "^FAILED|^ERROR" $D/$mut-$mod.log | head -2 | cut -c1-200
