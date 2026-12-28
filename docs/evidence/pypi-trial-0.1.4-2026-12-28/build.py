import json, warnings, random; warnings.simplefilter('ignore')
import zanzibar
from sqlmodel import SQLModel, Session, create_engine
from zanzibar import Store, AdmissionRejected
print(zanzibar.__version__)
S="""model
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
    define ok: viewer but not banned
type doc
  relations
    define parent: [folder]
    define approved: [user]
    define banned: [user, group#member]
    define can: (ok from parent and approved) but not banned
"""
engine=create_engine('sqlite:///store.db'); SQLModel.metadata.create_all(engine)
rnd=random.Random(5)
U=['user:u%d'%i for i in range(5)]; G=['group:g%d'%i for i in range(3)]; F=['folder:f%d'%i for i in range(4)]; D=['doc:d%d'%i for i in range(3)]
def fill(st,n):
    live=[]
    for i in range(n):
        if live and rnd.random()<0.3: st.remove_tuple(*live.pop(rnd.randrange(len(live)))); continue
        gm=rnd.choice(G)+'#member'
        tp=rnd.choice([(rnd.choice(U),'member',rnd.choice(G)),(gm,'member',rnd.choice(G)),(rnd.choice(F),'parent',rnd.choice(F)),
          (rnd.choice(U+['user:*',gm]),'viewer',rnd.choice(F)),(rnd.choice(U+[gm]),'banned',rnd.choice(F)),(rnd.choice(F),'parent',rnd.choice(D)),
          (rnd.choice(U),'approved',rnd.choice(D)),(rnd.choice(U+[gm]),'banned',rnd.choice(D))])
        try: st.add_tuple(*tp)
        except AdmissionRejected: continue
        if tp not in live: live.append(tp)
with Session(engine) as s: fill(Store(s,'my-app',schema=S),200)
with Session(engine) as s: fill(Store(s,'other',schema=S),80)
with Session(engine) as s:
    w=Store(s,'lagging',schema=S,sync=False); fill(w,60); print('lag', w.lag())
