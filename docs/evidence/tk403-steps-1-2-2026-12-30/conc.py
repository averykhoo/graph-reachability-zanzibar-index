# two real writers on one store on PostgreSQL through Store, same documents created by both
import sys, threading, warnings; warnings.simplefilter('ignore')
from sqlalchemy import create_engine
from sqlmodel import SQLModel, Session
from zanzibar.store import Store
from tests.oracle import Oracle, OracleTuple
import random
e = create_engine(sys.argv[1]); SQLModel.metadata.create_all(e)
S='''model
  schema 1.1
type user
type team
  relations
    define member: [user]
type doc
  relations
    define ok: [team#member]
    define no: [user]
    define g: [user, team#member]
    define view: (g and ok) but not no
'''
import time; sid=f's{time.time()}'
s0=Session(e); st=Store(s0,sid,schema=S,sync=False); base=[]
for i in range(40):
    for t in ((f'team:t#member','g',f'doc:d{i}'),(f'team:o#member','ok',f'doc:d{i}')): st.add_tuple(*t); base.append(t)
st.catch_up()
errs=[]; stored=[set(),set(),set()]
def work(n):
    r=random.Random(n)
    try:
        with Session(e) as s:
            w=Store(s,sid,sync=n!=2); mine=stored[n]
            for j in range(30):
                t=(f'user:w{n}{r.randrange(3)}', *r.choice([('member','team:t'),('member','team:o'),('no',f'doc:d{r.randrange(4)}'),('g',f'doc:d{r.randrange(50)}')]))
                if t in mine: w.remove_tuple(*t); mine.discard(t)
                else: w.add_tuple(*t); mine.add(t)
                if n==2 and j%7==0: w.catch_up()
    except Exception as x: errs.append((n,type(x).__name__,str(x)[:300]))
th=[threading.Thread(target=work,args=(n,)) for n in range(3)]
[t.start() for t in th]; [t.join() for t in th]
s=Session(e); w=Store(s,sid); w.catch_up()
al=base+[t for m in stored for t in m]
def six(u,rel,o):
    ut,un=u.split(':'); p='...'
    if '#' in un: un,p=un.split('#')
    return (p,ut,un,rel,*o.split(':'))
O=Oracle(S,[OracleTuple(*six(*t)) for t in al]); bad=0; n=0
for a in range(3):
    for b in range(3):
        for d in range(0,50):
            q=six(f'user:w{a}{b}','view',f'doc:d{d}'); n+=1; bad+= w.check(*q)!=O.check(*q)
print('errors',errs,'checked',n,'bad',bad,'stored',len(al))
