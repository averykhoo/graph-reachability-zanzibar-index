import re, pathlib, sys
root = pathlib.Path(sys.argv[1])
TABLES = ['zanzibar_store','zanzibar_node','zanzibar_residue','zanzibar_index_entity',
          'zanzibar_index_generation','zanzibar_delta_outbox','zanzibar_index_cursor']
n = {}
for f in root.rglob('*.py'):
    s = f.read_text(); o = s
    for t in TABLES:
        s, k = re.subn(rf'(?<![A-Za-z0-9_]){t}(?![A-Za-z0-9_])', t + '_v2', s); n[t] = n.get(t,0)+k
    # explicit constraint and index names
    s = s.replace("'zanzibar_node_unique_constraint'", "'zanzibar_node_v2_unique'")
    for a in ['ix_zanzibar_node_store_id_id','ix_zanzibar_delta_outbox_store_id_id']:
        s = s.replace(a, a+'_v2')
    for a in ['zanzibar_residue_unique','zanzibar_index_entity_ordinal_unique','zanzibar_index_cursor_unique']:
        s = s.replace("'"+a+"'", "'"+a+"_v2'")
    if s != o: f.write_text(s)
print(n)
