"""Full comparison of _set_counts with two set_committed_value calls, in many ORM states x aftermaths."""
import sys, warnings, tempfile, os; warnings.filterwarnings('ignore')
import sqlalchemy, sqlmodel, zanzibar
from sqlalchemy import event, inspect
from sqlalchemy.orm import defer, load_only, make_transient, make_transient_to_detached, undefer
from sqlalchemy.orm.attributes import set_committed_value, get_history, flag_modified
from sqlmodel import Session, SQLModel, create_engine, select
from zanzibar.graphindex.models import Node
from zanzibar.graphindex.overlay import _set_counts
print(sqlalchemy.__version__, sqlmodel.__version__, zanzibar.__file__)
def scv(n,c,i): set_committed_value(n,'reference_count',c); set_committed_value(n,'implicit',i)
def new(): return Node(store_id='s',predicate='...',type='user',name='v',wildcard='')
def get(s,*o): return s.exec(select(Node).options(*o)).one()
def st_clean(s): return get(s)
def st_exp_all(s): n=get(s); s.expire(n); return n
def st_exp_two(s): n=get(s); s.expire(n,['reference_count','implicit']); return n
def st_exp_one(s): n=get(s); s.expire(n,['reference_count']); return n
def st_exp_other(s): n=get(s); s.expire(n,['name']); return n
def st_exp_read(s): n=get(s); s.expire(n); n.reference_count; return n
def st_pending(s): n=new(); s.add(n); return n
def st_transient(s): return new()
def st_flushed_new(s): n=new(); s.add(n); s.flush(); return n
def st_dirty_two(s): n=get(s); n.reference_count=5; n.implicit=False; return n
def st_dirty_one(s): n=get(s); n.reference_count=5; return n
def st_dirty_other(s): n=get(s); n.name='w'; return n
def st_dirty_same(s): n=get(s); n.reference_count=n.reference_count; return n
def st_flagmod(s): n=get(s); flag_modified(n,'implicit'); return n
def st_flushed(s): n=get(s); n.reference_count=5; s.flush(); return n
def st_dirty_then_scv(s): n=get(s); n.reference_count=5; set_committed_value(n,'reference_count',6); return n
def st_defer(s): return get(s,defer(Node.reference_count))
def st_defer_both(s): return get(s,defer(Node.reference_count),defer(Node.implicit))
def st_loadonly(s): return get(s,load_only(Node.name))
def st_defer_exp(s): n=get(s,defer(Node.reference_count)); s.expire(n); return n
def st_detached(s): n=get(s); s.expunge(n); return n
def st_detached_exp(s): n=get(s); s.expire(n); s.expunge(n); return n
def st_committed(s): n=get(s); s.commit(); return n
def st_committed_read(s): n=get(s); s.commit(); n.implicit; return n
def st_popped(s): n=get(s); n.__dict__.pop('reference_count'); return n
def st_deleted(s): n=get(s); s.delete(n); return n
def st_deleted_flushed(s): n=get(s); s.delete(n); s.flush(); return n
def st_sp(s): n=get(s); s.begin_nested(); return n
def st_sp_dirtybefore(s): n=get(s); n.reference_count=5; s.begin_nested(); return n
def st_sp_dirtyin(s): n=get(s); sp=s.begin_nested(); n.reference_count=5; s.flush(); return n
def st_sp_rolled(s): n=get(s); sp=s.begin_nested(); n.reference_count=5; s.flush(); sp.rollback(); return n
def st_sp_rolled_clean(s): n=get(s); sp=s.begin_nested(); sp.rollback(); return n
def st_rolled(s): n=get(s); n.reference_count=5; s.flush(); s.rollback(); return n
def st_refreshed(s): n=get(s); s.refresh(n); return n
def st_refresh_part(s): n=get(s); s.expire(n); s.refresh(n,['implicit']); return n
def st_popex(s): get(s); return s.exec(select(Node).execution_options(populate_existing=True)).one()
def st_merged(s): n=get(s); s.expunge(n); n.reference_count=4; return s.merge(n)
def st_mtd(s): n=new(); n.id=1; make_transient_to_detached(n); s.add(n); return n
STATES={k[3:]:v for k,v in globals().items() if k.startswith('st_')}
def af_none(s,n): pass
def af_flush(s,n): s.flush()
def af_commit(s,n): s.commit()
def af_rollback(s,n): s.rollback()
def af_close(s,n): s.close()
def af_sp_rb(s,n):
    t=s.get_nested_transaction()
    if t: t.rollback()
    else: s.begin_nested().rollback()
