"""python st.py SECONDS SEED [author|mine|blunt] : histories through zanzibar.store.Store. Stored residue (reflexive=False) against
the no-rule oracle; stored-read plan ("step 1") with an analysis against the oracle with the rule: check, lookup, lookup_reverse."""
import time, traceback
from vlib import *
from sqlmodel import Session, SQLModel, create_engine
from zanzibar.store import Store
from zanzibar.store.build import build_index, rebuild_index
from zanzibar.schema.errors import AdmissionRejected, UnsupportedByGraphIndex, ZanzibarError
from zanzibar.graphindex.wildcard import WildcardIndex
import proto as P
class A(Mine):
    def changed(s,t,p): return s.far(t,p)
mode=sys.argv[3] if len(sys.argv)>3 else 'mine'
def fixed(widx,ast):
    w=P.Step1Wildcard(widx.idx,widx.schema_info); M=Mine(ast,True,blunt='shape' if mode=='blunt' else None)
    if mode=='author': w.configure(Analysis(ast)); return w
    w.analysis=M; w.up={k:M.up(*k) for k in ast}; c=M.cross(); w.cross=set(c); w.moved={k:M.far(*k) for k in c}
    return w
def keyset(widx,ids): return {(n.type,n.name,n.predicate) for n in widx.idx._load_nodes(ids).values() if n.wildcard==''}
def compare(widx,fx,ast,M,tu,names,T,tag,dead,look):
    w=World(PAIR,tu); bad=[]; derived=widx.schema_info.derived_families; ment={(t[1],t[2]) for t in tu}|{(t[4],t[5]) for t in tu}
    on={}; off={}; subs=[(p,t,n) for (t,p) in ast for n in names+['ghost']]; objs=[(t,n,r) for (t,r) in ast for n in names+['ghost','*']]
    R=random.Random(T['compares']); T['compares']+=1
    rs={(t,n,r):widx._residue_state(r,t,n) for (t,n,r) in objs if (t,r) in derived and n!='*'}
    nid={k:v for k,v in ((s,widx.idx.resolve_node_ids([(s[0],s[1],s[2],'')]).get((s[0],s[1],s[2],''))) for s in subs)}
    for s in subs:
        a,b=w.with_rule(*s),w.no_rule(*s); node=nid[s] is not None
        kind='node' if node else ('deleted node' if s in dead else 'no node')
        if node: dead.add(s)
        for (t,n,r) in objs:
            on[s,(t,n,r)]=x=a(t,n,r); off[s,(t,n,r)]=y=b(t,n,r)
            if (t,r) in derived:
                
                if n=='*': g=False
                else:
                    st_,ne,up=rs[t,n,r]; g=nid[s] in up or ((s[1],s[0]) in st_ and nid[s] not in ne)
                if R.random()<.05:
                    T['stored: decode checked by the product read']+=1
                    if g!=widx._check_internal(s[0],s[1],s[2],r,t,n,reflexive=False): bad.append((tag,'DECODE',s,(t,n,r)))
                T['stored: userset '+kind]+=1; T['stored: userset true']+=y
                if g!=y: bad.append((tag,'STORED!=no-rule',kind,s,(t,n,r),'stored',g,'oracle',y))
            if R.random()>(.5 if x!=y else .1): continue
            g=fx.check(s[0],s[1],s[2],r,t,n); T['plan check']+=1
            if g!=x: bad.append((tag,'PLAN check',kind,s,(t,n,r),'plan',g,'oracle',x))
    for n in names+['ghost','*']:
        a=w.with_rule('...','user',n)
        for (t,o,r) in objs:
            if R.random()>.3: continue
            g=widx.check('...','user',n,r,t,o); T['person check']+=1
            if g!=a(t,o,r): bad.append((tag,'PERSON',n,(t,o,r),g))
    for (t,p) in ast:   # star usersets
        a=w.with_rule(p,t,'*')
        for (t2,o,r) in objs:
            if (t2,r) in derived:
                g=widx.check(p,t,'*',r,t2,o); T['star-subject check']+=1
                if g!=a(t2,o,r): bad.append((tag,'STAR',(p,t),(t2,o,r),g))
    if look and not bad:
        fo=[o for o in objs if o[1]!='*']
        for s in subs:
            res=fx.lookup(*s); got=keyset(widx,res.node_ids)|res.implicit_keys; T['plan lookup']+=1
            for (t,n,r) in fo:
                if ((t,n,r) in got)!=on[s,(t,n,r)] and ((t,n) in ment or (t,n)==s[1:]) and not any(m[0]==t and m[1]==r and m[2]=='all' for m in res.markers): bad.append((tag,'PLAN lookup',s,(t,n,r),not on[s,(t,n,r)]))
        save=widx._reflexive_reads
        for (t,n,r) in fo:
            for which,x,ref in (('PLAN reverse',fx,on),('STORED reverse',widx,off)):
                if ref is off:
                    if (t,r) not in derived: continue
                    widx._reflexive_reads=False
                try: res=x.lookup_reverse(r,t,n)
                finally: widx._reflexive_reads=save
                T[which]+=1; got=keyset(widx,res.node_ids)|res.implicit_keys; exc=keyset(widx,res.excluded_node_ids)|res.implicit_excluded_keys; mk={(a,b) for a,b,v in res.markers if v=='any'}
                for s in subs:
                    k=(s[1],s[2],s[0]); has=k in got or ((s[1],s[0]) in mk and k not in exc)
                    if has!=ref[s,(t,n,r)] and ((s[1],s[2]) in ment or s[1:]==(t,n)): bad.append((tag,which,s,(t,n,r),has))
    return bad
