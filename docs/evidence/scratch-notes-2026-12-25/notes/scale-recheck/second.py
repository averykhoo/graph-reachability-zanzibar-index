import sys,os,warnings; warnings.simplefilter('ignore')
R=os.getcwd(); sys.path[:0]=[R,R+'/tests',R+'/benchmarks']
from sqlalchemy import text
from sqlmodel import Session
from benchmarks import closure_sets as C, closure_sets_check as K
from zanzibar.graphindex.models import IndexStore
tx='model\n  schema 1.1\ntype user\ntype doc\n  relations\n    define o: [user]\n    define b: [user]\n    define v: o but not b\n'
A=[('...','user','u%d'%i,'o','doc','secret%d'%i) for i in range(5)]
for url in [None]+sys.argv[1:]:
    en=K.engine(url,'a'); rs=K.parse(tx,frozenset())
    K.build_sets(en,tx,frozenset(),A,store='one')
    try:
        with Session(en) as s: s.add(IndexStore(id='two',description='')); s.commit()
        c=en.raw_connection(); C.build(c.cursor(),en.dialect.name=='postgresql','two',rs,A); c.commit(); print(en.dialect.name,'second store built')
    except Exception as e: print(en.dialect.name,'SECOND STORE:',type(e).__name__,str(e)[:160]); c.rollback()
    c.close()
    # rebuild of the same store after facts changed
    with Session(en) as s: before={i:n for i,n in s.execute(text("select id,type||':'||name||'#'||predicate from zanzibar_node"))}
    c=en.raw_connection(); cur=c.cursor()
    for t in ('zanzibar_reach_where','zanzibar_residue_ref','zanzibar_residue','zanzibar_reach_out','zanzibar_reach_in','zanzibar_reach_family','zanzibar_index_entity','zanzibar_node'): cur.execute('delete from '+t)
    B=[('...','user','z%d'%i,'o','doc','public%d'%i) for i in range(5)]
    C.build(cur,en.dialect.name=='postgresql','one',rs,B); c.commit(); c.close()
    with Session(en) as s: after={i:n for i,n in s.execute(text("select id,type||':'||name||'#'||predicate from zanzibar_node"))}
    x=[(i,before[i],after[i]) for i in before if i in after and before[i]!=after[i]]; print(en.dialect.name,'rebuild: ids that now name another node',len(x),x[:3])
