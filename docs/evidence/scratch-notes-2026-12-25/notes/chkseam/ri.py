"""plain ReachabilityIndex against my own model: direct counts, path counts by summation, ref counts, outbox net."""
import sys,os,random,collections
A1=int(sys.argv[1]);A2=int(sys.argv[2]); H=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,H); sys.argv=['fz','widx','0','0','/dev/null']
exec(open(H+'/fz.py').read())
s_=open(H+'/brk.py').read(); i=s_.index('def eng0'); exec(s_[i:s_.index('\ndef raw')] if 'return e\ndef raw' in s_ else '')
from sqlalchemy import event
C=collections.Counter(); EX={}
def note(k,*x): C[k]+=1; EX.setdefault(k,x)
def paths(d):
    """{(a,b): n} number of paths, from direct counts {(a,b):c} of a DAG"""
    out=collections.defaultdict(list); 
    for (a,b),c in d.items(): out[a].append((b,c))
    memo={}
    def go(a):
        if a not in memo:
            m=collections.Counter()
            for b,c in out[a]:
                m[b]+=c
                for x,n in go(b).items(): m[x]+=c*n
            memo[a]=m
        return memo[a]
    return {(a,b):n for a in list(out) for b,n in go(a).items()}
def run(seed):
    r=random.Random(seed); e=eng() if DSN else eng0(); s=Session(e); s.add(IndexStore(id='s')); s.commit(); cap=r.choice([None,None,12])
    x=ReachabilityIndex(s,store_id='s',max_closure_fanout=cap); mp=core.MAX_PATH_COUNT
    nn=r.choice([6,10,18]); K=lambda i:('p' if i%3 else '...','t',f'n{i}'); O=lambda i:(('p' if i%3 else '...'),'t',f'n{i}')
    d={}; live=set(); rep=set(); at=0
    for step in range(20):
        dd,ll=dict(d),set(live); sp=None; ok=True
        for _ in range(r.choice([1,2,5,9])):
            if sp is None and r.random()<.15: sp=s.begin_nested(); keep=(dict(dd),set(ll))
            q=r.random(); a,b=r.sample(range(nn),2); 
            if r.random()<.8: a,b=min(a,b),max(a,b)
            try:
                if q<.5:
                    p=paths(dd); want=None
                    if (b,a) in p: want='cycle'
                    else:
                        an=[z for z in range(nn) if (z,a) in p]; de=[z for z in range(nn) if (b,z) in p]
                        if cap and len(an)*len(de)+len(an)+len(de)>cap: want='cap'
                        t=dict(dd); t[a,b]=t.get((a,b),0)+1
                        if not want and max(paths(t).values())>mp: want='path'
                    try: x.add_edge(*K(a),*(O(b)[0],O(b)[1],O(b)[2])); got=None
                    except AdmissionRejected as ex: got={'ClosureFanoutExceeded':'cap','PathCountExceeded':'path'}.get(type(ex).__name__,'cycle')
                    if got!=want: note('OUTCOME',seed,step,got,want)
                    # the ends stay as nodes when an edge is refused
                    ll|={a,b}
                    if got: note('refused '+got)
                    else: dd[a,b]=dd.get((a,b),0)+1
                elif q<.85:
                    if dd and r.random()<.9: a,b=r.choice(sorted(dd))
                    want=(a,b) not in dd
                    try: x.remove_edge(*K(a),*O(b)); got=False
                    except AdmissionRejected: got=True
                    if got!=want: note('OUTCOME rm',seed,step)
                    if not got:
                        dd[a,b]-=1; dd[a,b] or dd.pop((a,b))
                        for z in (a,b):
                            if not any(z in k for k in dd): ll.discard(z)
                elif q<.93 and ll:
                    z=r.choice(sorted(ll)); x.remove_node(*K(z)); 
                    nb={y for k in dd if z in k for y in k}-{z}; dd={k:v for k,v in dd.items() if z not in k}; ll.discard(z)
                    ll-={y for y in nb if not any(y in k for k in dd)}
                else:
                    p=paths(dd); g=x.check_reachable(*K(a),*O(b)); 
                    if g!=((a,b) in p): note('CHECK',seed,step)
            except Exception as ex: note('EXC '+type(ex).__name__,seed,step,str(ex)[:300]); s.close(); return
            if sp is not None and r.random()<.3:
                if r.random()<.5: sp.commit()
                else: sp.rollback(); dd,ll=keep
                sp=None
        if sp is not None: sp.commit()
        if r.random()<.15: s.rollback(); 
        else: s.commit(); d,live=dd,ll
        nm={n.id:int(n.name[1:]) for n in s.exec(select(Node))}; rc={int(n.name[1:]):n.reference_count for n in s.exec(select(Node))}
        ed={(nm.get(q.subject_id),nm.get(q.object_id)):(q.direct_edge_count,q.indirect_edge_count) for q in s.exec(select(Edge))}
        w={k:(d.get(k,0),n) for k,n in paths(d).items()}
        if ed!=w: note('EDGES',seed,step,ed.items()^w.items())
        wr={z:sum(c for k,c in d.items() if z in k) for z in live}
        if rc!=wr: note('NODES',seed,step,rc.items()^wr.items())
        for row in outbox_rows(s,'s',at):
            k=(int(row.subject_name[1:]),int(row.object_name[1:])); at=row.id
            if (k in rep)==(row.action=='ADDED'): note('REPLAY',seed,step)
            (rep.add if row.action=='ADDED' else rep.discard)(k)
        if rep!=set(w): note('REPLICA',seed,step)
        note('steps'); s.commit()
    s.close(); e.dispose(); DSN or os.unlink(e._f)
for i in range(A1,A1+A2): run(i)
print(dict(C)); [print('  ',k,str(v)[:500]) for k,v in EX.items() if v]