def session():
    e=create_engine('sqlite:///:memory:'); SQLModel.metadata.create_all(e); return Session(e)
def world(text,ast,seed,T,nops,nn,ow):
    global PAIR
    PAIR=asts(text); r=random.Random(seed); M=Mine(ast); names=[str(i) for i in range(1,nn+1)]; sl=slots(ast,ow)
    s1=Store(session(),'s',schema=text,object_wildcard_shapes=frozenset(ow)); s2=Store(session(),'s',schema=text,object_wildcard_shapes=frozenset(ow),sync=False)
    s3=s1; tu=[]; dead={}; hist=[]; T['worlds']+=1; T['worlds owc']+=bool(ow)
    def cmp(st,tag,widx=None,look=False):
        widx=widx or st.widx; fx=fixed(widx,ast)
        return compare(widx,fx,ast,M,tu,names,T,tag,dead.setdefault(tag.split()[0],set()),look)
    def op(kind,t):
        fs=[]
        for st in (s1,s2):
            try: getattr(st,kind+'_tuple')(*t); fs.append(True)
            except AdmissionRejected: fs.append(False)
        if fs[0]!=fs[1]:
            T['sync/async admission differ']+=1
            for st,f in zip((s1,s2),fs):          # undo on the one that took it
                if f: getattr(st,('remove' if kind=='add' else 'add')+'_tuple')(*t)
            return
        if not fs[0]: T['refused writes']+=1; return
        T[kind]+=1; hist.append((kind,t)); (tu.append if kind=='add' else tu.remove)(t)
    try:
        for i in range(nops):
            if tu and r.random()<(.55 if (i//10)%3==2 else .25): op('remove',r.choice(tu))
            else:
                t=rand_tuple(r,sl,names)
                if t in tu: continue
                op('add',t)
            if r.random()<.15: s2.catch_up(r.choice([None,1,2]))
            if i%7==6 or i==nops-1:
                b=cmp(s1,'sync',look=i%14==13 and r.random()<.3)
                if b: return b,hist
                s2.catch_up(); b=cmp(s2,'async')
                if b: return b,hist
        for bulk in (True,False):
            rep=build_index(s1.session,'s',index_store_id=f'b{bulk}',bulk=bulk); b=cmp(None,f'build bulk={bulk}',rep.widx,look=False)
            if b: return b,hist
        rebuild_index(s1.session,'s'); s1.refresh(); b=cmp(s1,'rebuilt',look=True)
        if b: return b,hist
        for t in r.sample(tu,len(tu)//2)+[None]*4:
            if t: op('remove',t)
            else:
                t=rand_tuple(r,sl,names)
                if t not in tu: op('add',t)
        s2.catch_up()
        for st,g in ((s1,'rebuilt+writes'),(s2,'async')):
            b=cmp(st,g,look=True)
            if b: return b,hist
        for t in list(tu): op('remove',t)
        s2.catch_up()
        for st,g in ((s1,'emptied'),(s2,'async')):
            b=cmp(st,g)
            if b: return b,hist
    finally:
        for st in (s1,s2): st.session.close()
    return None,hist
if __name__=='__main__':
    budget,seed=float(sys.argv[1]),int(sys.argv[2]); T=collections.Counter(); start=time.time(); fails=[]; kinds=collections.Counter()
    fx=[p.read_text() for p in sorted((ROOT/'tests/fga_schemas').glob('*.fga'))]; fx=[t for t in fx if (a:=ok(t)) and len(a)<20]
    while time.time()-start<budget and len(fails)<12:
        seed+=1; r=random.Random(seed); text=r.choice(fx) if r.random()<.12 else gen_schema(r,deep=r.choice([1,2,2,3]),star=r.choice([0,.2,.5])); ast=ok(text)
        if ast is None: continue
        M=Mine(ast)
        if not M.tainted or len(ast)>(16 if r.random()<.2 else 9): continue
        ow={k for k in ast if k not in M.tainted and r.random()<.3} if r.random()<.35 else set()
        if ow:
            from zanzibar.schema import parse_openfga_schema
            keep=set()
            for k in sorted(ow):
                try: parse_openfga_schema(text,object_wildcard_shapes=frozenset(keep|{k})); keep.add(k)
                except ValueError as e: T['owc refused: '+type(e).__name__]+=1
            ow=keep
        T['schemas tried']+=1; T['cross schemas']+=bool(M.cross())
        try: b,h=world(text,ast,seed,T,r.choice([12,24,40]),r.choice([2,2,2,3]),ow)
        except UnsupportedByGraphIndex: T['graph refuses schema']+=1; continue
        except Exception as e: b,h=[('RAISED',type(e).__name__,str(e)[:300],traceback.format_exc()[-700:])],[]
        if b: kinds[(b[0][0],b[0][1])]+=1; fails.append((seed,text,ow,h,b[:3],len(b)))
    print(f'mode {mode} last seed {seed} {time.time()-start:.0f}s'); [print('  ',k,v) for k,v in sorted(T.items())]; print('failing worlds',len(fails),dict(kinds))
    for f in sorted(fails,key=lambda f:len(f[1])+20*len(f[3]))[:3]: print('=====seed',f[0],'owc',f[2]); print(f[1]); print('ops',f[3]); print(*f[4],sep='\n')
