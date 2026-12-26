#!/bin/bash
# tiles.sh TAG phase... : verify.sh phases one after the other, one log each
cd /tmp/claude-0/s/625499367457/scratchpad/wtseam; export ZANZIBAR_PY=/tmp/claude-0/s/625499367457/scratchpad/v313/bin/python
tag=$1; shift; mkdir -p ../notes/seam/runs/$tag
for p in "$@"; do l=../notes/seam/runs/$tag/${p//[:\/]/_}.log; bash formal/verify.sh $p > $l 2>&1; rc=$?; echo "$rc $p $(grep -E '[0-9]+ passed' $l | tail -1)" >> ../notes/seam/runs/$tag.sum; done; echo ALLDONE >> ../notes/seam/runs/$tag.sum
