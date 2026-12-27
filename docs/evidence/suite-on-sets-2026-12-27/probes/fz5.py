import sys, warnings, random, json, collections
warnings.filterwarnings('ignore')
T='/tmp/scratch/wt/setcensus'
sys.path.append(T+'/tests')
from oracle import Oracle, OracleTuple
from sqlalchemy import text
from sqlmodel import SQLModel, Session, create_engine
from zanzibar.store import Store
SCHEMA = """model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type page
  relations
    define parent: [page]
    define entry: [user, user:*, group#member, group:*#member]
    define blocked: [user, group#member]
    define hidden: [user]
    define view: entry but not blocked
    define final: view from parent but not hidden
    define both: entry and blocked
"""
U='abc'; P=['p0','p1','p2']; G=['g','h']
def pool():
    out=[]
    for p in P:
        for u in U+'*': out.append((f'user:{u}','entry',f'page:{p}'))
        for u in U: out += [(f'user:{u}','blocked',f'page:{p}'), (f'user:{u}','hidden',f'page:{p}')]
        for g in G: out += [(f'group:{g}#member','entry',f'page:{p}'), (f'group:{g}#member','blocked',f'page:{p}')]
    out += [('page:p0','parent','page:p1'), ('page:p1','parent','page:p2'), ('page:p0','parent','page:p2')]
    for g in G:
        for u in U: out.append((f'user:{u}','member',f'group:{g}'))
    out.append(('group:h#member','member','group:g'))
    return out
def ot(t):
    s,r,o=t; st_,sn=s.split(':',1); sp='...'
    if '#' in sn: sn,sp=sn.split('#')
    ot_,on=o.split(':')
    return OracleTuple(sp,st_,sn,r,ot_,on)
def run(seed, verbose=False, paranoia='off', steps=14, batch=4):
    rnd=random.Random(seed)
    cand=rnd.sample([('user:*','entry','page:p0'),('group:g#member','blocked','page:p0'),('group:g#member','entry','page:p0'),('user:a','member','group:g'),('user:a','blocked','page:p0'),('group:h#member','member','group:g'),('user:b','member','group:h'),('page:p0','parent','page:p1'),('user:*','entry','page:p1'),('group:g#member','blocked','page:p1'),('group:*#member','entry','page:p0'),('group:h#member','blocked','page:p0'),('group:*#member','entry','page:p1'),('user:a','blocked','page:p1')],rnd.choice((3,4,5,6,7)))
    e=create_engine('sqlite://'); SQLModel.metadata.create_all(e)
    found=collections.Counter(); hist=[]
    with Session(e) as s:
        st=Store(s,'st',schema=SCHEMA,sync=False,paranoia=paranoia)
        have=set()
        for step in range(steps):
            ops=[]
            for _ in range(rnd.randint(1,batch)):
                t=rnd.choice(cand)
                if t in have and rnd.random()<0.4:
                    ops+=[('remove_tuple',t),('add_tuple',t)]; continue
                if t in have: ops.append(('remove_tuple',t)); have.remove(t)
                else: ops.append(('add_tuple',t)); have.add(t)
            hist.append(ops)
            try:
                for op,t in ops: getattr(st,op)(*t)
                st.catch_up()
            except Exception as ex:
                found['RAISED catch_up/write '+type(ex).__name__+' '+str(ex).split('] ')[-1][:40]]+=1
                break
            orc=Oracle(SCHEMA,[ot(t) for t in sorted(have)])
            for p in P:
              for r in ('view','final','both'):
                for u in U+'z':
                    g=st.widx.check('...','user',u,r,'page',p); o=orc.check('...','user',u,r,'page',p)
                    if g!=o: found['STALE ALLOW' if g else 'wrong deny']+=1
                    if g!=o and verbose: print(step,p,r,u,g,o)
                for gg in 'gh':
                    g=st.widx.check('member','group',gg,r,'page',p); o=orc.check('member','group',gg,r,'page',p)
                    if g!=o: found['userset STALE ALLOW' if g else 'userset wrong deny']+=1
                try: st.lookup_reverse(r,f'page:{p}')
                except Exception as ex: found['lookup_reverse '+type(ex).__name__]+=1
            for u in U:
                try: st.lookup(f'user:{u}') 
                except Exception as ex: found['lookup '+type(ex).__name__]+=1
            live={n[0] for n in s.connection().execute(text('select id from zanzibar_node'))}
            for neg,upos in s.connection().execute(text('select neg,upos from zanzibar_residue')):
                if set(json.loads(neg))-live: found['dead id in neg']+=1
                if set(json.loads(upos))-live: found['dead id in upos']+=1
            s.commit()
    return found, hist
if __name__=='__main__':
    total=collections.Counter(); first={}
    import time; t0=time.time()
    seed=0
    while time.time()-t0<int(sys.argv[1]) and seed<int(sys.argv[2]):
        f,_=run(seed, paranoia=sys.argv[3])
        for k in f:
            total[k]+=1; first.setdefault(k,seed)
        seed+=1
    print('worlds',seed,'worlds with each finding',dict(total),'first seeds',first)
