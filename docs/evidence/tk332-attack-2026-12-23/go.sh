#!/bin/bash
# go.sh <first> <n> <mode> <log>
cd C:/Users/user/PycharmProjects/graph-reachability-zanzibar-index/.scratch/tk332/attack-semantics
C:/Users/user/anaconda3/envs/graph-reachability-zanzibar-index/python.exe -B fz.py $1 $2 $3 - 10 > $4 2>&1
rc=$?
echo "rc=$rc" >> $4
echo "rc=$rc $4"
