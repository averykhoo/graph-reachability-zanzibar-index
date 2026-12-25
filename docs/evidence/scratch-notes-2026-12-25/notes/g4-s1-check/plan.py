"""index choice of the key look-up: removal cost in rows/blocks read from edge indexes, under several statistics states; one long-lived connection"""
from common import *
def ins(c,store,n,m,base):
    c.execute(text("insert into zanzibar_store(id,description,created_at) values(:s,'',0) on conflict do nothing"),{'s':store})
    c.execute(text("insert into zanzibar_node(store_id,predicate,type,name,wildcard,implicit,reference_count) select :s,'p','t',:b||i,'',false,1 from generate_series(1,:n) i"),dict(s=store,b=base,n=n))
    c.execute(text("insert into zanzibar_edge(store_id,subject_id,object_id,direct_edge_count,indirect_edge_count,derived) select :s,a.id,b.id,1,0,false from zanzibar_node a,(select id from zanzibar_node where store_id=:s and name like :b||'%' order by id limit :m) b where a.store_id=:s and a.name like :b||'%'"),dict(s=store,b=base,m=m))
def cnt(c): return dict((r[0],(r[1],r[2],r[3])) for r in c.execute(text("select indexrelname,idx_scan,idx_tup_read,idx_blks_hit+idx_blks_read from pg_stat_user_indexes join pg_statio_user_indexes using(indexrelid,indexrelname) where pg_stat_user_indexes.relname='zanzibar_edge'")))|{'seq':c.execute(text("select seq_scan,seq_tup_read from pg_stat_user_tables where relname='zanzibar_edge'")).one()}
def one(kind,stats):
    e=pg('d'); (fresh if kind=='new' else old)(e)
    with e.begin() as c: c.execute(text('alter table zanzibar_edge set (autovacuum_enabled=false)')); c.execute(text('alter table zanzibar_node set (autovacuum_enabled=false)'))
    with e.connect() as c:
        def dele(k):
            c.execute(text("insert into zanzibar_node(store_id,predicate,type,name,wildcard,implicit,reference_count) select 'big','z','t','z'||i,'',true,0 from generate_series(1,20) i")); c.commit()
            c.execute(text("delete from zanzibar_node where predicate='z'")); c.commit()
        if stats!='never':
            ins(c,'big',5,3,'a'); c.commit()
            c.execute(text('analyze')); c.commit()
        else: c.execute(text("insert into zanzibar_store values('big','',0)")); c.commit()
        for _ in range(8): dele(0)        # let a generic plan be cached, on a tiny table
        ins(c,'big',1000,200,'b'); c.commit()
        if stats=='analyzed': c.execute(text('analyze')); c.commit()
        c.execute(text('select pg_stat_force_next_flush()')); c.commit()
        a=cnt(c); c.commit(); dele(1); c.execute(text('select pg_stat_force_next_flush()')); c.commit(); b=cnt(c)
        print(kind,stats,{k:tuple(int(y)-int(x) for x,y in zip(a[k],b[k])) for k in b},flush=True)
        c.rollback()
    e.dispose()
for k in ('new','old'):
    for s in ('never','tiny','analyzed'): one(k,s)
