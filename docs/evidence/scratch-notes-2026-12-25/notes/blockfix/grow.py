"""own growth probes: statements, VM steps/100 (sqlite) and CPU ms. grow.py CASE"""
import os,sys,warnings,time; warnings.simplefilter('ignore')
T=os.environ.get('PROTO', os.getcwd()+'/docs/evidence/tk349-fastest-glue-2026-12-25'); sys.path[:0]=[T,os.getcwd(),os.getcwd()+'/docs/evidence/tk349-step3-shape-2026-12-25']
import seam, glue; glue.install()
from sqlalchemy import event,text,insert
from sqlmodel import create_engine, SQLModel
from tests import cascade_world as W
from zanzibar.graphindex import core
DSN=os.environ.get('DSN'); b=W.bare
def world(S,ship=False):
    e=create_engine(DSN) if DSN else W._memory_engine(None)
    if DSN: SQLModel.metadata.drop_all(e); SQLModel.metadata.create_all(e)
    w=W.World(e,S,paranoia='off'); w.n=[0]; w.widx.idx._plain=ship
    event.listen(e,'before_cursor_execute',lambda *a: w.n.__setitem__(0,w.n[0]+1)); return w
def meter(w):
    c=w.session.connection().connection.driver_connection
    if DSN:
        pid=c.get_backend_pid(); return lambda: round(int(open(f'/proc/{pid}/schedstat').read().split()[0])/1e6)
    n=[0]
    def tick(): n[0]+=1
    c.set_progress_handler(tick,100); return lambda:n[0]
def do(w,ops):
    import gc; gc.collect(); gc.freeze()
    w.session.expunge_all(); at=meter(w); w.session.commit(); w.n[0]=0; t=time.process_time(); a=at()
    try:
        w.run(*ops) if w.widx.idx.__dict__.get('_plain') else (glue.write(w.widx,w.proc,w.rs,ops),w.session.commit()); r='ok'
    except Exception as e: w.session.rollback(); r=type(e).__name__
    return dict(r=r,stmts=w.n[0],cpu=round((time.process_time()-t)*1e3,1),db=at()-a)
def fill(w,ops,k=400):
    sh=w.widx.idx.__dict__.get('_plain'); w.widx.idx._plain=False
    for i in range(0,len(ops),k): r=do(w,[('add',x) for x in ops[i:i+k]]); assert r['r']=='ok',r
    w.widx.idx._plain=sh
back=lambda ops:[('remove' if o=='add' else 'add',x) for o,x in reversed(ops)]
S='''model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type folder
  relations
    define v: [user, user:*, group#member]
    define ban: [user]
    define view: v but not ban
type doc
  relations
    define up: [folder]
    define a: [user, user:*, group#member]
    define no: [user]
    define view: (a or view from up) but not no
    define see: view and a
'''
SHIP=bool(os.environ.get('SHIPPED'))
def batch():
    """N edges with N different people on N docs, one write"""
    for n in (50,400):
        for star in (0,1):
            w=world(S,SHIP); docs=[('...','user','*','a','doc',f'd{i}') for i in range(n)] if star else [('member','group','g','a','doc',f'd{i}') for i in range(n)]
            fill(w,docs+[('...','folder','f','up','doc',f'd{i}') for i in range(n)])
            ops=[('add',b(f'u{i}','no',f'doc:d{i}')) for i in range(n)]
            do(w,ops); do(w,back(ops)); print('batch',n,'star' if star else 'group',do(w,ops),do(w,back(ops)),flush=True); w.close()
