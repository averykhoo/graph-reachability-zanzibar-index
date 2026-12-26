cd /tmp/claude-0/s/625499367457/scratchpad/notes/seam
P=$(cat pgport); cd ../../wtseam; export PYTHONPATH=$PWD:$PWD/src ZANZIBAR_PG_REQUIRED=1
export ZANZIBAR_TEST_DSN=postgresql+psycopg2://postgres@127.0.0.1:$P/t1 ZANZIBAR_PG_EVIDENCE=$PWD/../notes/seam/runs/pgleg3.json
../v313/bin/python -m pytest -p no:cacheprovider -c pytest.ini -p scripts.pg_leg $(../v313/bin/python scripts/pg_leg.py --modules) -q --tb=short > ../notes/seam/runs/pgleg3.log 2>&1; echo "rc=$?" >> ../notes/seam/runs/pgleg3.log
