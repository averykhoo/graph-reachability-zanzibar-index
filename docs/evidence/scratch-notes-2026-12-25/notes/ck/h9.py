from common import *
from zanzibar.store import TupleSource
from tests.test_bitmap_read_isolation import SCHEMA,U_VIEWS_D,U_BLOCKED,X_VIEWS_D
OK=U_VIEWS_D[:3]+('ok','doc','d')
kind=sys.argv[1]; e=engine(kind,pool=NullPool); n=0
for seed in range(6):
    r=random.Random(seed+50); sch=good_schema(r); sid=f'ts{seed}'; A,B,C=Session(e),Session(e),Session(e)
    b=BitmapStore(A,sid,schema=sch); t=TupleSource(B,sid); c=BitmapStore(C,sid); model=frozenset()
    for i in range(80):
        x=r.choice(sorted(model)) if model and r.random()<.45 else rtuple(r); ts=r.random()<.6
        try:
            if ts: (t.remove if x in model else t.add)(*x); B.commit() if r.random()<.8 else (B.rollback(),(_ for _ in ()).throw(KeyError()))
            else: (b.remove_tuple if x in model else b.add_tuple)(*x)
            model=model-{x} if x in model else model|{x}
        except KeyError: pass
        except zanzibar.AdmissionRejected: B.rollback()
        if r.random()<.3: n+=surfaces(r.choice([b,c]),sch,model,r)
    b.verify(); assert state(e,sid)[0]==model
s,s2=Session(e),Session(e); b=BitmapStore(s,'big',schema=SCHEMA); t=TupleSource(s2,'big')
for i in range(2300): t.add('...','user',f'u{i}','viewer','doc',f'd{i%7}')
t.add(*U_VIEWS_D); t.add(*U_BLOCKED); s2.commit(); assert b.lag()==2302
assert b.check(*OK) is False and b.check(*U_VIEWS_D) and b.lag()==0; b.verify()
for i in range(1200): t.remove('...','user',f'u{i}','viewer','doc',f'd{i%7}')
s2.commit(); b.remove_tuple(*U_BLOCKED); assert b.lag()==0 and b.check(*OK); b.verify()
print(kind,'facts',n,'ok')
