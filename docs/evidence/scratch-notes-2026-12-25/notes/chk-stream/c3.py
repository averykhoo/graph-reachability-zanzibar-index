from dir import *
import os,tempfile
from collections import Counter
from sqlalchemy import event
from tests.oracle import Oracle,OracleTuple
from zanzibar.graphindex import bulk_build as B
from zanzibar.graphindex.outbox import prune_outbox,outbox_watermark,outbox_rows
from zanzibar.setengine.setops import ALL_SETOPS
import zanzibar.store.build as SB
a,b=int(sys.argv[1]),int(sys.argv[2]); dsn=sys.argv[3] if len(sys.argv)>3 else None
c=Counter(); t0=time.time()
def eng():
    if dsn: return create_engine(dsn,isolation_level='READ COMMITTED')
    e=create_engine(f'sqlite:///{F}',connect_args={'timeout':20})
    @event.listens_for(e,'connect')
    def _(d,_r): d.execute('pragma journal_mode=WAL')
    return e
def allrows(s): return {t.name:sorted(map(repr,s.execute(t.select()).all())) for n,t in SQLModel.metadata.tables.items() if n.startswith('zanzibar')}
def names(s,seen):
    for r in s.execute(text('select id,store_id,predicate,type,name,wildcard from zanzibar_node')): assert seen.setdefault(r[0],tuple(r[1:]))==tuple(r[1:]),('REUSED',r)
def wrong(st,txt,have,qs):
    o=Oracle(txt,[OracleTuple(*t) for t in sorted(have)]); return [(q,x) for q in qs if (x:=st.widx.check(*q))!=o.check(*q)]
class Stop(Exception): pass
real=B.load_rows; realw=B.PairRows.write
for sd in range(a,b):
    r=random.Random(sd); F=tempfile.mktemp(dir='/var/tmp',prefix='chkstream'); e=eng()
    if dsn: SQLModel.metadata.drop_all(e)
    SQLModel.metadata.create_all(e); e2=eng(); seen={}
    if sd%3==0: txt,owc,facts=dw(r.choice(('dense','ring','chain')),sd); pool=facts
    else: txt,owc,facts,pool,_=world(50000+sd)
    w2=world(90000+sd)
    try:
      with Session(e) as s:
        have=set(map(tuple,seed(s,'src',txt,owc,facts))); h2=set(seed(s,'oth',*w2[:3]))
        rels=sorted({(f[4],f[3]) for f in pool}|{(n[1],n[0]) for n in []}); 
        import re
        decl=[];cur=None
        for l in txt.splitlines():
            if l.startswith('type '): cur=l[5:]
            m=re.match(r'\s+define (\w+):',l)
            if m: decl.append((cur,m[1]))
        subs=sorted({f[:3] for f in pool}|{('...','user','zz'),('...','user','*')}); objs={}
        for f in pool: objs.setdefault(f[4],{'none'}).add(f[5]); objs.setdefault(f[1],{'none'}).add(f[2])
        grid=[(*x,rl,t,o) for x in subs for t,rl in decl for o in objs.get(t,()) if o!='*']; qs=r.sample(grid,min(250,len(grid)))
        for ops in [r.choice(ALL_SETOPS)]: SB.bulk_build=lambda *x,**k: B.bulk_build(*x,ops=ops)
        build_index(s,'src'); names(s,seen); build_index(s,'oth'); names(s,seen)
        oth=rows(s,'oth')
        assert [x.action for x in s.execute(text("select action from zanzibar_delta_outbox where store_id='src'"))]==['SNAPSHOT']
        prune_outbox(s,'src',outbox_watermark(s,'src')); s.commit()
        st=Store(s,'src',sync=False,paranoia='residue')
        assert not (x:=wrong(st,txt,have,qs)),('after build',x[:3])
        def mut(k):
            for _ in range(k):
                t=r.choice(pool)
                if t in have: st.remove_tuple(*t); have.remove(t)
                else:
                    try: st.add_tuple(*t); have.add(t)
                    except ValueError: pass
        mut(6); 
        if r.random()<.5: st.catch_up(); assert not (x:=wrong(st,txt,have,qs)),('after catch_up',x[:3]); names(s,seen)
        mut(5)      # lag
        old=rows(s,'src'); before=allrows(s); s.commit()
        k=[r.randrange(0,6)]
        def ld(*x,**kw):
            n=real(*x,**kw)
            if k[0]==0: raise Stop
            k[0]-=1; return n
        B.load_rows=ld
        try: rebuild_index(s,'src'); c['too late']+=1; done=True
        except Stop: c['failed build']+=1; done=False
        B.load_rows=real
        if not done: assert allrows(s)==before,'failed build changed rows'; s.commit(); c['restored']+=1
        looked=[]
        def wr(self,batch):
            n=realw(self,batch)
            with Session(e2) as q: looked.append(rows(q,'src')==old)
            return n
        if not done:
            with Session(e2) as rd:            # a reader with its transaction open from before
                assert rows(rd,'src')==old
                B.PairRows.write=wr; B._BATCH_PAIRS=7
                try: rebuild_index(s,'src')
                finally: B.PairRows.write=realw; B._BATCH_PAIRS=50000
                rd.rollback()
            assert all(looked),'half built'; c['looks']+=len(looked)
        names(s,seen); assert rows(s,'oth')==oth
        prune_outbox(s,'src',outbox_watermark(s,'src')); s.commit()
        st=Store(s,'src',sync=False,paranoia='residue'); assert st.lag()==0
        assert not (x:=wrong(st,txt,have,qs)),('after rebuild',x[:3])
        mut(12); st.catch_up(); assert not (x:=wrong(st,txt,have,qs)),('writes after',x[:3]); names(s,seen)
        build_index(s,'src',index_store_id='ref',bulk=False)
        p,q=rows(s,'src'),rows(s,'ref')
        for z in (p,q): z['res']={k:v[:4] for k,v in z['res'].items()}; z.pop('ent')
        assert not (d:=diff(q,p)),('rows after life',d[:3]); names(s,seen)
        # remove everything
        for t in list(have): st.remove_tuple(*t)
        st.catch_up(); z=rows(s,'src'); assert not z['edges'] and not z['nodes'] and not z['refs'],('left over',{k:len(v) for k,v in z.items()})
        c['ok']+=1
    except Exception as x: c['BAD']+=1; print(sd,type(x).__name__,str(x)[:400],flush=True)
    B.load_rows=real; B.PairRows.write=realw; e.dispose(); e2.dispose()
    for z in ('','-wal','-shm'):
        if os.path.exists(F+z): os.remove(F+z)
print(a,b,dict(c),round(time.time()-t0),'s')