def af_sp_commit(s,n):
    t=s.get_nested_transaction()
    if t: t.commit()
def af_sp_dirty_rb(s,n): sp=s.begin_nested(); n.reference_count=9; s.flush(); sp.rollback()
def af_assign(s,n): n.reference_count=11; s.flush()
def af_assign_same(s,n): n.reference_count=7; n.implicit=True; s.flush()
def af_assign_rb(s,n): n.reference_count=11; s.flush(); s.rollback()
def af_expire(s,n): s.expire(n)
def af_expire1(s,n): s.expire(n,['reference_count'])
def af_refresh(s,n): s.refresh(n)
def af_reselect(s,n): s.exec(select(Node)).all()
def af_popex(s,n): s.exec(select(Node).execution_options(populate_existing=True)).all()
def af_popex_undefer(s,n): s.exec(select(Node).options(undefer(Node.reference_count))).all()
def af_delete(s,n): s.delete(n); s.flush()
def af_expunge(s,n): s.expunge(n)
def af_pickle(s,n):
    import pickle; m=pickle.loads(pickle.dumps(n)); assert m.reference_count==n.reference_count
AFTER={k[3:]:v for k,v in globals().items() if k.startswith('af_')}
def look(n):
    i=inspect(n); d={k:v for k,v in n.__dict__.items() if not k.startswith('_sa')}
    h={k:str(get_history(n,k,passive=sqlalchemy.orm.attributes.PASSIVE_NO_INITIALIZE)) for k in ('reference_count','implicit','name')}
    return dict(d=d,com=dict(i.committed_state),exp=sorted(i.expired_attributes),expired=i.expired,mod=i.modified,call=sorted(i.callables),hist=h,unl=sorted(i.unloaded))
def go(st,af,f):
    e=create_engine('sqlite://'); 
    @event.listens_for(e,'connect')
    def c(d,_): d.isolation_level=None
    @event.listens_for(e,'begin')
    def b(c): c.exec_driver_sql('BEGIN')
    SQLModel.metadata.create_all(e, tables=[Node.__table__]); sql=[]
    event.listen(e,'before_cursor_execute',lambda c,cu,t,p,*a: sql.append((t[:60],str(p))))
    out={}
    with Session(e,autoflush=False) as s:
        s.add(Node(store_id='s',predicate='...',type='user',name='u',wildcard='')); s.commit(); s.expunge_all()
        n=STATES[st](s)
        try: f(n,7,True)
        except Exception as x: out['werr']=type(x).__name__
        out['now']=look(n); out['dirty']=n in s.dirty; k=len(sql)
        try: AFTER[af](s,n)
        except Exception as x: out['aerr']=type(x).__name__
        out['then']=look(n)
        try: out['read']=(n.reference_count,n.implicit)
        except Exception as x: out['rerr']=type(x).__name__
        try: s.commit()
        except Exception as x: out['cerr']=type(x).__name__; s.rollback()
        out['sql']=sql[:]
    with e.connect() as c: out['db']=[tuple(r) for r in c.exec_driver_sql('select id,name,reference_count,implicit from zanzibar_node_v2 order by id')]
    e.dispose(); return out
tot=bad=0
for st in STATES:
    for af in AFTER:
        a,b=go(st,af,scv),go(st,af,_set_counts); tot+=1
        if a!=b:
            bad+=1; keys=[]
            for k in sorted(set(a)|set(b)):
                if a.get(k)!=b.get(k):
                    if isinstance(a.get(k),dict) and isinstance(b.get(k),dict): keys+= [(k,q,a[k][q],b[k][q]) for q in a[k] if a[k][q]!=b[k][q]]
                    else: keys.append((k,a.get(k),b.get(k)))
            print('DIFF',st,'/',af,keys if '-v' in sys.argv else str(keys)[:400])
print('cases',tot,'different',bad,'states',len(STATES),'aftermaths',len(AFTER))
