# part i of n of tests/ on SQLite
cd /tmp/claude-0/s/625499367457/scratchpad/wtstream
unset ZANZIBAR_TEST_DSN
for i in 0 1 2 3 4 5; do
 F=$(ls tests/test_*.py | awk "NR%6==$i")
 ../notes/stream-build/py.sh -m pytest -c pytest.ini $F -q -p no:cacheprovider > ../notes/stream-build/suite$i.log 2>&1; echo "part $i rc=$?" >> ../notes/stream-build/suite.done
done
echo ALL >> ../notes/stream-build/suite.done
