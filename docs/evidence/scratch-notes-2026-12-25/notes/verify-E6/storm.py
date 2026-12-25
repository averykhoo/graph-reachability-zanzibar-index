"""storm.py ROUNDS SECONDS SEED [nokill]: processes on one id; every answer judged against log prefixes by the oracle"""
import sys,time,random,warnings,json,collections,multiprocessing as mp,traceback,os
warnings.simplefilter('ignore')
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlmodel import Session,SQLModel,create_engine
import psycopg2
import zanzibar.store.bitmap as bm
from zanzibar.store.bitmap import BitmapStore,build_bitmap_view
from zanzibar.store import Store,build_index
from zanzibar import AdmissionRejected,GraphIndexOwnsWrites,StaleLookupIds,LookupNotFresh
from zanzibar.store.build import IndexExists
U='postgresql+psycopg2://postgres@127.0.0.1:55736/v'
S='''type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define parent: [doc]
    define blocked: [user, group#member]
    define viewer: [user, user:*, group#member] or viewer from parent
    define ok: viewer but not blocked
'''
us,gs,ds=['u','v','w'],['g','h'],['d','e','f']
POOL=[('...','user',u,r,'doc',d) for u in us for r in('viewer','blocked') for d in ds]+\
 [('...','user',u,'member','group',g) for u in us for g in gs]+\
 [('member','group',g,r,'doc',d) for g in gs for r in('viewer','blocked') for d in ds]+\
 [('member','group','g','member','group','h'),('member','group','h','member','group','g')]+\
 [('...','user','*','viewer','doc',d) for d in ds]+[('...','doc',a,'parent','doc',b) for a in ds for b in ds if a!=b]
GRID=[('...','user',u,r,'doc',d) for u in us for r in('viewer','blocked','ok') for d in ds]+[('...','user',u,'member','group',g) for u in us for g in gs]
KIND=[('viewer','doc'),('blocked','doc'),('ok','doc'),('member','group')]
def eng(role,ro=False):
    o='-c application_name=sut-'+role+(' -c default_transaction_read_only=on' if ro else '')
    return create_engine(U,isolation_level='READ COMMITTED',connect_args={'options':o})
class Raw:
    def __init__(s): s.c=psycopg2.connect(host='127.0.0.1',port=55736,user='postgres',dbname='v',application_name='judge'); s.c.autocommit=True
    def head(s,sid):
        k=s.c.cursor(); k.execute('select coalesce(max(id),0) from zanzibar_tuple_log where store_id=%s',(sid,)); return k.fetchone()[0]
