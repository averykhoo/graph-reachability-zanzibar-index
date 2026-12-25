"""How long the index statement takes on N residues, one in 50 with a star. Jira open at full size has 2,581,154."""
import sys, time
from sqlalchemy import create_engine
from sqlmodel import SQLModel
import zanzibar.store
from benchmarks import closure_sets as C
n = int(sys.argv[1]); url = sys.argv[2]; pg = '://' in url and 'postgres' in url; e = create_engine(url); SQLModel.metadata.drop_all(e) if pg else None; SQLModel.metadata.create_all(e)
con = e.raw_connection(); c = con.cursor()
S = ("select 's',g,'can_view',case when g%50=0 then '[[\"user\", \"...\"]]' else '[]' end,'[12, 13]','[]',1 from ")
if pg: c.execute('set session_replication_role=replica'); c.execute('insert into zanzibar_residue(store_id,object_node_id,relation,stars,neg,upos,version) ' + S + f'generate_series(1,{n}) g'); con.commit(); c.execute('set session_replication_role=default'); con.commit()
else: c.execute('pragma foreign_keys=off'); c.execute('insert into zanzibar_residue(store_id,object_node_id,relation,stars,neg,upos,version) with recursive t(g) as (select 1 union all select g+1 from t where g<%d) ' % n + S + 't'); con.commit()
con.close()
with e.connect().execution_options(isolation_level='AUTOCOMMIT') as k:
    if pg: k.exec_driver_sql('checkpoint')
    rows = k.exec_driver_sql('select count(*) from zanzibar_residue').scalar(); assert C.star_index_fault(k.connection.cursor(), pg) == 'is missing'
    w = time.time()
    t = time.perf_counter(); k.exec_driver_sql(C.STAR_INDEX_SQL['postgresql' if pg else 'sqlite']); t = time.perf_counter() - t
    z = k.exec_driver_sql("select pg_relation_size('ix_zanzibar_residue_star')" if pg else "select sum(pgsize) from dbstat where name='ix_zanzibar_residue_star'").scalar()
con = e.raw_connection(); print({'on': e.dialect.name, 'residues': n, 'with a star': n // 50, 'rows': rows, 'date clock and counter agree': round(time.time() - w, 3), 'seconds': round(t, 3), 'index bytes': z, 'fault': C.star_index_fault(con.cursor(), pg)}); con.close()
if pg: SQLModel.metadata.drop_all(e)
