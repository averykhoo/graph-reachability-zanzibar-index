"""long chain / dense cycle through bulk; closed form"""
from g import *; import resource
from sqlmodel import insert
from zanzibar.setengine.models import RelationTuple
S='''type user
type page
  relations
    define parent: [page]
    define entry: [user, user:*]
    define hidden: [user]
    define can_view: (entry or can_view from parent) but not hidden
'''
def go(facts,label,chk):
    F='/var/tmp/chkstream-big.db'; import os
    for z in ('','-wal','-shm','-journal'):
        if os.path.exists(F+z): os.remove(F+z)
    e=create_engine('sqlite:///'+F); SQLModel.metadata.create_all(e)
    with Session(e) as s:
        save_schema(s,'src',S); s.execute(insert(RelationTuple),[dict(store_id='src',subject_predicate=f[0],subject_type=f[1],subject_name=f[2],relation=f[3],object_type=f[4],object_name=f[5]) for f in facts]); s.commit()
        t=time.time(); 
        rep=build_index(s,'src'); t=time.time()-t
        print(label,rep.constructor,round(t,1),'s',resource.getrusage(resource.RUSAGE_SELF).ru_maxrss>>10,'MB edges',s.execute(text('select count(*) from zanzibar_edge')).scalar(),'residue',s.execute(text('select count(*),sum(length(upos)) from zanzibar_residue')).one(),flush=True)
        chk(rep.widx); 
    os.remove(F)
P=lambda a,b:('...','page',f'p{a}','parent','page',f'p{b}')
U=lambda u,r,p:('...','user',u,r,'page',f'p{p}')
def ch(n):
    def k(w):
        q=lambda u,p:w.check('...','user',u,'can_view','page',f'p{p}')
        assert q('root',0) and q('root',n//2-1) and not q('root',n//2) and not q('root',n-1)
        assert q('mid',n-1) and not q('mid',n//3-1) and q('mid',n//3)
    r=list(range(n)); f=[P(i,i+1) for i in range(n-1)]; random.Random(1).shuffle(f)
    go(f+[U('root','entry',0),U('root','hidden',n//2),U('mid','entry',n//3)],f'chain {n}',k)
def dense(n):
    def k(w):
        assert all(w.check('...','user','x','can_view','page',f'p{i}')==(i%7!=3) for i in range(n))
        assert w.check('...','user','anyone','can_view','page',f'p{n-1}')
    go([P(i,j) for i in range(n) for j in range(n) if i!=j]+[U('x','entry',0),U('*','entry',1)]+[U('x','hidden',i) for i in range(n) if i%7==3],f'dense {n}',k)
def ring(n):
    def k(w): assert w.check('...','user','x','can_view','page',f'p{n-1}') and w.check('...','user','x','can_view','page','p0')
    f=[P(i,(i+1)%n) for i in range(n)]; random.Random(2).shuffle(f); go(f+[U('x','entry',5)],f'ring {n}',k)
for x in sys.argv[1:]:
    k,n=x.split(':'); {'chain':ch,'dense':dense,'ring':ring}[k](int(n))
