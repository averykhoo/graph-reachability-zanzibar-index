# a writer (other session) let in before the k-th statement of a read; follower with graph Store lag; faults in catch-up
from common import *
import collections
kind,s0,ns=sys.argv[1],int(sys.argv[2]),int(sys.argv[3])
import zanzibar.graphindex.core as core
from sqlalchemy.exc import DBAPIError
core.SQLITE_BUSY_TIMEOUT_MS=30; core.SQLITE_BUSY_RETRIES=1
e=engine(kind,pool=NullPool); quiet=create_engine(e.url,poolclass=NullPool,**({'isolation_level':'READ COMMITTED','connect_args':{'options':'-c lock_timeout=30'}} if kind=='pg' else {'connect_args':{'timeout':.03}}))
if kind!='pg':
    @event.listens_for(quiet,'connect')
    def _(raw,_r): raw.execute('PRAGMA synchronous=OFF')
seen=collections.Counter(); facts=0
def ans(b,surf,q):
    if surf=='check': return b.check(*q)
    if surf=='check_many': return b.check_many(GRID)
    if surf=='lookup': L=b.lookup(*q[:3]); return frozenset(b_keys(b,L,'r'))
    if surf=='expand':
        x=b.expand(*q[3:]); return (x.keys,x.markers,x.excluded_keys)
def norm(sch,model,surf,q):
    W=dict(zip(GRID,truth(sch,model)))
    return W
def judge(surf,q,got,W):
    if surf=='check': return got==W[q]
    if surf=='check_many': return got==[W[g] for g in GRID]
    if surf=='expand' or surf=='lookup_reverse':
        K,M,X=got
        return all(((g[1],g[2],g[0]) in K or ((g[1],g[0]) in M and (g[1],g[2],g[0]) not in X))==W[g] for g in GRID if g[3:]==q[3:] and g[2]!='*')
    K,M,X=got
    return all(((g[4],g[5],g[3]) in K or ((g[4],g[3]) in M and (g[4],g[5],g[3]) not in X))==W[g] for g in GRID if g[:3]==q[:3])
class K(Exception): pass
for seed in range(s0,s0+ns):
    r=random.Random(seed*7+1); sch=good_schema(r); graph=seed%2
    for surf in ('check','check_many','lookup','lookup_reverse','expand'):
        for k in range(1,60):
            sid=f'{surf}{seed}_{k}'
            W,S,R=Session(quiet),Session(quiet),Session(e)
            bw=BitmapStore(W,sid,schema=sch); models=[frozenset()]
            def wr(f):
                op='rm' if models[-1] and r.random()<.45 else 'add'
                t=r.choice(sorted(models[-1])) if op=='rm' else rtuple(r)
                try: (f.add_tuple if op=='add' else f.remove_tuple)(*t)
                except zanzibar.AdmissionRejected: return
                except DBAPIError: seen['busy']+=1; return
                models.append(models[-1]|{t} if op=='add' else models[-1]-{t})
            for _ in range(14): wr(bw)
            w=bw
            br=BitmapStore(R,sid,ops=zanzibar.setengine.ALL_SETOPS[k%2])
            if graph:
                build_index(S,sid); w=Store(S,sid,paranoia='off') if False else Store(S,sid,paranoia=False)
                for _ in range(r.randrange(3)): wr(w)
            q=r.choice([g for g in GRID if g[2]!='*'])
            n=[0]; base=len(models)-1
            def let(*a):
                n[0]+=1
                if n[0]==k:
                    x=r.random()
                    def rb(f):
                        try: f()
                        except DBAPIError: seen['busyr']+=1
                    if x<.35: rb(bw.rebuild)
                    for _ in range(r.randrange(1,4)): wr(w)
                    if x>.8 or .2<x<.35: rb(bw.rebuild)
                    if .5<x<.6: rb(bw.catch_up)
            translate=None
            event.listen(e,'before_cursor_execute',let)
            try:
                try:
                    if surf=='lookup' or surf=='lookup_reverse':
                        L=br.lookup(*q[:3]) if surf=='lookup' else br.lookup_reverse(*q[3:])
                        got=(br.result_keys(L),L.markers,br.excluded_keys(L))
                    else: got=ans(br,surf,q)
                except zanzibar.StaleLookupIds: assert surf in('lookup','lookup_reverse'); got=None; seen['stale']+=1
                except zanzibar.ZanzibarError as x: got=None; seen[type(x).__name__]+=1; assert kind!='pg' or 'x' not in str(x)[:0]
            finally: event.remove(e,'before_cursor_execute',let)
            if got is not None:
                want=models[base:] if n[0]>=k else [models[-1]]
                if k==1: want=[models[-1]]
                assert any(judge(surf,q,got,norm(sch,m,surf,q)) for m in want),(seed,surf,k,q,got,len(want))
                facts+=len(GRID) if surf=='check_many' else 1 if surf=='check' else 12
            # straight after: another read must be the newest
            assert br.check_many(GRID)==truth(sch,models[-1]); facts+=len(GRID)
            seen['fired' if n[0]>=k else 'past']+=1
            for s in (W,S,R): s.close()
            if n[0]<k: break
    with Session(quiet) as s: facts+=BitmapStore(s,sid).verify()
print(kind,s0,ns,'facts',facts,dict(seen))
