"""fresh_by_reference.py UPGRADED.sqlite: build the small Confluence world afresh in the by-reference form and compare every row by name."""
import os, sys, pathlib; os.environ['ZFS'] = 'ref'; up = sys.argv[1]; sys.argv = ['b']
import bench, sqlite3, json
p = pathlib.Path(up + '.fresh'); p.unlink(missing_ok=True); bench.build_conf(p)
def rows(f):
    q = lambda s: sqlite3.connect(f).execute(s).fetchall(); nm = {i: tuple(x) for i, *x in q("select id,type,name,predicate,wildcard from zanzibar_node where store_id='gidx'")}
    return dict(edges=sorted((nm[a], nm[b], *x) for a, b, *x in q("select subject_id,object_id,direct_edge_count,indirect_edge_count,derived from zanzibar_edge where store_id='gidx'")), residues=sorted((nm[o], s, sorted(map(str, map(nm.get, json.loads(n)))), sorted(map(str, map(nm.get, json.loads(u))))) for o, s, n, u in q("select object_node_id,stars,neg,upos from zanzibar_residue where store_id='gidx'")), nodes=sorted(q("select type,name,predicate,wildcard,implicit,reference_count from zanzibar_node where store_id='gidx'")))
a, b = rows(up), rows(p); print({k: (len(a[k]), len(b[k]), 'equal' if a[k] == b[k] else 'DIFFERENT') for k in a}); p.unlink()
