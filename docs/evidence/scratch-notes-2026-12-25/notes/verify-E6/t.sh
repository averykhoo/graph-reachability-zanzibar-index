#!/bin/bash
R=/tmp/claude-0/s/625499367457/scratchpad; cd ${W:-$R/wtVE6}; export PYTHONPATH=$PWD:$PWD/src PYTHONDONTWRITEBYTECODE=1
[ $1 = pg ] && export ZANZIBAR_TEST_DSN=postgresql+psycopg2://postgres@127.0.0.1:55736/t ZANZIBAR_PG_REQUIRED=1
shift; exec taskset -c 2 $R/v313/bin/python -m pytest -c pytest.ini "$@" -q -p no:cacheprovider --tb=short -rs
