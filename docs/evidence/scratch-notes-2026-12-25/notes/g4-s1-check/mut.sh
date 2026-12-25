M=src/zanzibar/graphindex/models.py; D=userdocs/how-to/postgresql.md
go(){ n=$1; git diff --quiet && { echo "== $n: NO CHANGE"; return; }
 for dsn in "" postgresql+psycopg2://postgres@127.0.0.1:56416/t1; do ZANZIBAR_TEST_DSN=$dsn; [ -z "$dsn" ] && unset ZANZIBAR_TEST_DSN || export ZANZIBAR_TEST_DSN
  echo "== $n [${dsn:-sqlite}]"; timeout 60 $PY -m pytest -c pytest.ini -q -p no:cacheprovider tests/test_tk353_edge_foreign_keys.py tests/test_postgres_ha.py tests/test_tk122_table_namespace.py -k "tk353 or tk122" 2>&1 | grep "^FAILED\|^ERROR\|passed\|failed" | cut -c1-170; done; git checkout -q -- $M $D; }
sed -i "s/ForeignKeyConstraint(\['store_id', 'object_id'\]/ForeignKeyConstraint(['store_id', 'subject_id']/" $M; go "object key on subject"
sed -i "s/name='zanzibar_edge_store_subject_fkey')/name='zanzibar_edge_store_subject_fkey', ondelete='CASCADE')/" $M; go "cascade"
sed -i '/ZZZ/!s/^    subject_id: int$/    subject_id: int = Field(foreign_key="zanzibar_node.id")/' $M; go "old subject key kept beside"
sed -i "s/primaryjoin='Edge.object_id == Node.id', foreign_keys='\[Edge.object_id\]'/primaryjoin='Edge.subject_id == Node.id', foreign_keys='[Edge.subject_id]'/" $M; go "object relationship gives subject"
sed -i "s/ (store_id, object_id) REFERENCES zanzibar_node (store_id, id);/ (store_id, object_id) REFERENCES zanzibar_node (store_id, id) NOT VALID;/" $D; go "upgrade NOT VALID"
sed -i "/^LOCK TABLE/d" $D; go "upgrade without LOCK"
sed -i "s/'store_id', 'id', unique=True/'store_id', 'id'/" $M; go "index not unique"
