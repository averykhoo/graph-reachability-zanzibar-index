"""directed: long page chains, dense cycles, cycles with mixed types, groups diamonds"""
from g import *
C='''type user
type group
  relations
    define ban: [user, user:*]
    define member: [user, user:*, group#member] but not ban
type folder
  relations
    define parent: [folder, page]
    define ok: [user, user:*, group#member]
    define view: (ok or view from parent) but not hid
    define hid: [user, group#member]
type page
  relations
    define parent: [folder, page]
    define ent: [user, user:*, group#member]
    define lock: [user, user:*, group#member]
    define deny: [user]
    define edit: (ent or edit from parent) and lock
    define view: (edit or ent or view from parent) but not deny
    define share: [page#view, page#share, group#member] or view
    define both: share and (view from parent or lock)
'''
def dw(kind,sd):
    r=random.Random(f'{kind}{sd}'); n=r.choice((4,8,14)); 
    ps=[('page',f'p{i}') for i in range(n)]+[('folder',f'f{i}') for i in range(n//2)]; us=['u0','u1','u2','u3']; gs=['g0','g1','g2','g3','g4']
    f=[]
    if kind=='dense':
        f+=[('...',*a,'parent',*b) for a in ps for b in ps if a!=b and r.random()<r.choice((.15,.5,.95))]
    elif kind=='ring':
        q=ps[:]; r.shuffle(q); f+=[('...',*q[i],'parent',*q[(i+1)%len(q)]) for i in range(len(q))]
        for _ in range(r.choice((0,1,3))): a,b=r.sample(ps,2); f.append(('...',*a,'parent',*b))
    else:
        q=ps[:]; r.shuffle(q); f+=[('...',*q[i],'parent',*q[i+1]) for i in range(len(q)-1)]
    if kind!='chain0':
        f+=[('member','group',a,'member','group',b) for a in gs for b in gs if a!=b and r.random()<.35]
    f+=[('...','user',r.choice(us+['*']),r.choice(('member','member','ban')),'group',g) for g in gs for _ in range(2)]
    for t,o in ps:
        for rel,cand in ((('ok',us+['*']),('hid',us)) if t=='folder' else (('ent',us+['*']),('lock',us+['*']),('lock',us+['*']),('deny',us))):
            if r.random()<.4: f.append(('...','user',r.choice(cand),rel,t,o))
            if r.random()<.25 and rel!='deny': f.append(('member','group',r.choice(gs),rel,t,o))
        if t=='page':
            for q2 in ps:
                if q2[0]=='page' and r.random()<.2: f.append((r.choice(('view','share')),*q2,'share',t,o))
            if r.random()<.2: f.append(('member','group',r.choice(gs),'share',t,o))
    f=list(dict.fromkeys(f)); r.shuffle(f); return C,frozenset(),f
