"""upgrade.py OLD.sqlite FRESH.sqlite: turn a store built with leaf copies into the by-reference form in place, with plain SQL,
and compare every edge, residue and node row (by name) with a fresh build. ZFS=ref for the target form."""
import json, os, shutil, sqlite3, sys, time, warnings; warnings.simplefilter('ignore'); sys.path.insert(0, os.path.dirname(__file__)); import bench
old, fresh = sys.argv[1:]; work = old + '.up'; shutil.copyfile(old, work); c = sqlite3.connect(work); r = bench.rules(); keep = r.compiled.leaf_families
t0 = time.process_time(); k = 0
def run(q, *a):
    global k; k += 1; return c.execute(q, *a)
like = "predicate <> '...' and predicate like '%.%'"
gone = [i for i, t, p in run(f"select id,type,predicate from zanzibar_node where store_id='gidx' and {like}") if (t, p) not in keep]
run('create temp table g (id integer primary key)'); c.executemany('insert into g values (?)', [(i,) for i in gone])
# how many direct edges each source loses
run('create temp table d as select subject_id as id, sum(direct_edge_count) as n from zanzibar_edge where store_id=\'gidx\' and object_id in (select id from g) and direct_edge_count>0 group by subject_id')
run("delete from zanzibar_edge where store_id='gidx' and object_id in (select id from g)")
run('delete from zanzibar_node where id in (select id from g)')
run('update zanzibar_node set reference_count = reference_count - (select n from d where d.id = zanzibar_node.id) where id in (select id from d)')
dead = run("delete from zanzibar_node where store_id='gidx' and id in (select id from d) and reference_count = 0 and implicit and id not in (select object_node_id from zanzibar_residue) and id not in (select subject_node_id from zanzibar_residue_ref)").rowcount
c.commit(); t1 = time.process_time() - t0
def rows(p):
    q = lambda s: sqlite3.connect(p).execute(s).fetchall(); nm = {i: tuple(x) for i, *x in q("select id,type,name,predicate,wildcard from zanzibar_node where store_id='gidx'")}
    return (sorted((nm[a], nm[b], x, y, z) for a, b, x, y, z in q("select subject_id,object_id,direct_edge_count,indirect_edge_count,derived from zanzibar_edge where store_id='gidx'")),
      sorted((nm[o], s, sorted(nm[i] for i in json.loads(n)), sorted(nm[i] for i in json.loads(u))) for o, s, n, u in q("select object_node_id,stars,neg,upos from zanzibar_residue where store_id='gidx'")),
      sorted(q("select type,name,predicate,wildcard,implicit,reference_count from zanzibar_node where store_id='gidx'")))
a, b = rows(work), rows(fresh)
print(os.path.basename(old), 'statements', k, 'cpu', round(t1, 2), 'leaf nodes dropped', len(gone), 'other nodes dropped', dead, 'edges', len(a[0]), 'equal to fresh:', dict(edges=a[0] == b[0], residues=a[1] == b[1], nodes=a[2] == b[2]))
print('  nodes only upgraded', len(set(a[2]) - set(b[2])), 'only fresh', len(set(b[2]) - set(a[2])), sorted(set(a[2]) ^ set(b[2]))[:4]); os.unlink(work)
