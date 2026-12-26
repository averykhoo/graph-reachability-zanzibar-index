import itertools,sys,random
from tests import cascade_world as cw
from tests.cascade_world import World
S='''model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define parent: [doc]
    define r0: [user, group#member]
    define r2: r0 and r0 from parent
    define r3: r0 but not r0 from parent
    define r4: r3 from parent
    define r5: r4 or r2 from parent
    define r6: r5 but not r2
'''
from zanzibar.graphindex import overlay
overlay.PAIRS_IN_MEMORY=int(sys.argv[2])
e=cw._memory_engine(None); r=random.Random(1); bad=0
D=['d1','d2']
pool=[('...','user',f'u{i}','member','group',g) for i in range(2) for g in ('g','h')]+[('member','group',g,'r0','doc',d) for g in 'gh' for d in D]+[('...','doc',a,'parent','doc',b) for a in D for b in D]+[('...','user','u1','r0','doc',d) for d in D]
for n in range(int(sys.argv[1])):
    w=World(e,S,store_id=f'w{n}',paranoia='off'); k=r.sample(pool,r.randint(2,9))
    first,last=k[:-1],k[-1]; hist=[]
    try:
        if first: hist.append(first); w.run(*[('add',t) for t in first])
        hist.append(last); w.session.expunge_all(); w.run(('add',last))
        hist.append('rm'); w.session.expunge_all(); w.run(('remove',last))
    except Exception as x:
        if type(x).__name__=='UndeclaredRead':
            bad+=1
            if bad<4: print(x,hist)
    w.session.rollback(); w.close()
print('undeclared',bad,'of',n+1)
