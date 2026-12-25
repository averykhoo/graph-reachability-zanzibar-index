"""upgrade_by_reference.py URL WORLD: turn a built store into the by-reference form in place (plan step 5's written upgrade step), as plain SQL.
Run on a copy of the package patched with by_reference.py, ZFS=ref.  One transaction; 7 statements; no rebuild, no oracle change."""
import os, sys, time, json; os.environ['ZFS'] = 'ref'
url, world = sys.argv[1:]; sys.argv = ['b']
import bench
from sqlalchemy import create_engine
keep = sorted(bench.rules_of(world).compiled.leaf_families); e = create_engine(url); t = time.process_time(); n = 0
with e.begin() as c:
    def run(q):
        global n; n += 1; return c.exec_driver_sql(q)
    dot = "strpos(predicate, '.') > 0" if e.dialect.name == 'postgresql' else "instr(predicate, '.') > 0"
    run("create temp table keep_family (t text, p text)")
    if keep: c.exec_driver_sql('insert into keep_family values ' + ','.join(f"('{a}','{b}')" for a, b in keep))
    run(f"create temp table gone as select id from zanzibar_node where store_id='gidx' and predicate <> '...' and {dot} and not exists (select 1 from keep_family where t=type and p=predicate)")
    run("create unique index gone_id on gone (id)")
    run("create temp table lost as select subject_id as id, sum(direct_edge_count) as n from zanzibar_edge where store_id='gidx' and object_id in (select id from gone) and direct_edge_count>0 group by subject_id")
    edges = run("delete from zanzibar_edge where store_id='gidx' and object_id in (select id from gone)").rowcount
    nodes = run("delete from zanzibar_node where store_id='gidx' and id in (select id from gone)").rowcount
    run("update zanzibar_node set reference_count = reference_count - (select n from lost where lost.id = zanzibar_node.id) where id in (select id from lost)")
    dead = run("delete from zanzibar_node where store_id='gidx' and id in (select id from lost) and reference_count = 0 and implicit and not exists (select 1 from zanzibar_residue r where r.store_id='gidx' and r.object_node_id=zanzibar_node.id) and not exists (select 1 from zanzibar_residue_ref r where r.store_id='gidx' and r.subject_node_id=zanzibar_node.id)").rowcount
print(json.dumps(dict(world=world, db=e.dialect.name, statements=n, client_cpu=round(time.process_time() - t, 2), edges_dropped=edges, leaf_nodes_dropped=nodes, other_nodes_dropped=dead)))