def site():
    """the same few writes while an unrelated part of the site grows"""
    for n in (0,8000):
        w=world(S); g=[b(f'm{i}','member','group:g') for i in range(20)]+[('member','group','g','v','folder','f'),('...','user','*','a','doc','p0'),b('m1','no','doc:p0'),b('m2','ban','folder:f')]+[('...','folder','f','up','doc',f'p{i}') for i in range(30)]
        fill(w,g)
        # unrelated: n docs, open to everyone, each with its own banned person, own folder groups
        fill(w,[('...','user','*','a','doc',f'x{i}') for i in range(n)]+[b(f'y{i%200}','no',f'doc:x{i}') for i in range(n)]+[('...','folder',f'z{i%50}','up','doc',f'x{i}') for i in range(n)]+[b(f'y{i%200}','v',f'folder:z{i%50}') for i in range(200 if n else 0)])
        W_=dict(join=[('add',b('new','member','group:g'))],ban=[('add',b('m3','no','doc:p1'))],unban=[('remove',b('m1','no','doc:p0'))],open=[('add',('...','user','*','a','doc','p5'))],close=[('remove',('...','user','*','a','doc','p0'))],
            mix=[('add',b('new','member','group:g')),('remove',b('m4','member','group:g')),('add',b('m5','ban','folder:f')),('remove',b('m2','ban','folder:f')),('remove',('...','folder','f','up','doc','p7'))])
        for k,o in W_.items():
            do(w,o); do(w,back(o)); x,y=do(w,o),do(w,back(o)); print('site',n,k,x,y,flush=True)
        w.close()
def raw(w,people,objs): w.session.execute(text(f"insert into zanzibar_edge(store_id,subject_id,object_id,direct_edge_count,indirect_edge_count,derived) select 'g',a.id,b.id,1,1,false from zanzibar_node a, zanzibar_node b where a.name like '{people}' and b.name like '{objs}'")); w.session.commit()
def nodes(w,t,p,pre,n,refs): w.session.execute(insert(core.Node.__table__),[dict(store_id='g',predicate=p,type=t,name=f'{pre}{i}',wildcard='',implicit=True,reference_count=refs) for i in range(n)]); w.session.commit()
def paging():
    """repair 1: an edge wider than the bound, unrelated pairs growing"""
    for n in (0,200_000,1_000_000):
        w=world(S); fill(w,[b(f'm{i}','member','group:g') for i in range(400)]+[('member','group','h','a','doc',f'd{i}') for i in range(100)])
        if n: nodes(w,'user','...','q',n//500,500); nodes(w,'doc','a.0','r',500,n//500); raw(w,'q%','r%')
        w.widx.idx.max_closure_fanout=0; seam.BOUND=2000; o=[('add',('member','group','g','member','group','h'))]
        for st in ('no stats','stats'):
            if st=='stats':
                if DSN:
                    with w.engine.connect().execution_options(isolation_level='AUTOCOMMIT') as c: c.execute(text('vacuum analyze'))
                else: w.session.execute(text('analyze')); w.session.commit()
            seam.STAT.clear(); print('paging',n,st,do(w,o),do(w,back(o)),'wide',seam.STAT['wide'],flush=True)
        seam.BOUND=50000; w.close()
def counts():
    """repair 2: a big refused / accepted edge after another edge in the same write"""
    w=world(S); nodes(w,'user','...','q',20000,1); fill(w,[b('u','member','group:g'),b('u','member','group:k')]); raw(w,'q%','g'); w.session.execute(text("update zanzibar_node set reference_count=reference_count+20000 where name='g'")); w.session.commit()
    for bound in (500,50000):
        for cap in (10000,0):
            seam.BOUND=bound; w.widx.idx.max_closure_fanout=cap; seam.STAT.clear()
            o=[('add',('member','group','k','a','doc','a1')),('add',('member','group','g','a','doc','a2')),('add',('member','group','k','a','doc','a3'))]
            r=do(w,o); print('counts bound',bound,'cap',cap,r,'peak read',seam.STAT['peak_read'],'pending',seam.STAT['peak_pending'],flush=True)
            if r['r']=='ok': seam.STAT.clear(); print('   undo',do(w,back(o)),'peak read',seam.STAT['peak_read'],'pending',seam.STAT['peak_pending'],flush=True)
    seam.BOUND=50000
for c in sys.argv[1:]: globals()[c]()
