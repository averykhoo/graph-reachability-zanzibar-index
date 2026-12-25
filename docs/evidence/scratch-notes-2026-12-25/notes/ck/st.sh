cd /tmp/claude-0/s/625499367457/scratchpad/chkE4time
/tmp/claude-0/s/625499367457/scratchpad/v313/bin/python -m pytest -c pytest.ini tests/test_bitmap_store.py tests/test_bitmap_storage.py tests/test_bitmap_read_isolation.py tests/test_tk12[23]*.py tests/test_tk342*.py tests/test_tk344*.py tests/test_tk347*.py tests/test_roaring_seams.py tests/test_refused_shape_comments.py tests/test_postgres_ha.py -q -p no:cacheprovider > ../notes/ck/suite-lite.log 2>&1; echo rc=$? >> ../notes/ck/suite-lite.log
export ZANZIBAR_TEST_DSN=postgresql+psycopg2://postgres@127.0.0.1:55617/suite
/tmp/claude-0/s/625499367457/scratchpad/v313/bin/python -m pytest -c pytest.ini tests/test_bitmap_store.py tests/test_bitmap_storage.py tests/test_bitmap_read_isolation.py tests/test_postgres_ha.py tests/test_roaring_seams.py -q -p no:cacheprovider > ../notes/ck/suite-pg.log 2>&1; echo rc=$? >> ../notes/ck/suite-pg.log
cd ../notes/ck; python3 sab.py pg m1 m2 m11 m7 > sab.pg 2>&1