KILL=('terminating connection','server closed','connection already closed','SSL connection','Connection refused','connection not open','cursor already closed')
def role(name,sid,secs,seed,q,barrier,ev):
    rng=random.Random(f'{name}{seed}{sid}'); cnt=collections.Counter(); bad=[]; seen=[]
    e=eng(name,name.startswith('ro')); s=Session(e); raw=Raw(); st=None; g=None
    def guard(tag,f):
        try: r=f(); cnt[tag+' ok']+=1; return r,True
        except (AdmissionRejected,GraphIndexOwnsWrites,StaleLookupIds,IndexExists) as x: cnt[f'{tag} {type(x).__name__}']+=1; return x,False
        except LookupNotFresh as x:
            cnt[f'{tag} LookupNotFresh {str(x)[:110] if "read-only" not in str(x) else "ro"}']+=1; return x,False
        except Exception as x:
            t=str(x)+str(getattr(x,'__cause__',''))+''.join(getattr(x,'__notes__',[]))
            try: s.rollback()
            except Exception as y: t+='ROLLBACK '+repr(y)
            if any(k in t for k in KILL): cnt[tag+' killed']+=1; return x,False
            cnt[f'{tag} BAD {type(x).__name__}']+=1; bad.append((name,tag,traceback.format_exc()[-1800:])); return x,False
    def judge(tag,f,floor=0):
        h0=max(raw.head(sid),0) if not floor else floor
        r,ok=guard(tag,f)
        if ok: seen.append((h0,raw.head(sid),tag,r))
    def reads(st):
        k=rng.random()
        if k<.4: judge('grid',lambda:st.check_many(GRID))
        elif k<.6: a=rng.choice(GRID); judge('check',lambda:(a,st.check(*a)))
        elif k<.85:
            u=rng.choice(us); judge('lookup',lambda:(u,sorted(st.result_keys(st.lookup('user:'+u)))))
        else:
            rel,t=rng.choice(KIND); n=rng.choice(ds if t=='doc' else gs)
            def rev():
                x=st.expand(rel,f'{t}:{n}'); return (rel,t,n,sorted(map(list,x.keys)),str(x))
            judge('expand',rev)
    try:
        barrier.wait(60); end=time.time()+secs; mid=time.time()+secs*.4
        # first open: all race to create
        while st is None and time.time()<end:
            r,ok=guard('open',lambda:BitmapStore(s,sid,schema=S) if not name.startswith('ro') else BitmapStore(s,sid))
            if ok: st=r
            elif name.startswith('ro') : bad[:]=[b for b in bad if 'StoreNotFound' not in b[2]]; time.sleep(.05)
        while time.time()<end:
            if name.startswith('w'):
                op=rng.choice(('add_tuple','add_tuple','remove_tuple')); t=rng.choice(POOL)
                r,ok=guard('bw '+op,lambda:getattr(st,op)(*t))
                if ok: judge('grid',lambda:st.check_many(GRID,at_least=r),floor=r)
                if isinstance(r,GraphIndexOwnsWrites):      # becomes a lagging worker
                    guard('catch_up',lambda:st.catch_up(rng.choice((1,2,None)))); time.sleep(rng.random()*.3)
            elif name.startswith('r'): reads(st)
            elif name=='b':
                guard('rebuild',st.rebuild) if rng.random()<.7 else guard('build',lambda:build_bitmap_view(s,sid)); time.sleep(rng.random()*.2)
            elif name=='v': guard('verify',st.verify); reads(st)
            elif name.startswith('o'):
                if time.time()<mid: reads(st) if rng.random()<.2 else time.sleep(.02); continue
                if g is None:
                    ev.wait(.0)
                    how={'o1':lambda:Store(s,sid),'o2':lambda:build_index(s,sid),'o3':lambda:Store.adopt(s,sid)[0],'o4':lambda:Store(s,sid,sync=False)}[name]
                    r,ok=guard('gopen '+name,how)
                    if ok and isinstance(r,Store): g=r
                    else:
                        r,ok=guard('gopen again',lambda:Store(s,sid,sync=name!='o4'))
                        if ok: g=r
                    if g: guard('g catch_up',g.catch_up)
                    continue
                op=rng.choice(('add_tuple','add_tuple','remove_tuple')); t=rng.choice(POOL)
                r,ok=guard('gw '+op,lambda:getattr(g,op)(*t))
                if ok: a=rng.choice(GRID); judge('check',lambda:(a,g.check(*a,at_least=r)),floor=r)
                if name=='o4' and rng.random()<.3: guard('g catch_up',lambda:g.catch_up(batch=1)); time.sleep(.05)
                time.sleep(rng.random()*.05)
    except Exception: bad.append((name,'HARNESS',traceback.format_exc()[-1500:]))
    q.put((name,dict(cnt),bad,seen)); e.dispose()
def killer(sid,secs,seed,q,barrier):
    c=psycopg2.connect(host='127.0.0.1',port=55736,user='postgres',dbname='v',application_name='killer'); c.autocommit=True; k=c.cursor(); rng=random.Random(seed); n=0
    barrier.wait(60); end=time.time()+secs*.95
    while time.time()<end:
        time.sleep(rng.random()*.5)
        k.execute("select pid from pg_stat_activity where application_name like 'sut-%' and state<>'idle' order by random() limit 1"); r=k.fetchone()
        if r: k.execute('select pg_terminate_backend(%s)',r); n+=1
    q.put(('killer',{'kills':n},[],[]))
