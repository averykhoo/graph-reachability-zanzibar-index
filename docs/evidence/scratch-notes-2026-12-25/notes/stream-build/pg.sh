cd /tmp/claude-0/s/625499367457/scratchpad/wtstream
[ "$(/usr/lib/postgresql/16/bin/psql -h 127.0.0.1 -p 57913 -U postgres -tAc 'show data_directory')" = /var/tmp/stream-build/d ] || { echo NOT MY SERVER; exit 9; }
export ZANZIBAR_TEST_DSN=postgresql+psycopg2://postgres@127.0.0.1:57913/z
exec ../notes/stream-build/py.sh -m pytest -c pytest.ini "$@" -q -p no:cacheprovider
