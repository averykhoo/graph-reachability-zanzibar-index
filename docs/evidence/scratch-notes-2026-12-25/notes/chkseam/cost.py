import sys,warnings; warnings.simplefilter('ignore'); import time,collections
from sqlmodel import Session,SQLModel,create_engine; from sqlalchemy.pool import StaticPool; from sqlalchemy import event
from zanzibar.store import Store; from zanzibar.store.build import rebuild_index
T="""model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type folder
  relations
    define parent: [folder]
    define blocked: [user]
    define viewer: ([user, user:*, group#member] or viewer from parent) but not blocked
type doc
  relations
    define parent: [folder]
    define blocked: [user, group#member]
    define viewer: ([user, group#member] or viewer from parent) but not blocked
"""
U=lambda n:('...','user',n)
def site(N):
    e=create_engine('sqlite://',poolclass=StaticPool,connect_args={'check_same_thread':False}); SQLModel.metadata.create_all(e); s=Session(e); st=Store(s,'x',schema=T,sync=False); a=st.source.add
    for g in range(N//10):
        for u in range(5): a(*U(f'u{g*5+u}'),'member','group',f'g{g}')
        a('member','group',f'g{g}','viewer','folder',f'f{g}')
        for d in range(10): a('...','folder',f'f{g}','parent','doc',f'd{g*10+d}')
        a(*U(f'u{g}'),'blocked','doc',f'd{g*10}')
    s.commit(); rebuild_index(s,'x'); s.commit(); s.close(); s=Session(e); st=Store(s,'x'); s.commit(); return e,s,st
R=collections.defaultdict(dict)
for N in (200,2000):
    e,s,st=site(N); seen=[]
    event.listen(e,'before_cursor_execute',lambda c,cu,sql,p,ctx,many: seen.append((sql,p,many)))
    W=[('join',(*U('zz'),'member','group','g1')),('newjoin',(*U('u7'),'member','group','g3')),('block',(*U('u6'),'blocked','doc','d15')),('newdoc',('...','folder','f1','parent','doc','dnew')),('grant',('member','group','g2','viewer','folder','f1')),('star',(*U('*'),'viewer','folder','f1')),('nest',('member','group','g2','member','group','g1')),('move',('...','folder','f2','parent','folder','f1'))]
    for k,t in W:
        for op in ('add','remove'):
            seen.clear(); t0=time.process_time(); (st.add_tuple if op=='add' else st.remove_tuple)(*t); dt=time.process_time()-t0; mine=list(seen)
            sc=set()
            for sql,p,many in mine:
                if sql.lstrip()[:6].upper() in('SELECT','UPDATE','DELETE','INSERT') :
                    for x in s.connection().exec_driver_sql('EXPLAIN QUERY PLAN '+sql,tuple(p[0] if many and isinstance(p,list) else p)).all():
                        if x[-1].startswith('SCAN') and 'CONSTANT' not in x[-1]: sc.add(x[-1]+' :: '+sql[:70].replace('\n',' '))
            s.rollback(); R[k,op][N]=(len(mine),round(dt*1000),sc)
for k,v in R.items(): print(k,{n:x[:2] for n,x in v.items()},v[2000][2] or '')
