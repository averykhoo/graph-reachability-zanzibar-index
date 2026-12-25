import sys; sys.argv=['b']
import bench, seam
from sqlalchemy import create_engine, text
e=create_engine(bench.PGU+'x1000i')
def explain(c,q,p,name):
    from sqlalchemy.dialects import postgresql
    s=str(q.compile(dialect=e.dialect,compile_kwargs=dict(literal_binds=True)) if False else q.params(**p).compile(dialect=e.dialect,compile_kwargs=dict(literal_binds=True)))
    r=[x[0] for x in c.exec_driver_sql('EXPLAIN (ANALYZE, BUFFERS) '+s.replace('%','%%'))]; print(name,len(s)); print('\n'.join('   '+x[:150] for x in r if 'Scan' in x or 'Time' in x or 'JIT' in x or 'Buffers' in x)[:1400])
with e.connect() as c:
    ref=[i for i, in c.execute(text('select subject_node_id from zanzibar_residue_ref group by 1 order by count(*) desc limit 900'))]; any_=[i for i, in c.execute(text("select id from zanzibar_node order by id limit 900"))]
    big=[i for i, in c.execute(text('select subject_id from zanzibar_edge group by 1 order by count(*) desc limit 900'))]; bo=[i for i, in c.execute(text('select object_id from zanzibar_edge group by 1 order by count(*) desc limit 900'))]
    print(len(ref), c.execute(text('select count(*) from zanzibar_residue_ref')).scalar())
    for n,x,off in (('mention: most named',ref or any_,[]),('mention: any',any_,[]),('mention: any, off',any_,any_[:300])): explain(c,seam.Q_ONE,dict(st='gidx',x=x,off=off),n)
    explain(c,seam.Rows.SIZES,dict(st='gidx',x0=bo[:1],x1=big[:1]),'sizes 1+1'); explain(c,seam.Rows.SIZES,dict(st='gidx',x0=[],x1=any_),'sizes 900'); explain(c,seam.Rows.PAGE[1],dict(st='gidx',k=big[0],after=-1,top=5000),'page')
