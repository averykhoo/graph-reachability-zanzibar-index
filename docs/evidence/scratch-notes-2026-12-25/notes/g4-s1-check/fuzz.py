from common import *
from tests.oracle import Oracle,OracleTuple
from zanzibar.graphindex.invariants import snapshot_rows
SC='''model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type folder
  relations
    define parent: [folder]
    define banned: [user, group#member]
    define viewer: [user, user:*, group#member] or viewer from parent
    define can: viewer but not banned
type doc
  relations
    define parent: [folder]
    define req: [user, user:*, group#member]
    define blocked: [user, group#member]
    define viewer: ([user, group#member] or can from parent) but not blocked
    define both: viewer and req
'''
def gen(r):
    u=lambda: r.choice([f'user:u{r.randrange(4)}',f'group:g{r.randrange(3)}#member'])
    k=r.randrange(9)
    if k<2: return u(),'member',f'group:g{r.randrange(3)}'
    if k==2: return f'folder:f{r.randrange(3)}','parent',f'folder:f{r.randrange(3)}'
    if k==3: return f'folder:f{r.randrange(3)}','parent',f'doc:d{r.randrange(3)}'
    if k==4: return r.choice([u(),'user:*']),'viewer',f'folder:f{r.randrange(3)}'
    if k==5: return u(),'banned',f'folder:f{r.randrange(3)}'
    if k==6: return r.choice([u(),'user:*']),'req',f'doc:d{r.randrange(3)}'
    return u(),r.choice(['blocked','viewer']),f'doc:d{r.randrange(3)}'
G=[(u,rel,t,o) for u in ('u0','u1','u2','u3','ghost') for t,rs,os in (('doc',('viewer','both'),('d0','d1','d2')),('folder',('can','viewer'),('f0','f1','f2'))) for rel in rs for o in os]
def run(seed,forms,n=40):
    r=random.Random(seed); E={}
    for f in forms:
        if f.startswith('sq'):
            e=create_engine('sqlite://'); event.listen(e,'connect',lambda raw,_:raw.execute('PRAGMA foreign_keys=ON')); SQLModel.metadata.create_all(e)
        else:
            e=pg({'old':'a','new':'b','mid':'c'}[f]); (fresh if f=='new' else old)(e)
        s=Session(e); E[f]=[e,s,Store(s,'g',schema=SC),]
    held=set(); allow=refused=0
    for i in range(n):
        if i==n//2 and 'mid' in E:
            E['mid'][1].close(); up(E['mid'][0]); s=Session(E['mid'][0]); E['mid'][1:]=[s,Store(s,'g')]
        if held and r.random()<.45: op='remove_tuple'; t=r.choice(sorted(held))
        else: op='add_tuple'; t=gen(r)
        res={}
        for f,(e,s,st) in E.items():
            try: getattr(st,op)(*t); res[f]='ok'
            except Exception as x: s.rollback(); res[f]=type(x).__name__; 
        assert len(set(res.values()))==1,(seed,i,op,t,res)
        if res[forms[0]]=='ok': (held.discard if op[0]=='r' else held.add)(t)
        else:
            refused+=1; assert 'Integrity' not in res[forms[0]],res
        if i%4==3 or i==n-1:
            ref=Oracle(SC,[OracleTuple((a.partition('#')[2] or '...'),*a.partition('#')[0].split(':'),b,*o.split(':')) for a,b,o in sorted(held)])
            want=[ref.check('...','user',u,rel,t_,o) for u,rel,t_,o in G]; allow+=sum(want)
            snaps=[]
            for f,(e,s,st) in E.items():
                got=[st.check(f'user:{u}',rel,f'{t_}:{o}') for u,rel,t_,o in G]
                assert got==want,(seed,i,f,[(g,a,b) for g,a,b in zip(G,got,want) if a!=b])
                snaps.append(snapshot_rows(s,'g'))
            assert all(x==snaps[0] for x in snaps),(seed,i)
    for e,s,_ in E.values(): s.close(); e.dispose()
    return allow,refused
if __name__=='__main__':
    a,b=map(int,sys.argv[1:3]); A=R=0
    for seed in range(a,b): x,y=run(seed,sys.argv[3].split(',')); A+=x;R+=y
    print('ok',b-a,'seeds allows',A,'refused',R)