def main():
    rounds,secs,seed=int(sys.argv[1]),float(sys.argv[2]),int(sys.argv[3]); kill='nokill' not in sys.argv
    from tests.oracle import Oracle,OracleTuple
    m=create_engine(U,isolation_level='READ COMMITTED'); SQLModel.metadata.create_all(m)
    ctx=mp.get_context('fork'); total=collections.Counter(); fails=0; judged=0
    for i in range(rounds):
        sid=f's{seed}-{i}'; q=ctx.Queue(); names=['w1','w2','r1','ro1','b','v','o1','o2','o3','o4']
        m.dispose(); bar=ctx.Barrier(len(names)+kill); ev=ctx.Event()
        ps=[ctx.Process(target=role,args=(n,sid,secs,seed,q,bar,ev)) for n in names]+([ctx.Process(target=killer,args=(sid,secs,i+seed,q,bar))] if kill else [])
        [p.start() for p in ps]; got=[]
        for _ in ps:
            try: got.append(q.get(timeout=secs+90))
            except Exception:
                print('HUNG',[p.name for p in ps if p.is_alive()]); fails+=1; break
        [p.join(20) for p in ps]; [p.terminate() for p in ps if p.is_alive()]
        for n,c,b,_ in got:
            total.update({f'{k}':v for k,v in c.items()})
            for x in b: fails+=1; print('BAD',i,*x) if fails<12 else None
        with Session(m) as s:
            col='subject_predicate,subject_type,subject_name,relation,object_type,object_name'
            log=[tuple(r) for r in s.execute(text(f'select id,op,{col} from zanzibar_tuple_log where store_id=:s order by id'),{'s':sid})]
            tup={tuple(r) for r in s.execute(text(f'select {col} from zanzibar_relation_tuple where store_id=:s'),{'s':sid})}
            states=[(0,frozenset())]; held=set()
            for r in log:
                if (r[2:] in held)!=(r[1]=='REMOVE'): fails+=1; print('BAD LOG',i,r)
                (held.add if r[1]=='ADD' else held.discard)(r[2:]); states.append((r[0],frozenset(held)))
            if held!=tup: fails+=1; print('BAD tuples != log',i)
            cache={}
            def grid(st):
                if st not in cache:
                    o=Oracle(S,[OracleTuple(*t) for t in st]); cache[st]=[o.check(*x) for x in GRID]
                return cache[st]
            import bisect; ids=[x[0] for x in states]
            def ok(tag,r,st):
                gr=grid(st)
                if tag=='grid': return r==gr
                if tag=='check': return gr[GRID.index(tuple(r[0]))]==r[1]
                if tag=='lookup':
                    return {(t,n,rel) for t,n,rel in map(tuple,r[1]) if rel!='parent'}=={(x[4],x[5],x[3]) for x,a in zip(GRID,gr) if a and x[2]==r[0]}
                return None
            def okx(r,st):
                rel,t,n,keys,_=r; gr=grid(st); named={k[1] for k in map(tuple,keys) if k[0]=='user' and k[2]=='...'}
                true={x[2] for x,a in zip(GRID,gr) if a and x[3:]==(rel,t,n)}
                star=rel in('viewer','ok') and True
                return named<=true and (named==true or star)
            for n,c,b,seen in got:
                for h0,h1,tag,r in seen:
                    lo,hi=bisect.bisect_right(ids,h0)-1,bisect.bisect_right(ids,h1)-1
                    judged+=1
                    f=(lambda st:okx(r,st)) if tag=='expand' else (lambda st:ok(tag,r,st))
                    if not any(f(st) for _,st in states[lo:hi+1]):
                        fails+=1; print('WRONG ANSWER',i,n,tag,h0,h1,str(r)[:300]) if fails<12 else None
            try:
                b=BitmapStore(s,sid); b.catch_up(); assert b.lag()==0; total['final verify']+=b.verify()
                assert b.check_many(GRID)==grid(states[-1][1])
                # own orphan check: every key ordinal and every bit has a live, mentioned entity
                from pyroaring import BitMap
                pop=collections.defaultdict(set)
                for t,o in s.execute(text('select type,ordinal from zanzibar_bm_entity where store_id=:s and mentions>0'),{'s':sid}): pop[t].add(o)
                for ot,oo,sty,bl in s.execute(text('select obj_type,obj_ord,subj_type,blob from zanzibar_bm_obj where store_id=:s'),{'s':sid}):
                    assert oo==-1 or oo in pop[ot],'orphan obj'; assert {x&0xffff for x in BitMap.deserialize(bytes(bl))}<=pop[sty],'orphan bits'
                    total['rows']+=1
                for ot,oo,sty,bl in s.execute(text('select obj_type,subj_ord,subj_type,blob from zanzibar_bm_subj where store_id=:s'),{'s':sid}):
                    assert oo==-1 or oo in pop[sty],'orphan subj'; assert {x&0xffff for x in BitMap.deserialize(bytes(bl))}<=pop[ot],'orphan bits'
                s.rollback()
                curs=s.execute(text('select count(*) from zanzibar_index_cursor where index_store_id=:s'),{'s':sid}).scalar(); assert curs<=1; total['has index']+=curs
                s.rollback()
                if curs:
                    g=Store(s,sid); g.catch_up(); assert g.lag()==0; assert g.check_many(GRID)==grid(states[-1][1]),'graph final'
            except Exception: fails+=1; print('BAD final',i,traceback.format_exc()[-1500:])
    print('judged',judged,'fails',fails)
    for k,v in sorted(total.items()): print('  ',v,k)
if __name__=='__main__': main()
