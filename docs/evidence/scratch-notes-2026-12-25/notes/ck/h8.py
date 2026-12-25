from common import *
from sqlalchemy.exc import OperationalError
from tests.test_bitmap_read_isolation import SCHEMA,U_VIEWS_D,U_BLOCKED,X_VIEWS_D
OK=U_VIEWS_D[:3]+('ok','doc','d')
kind=sys.argv[1]; e=engine(kind,pool=NullPool); r=random.Random(3); n=0
# one session for both stores; also autoflush off
for af in (True,False):
    s=Session(e,autoflush=af); sid=f'one{af}'; sch=good_schema(r)
    BitmapStore(s,sid,schema=sch); build_index(s,sid); g=Store(s,sid,paranoia='full'); b=BitmapStore(s,sid); model=frozenset()
    for i in range(80):
        t=r.choice(sorted(model)) if model and r.random()<.45 else rtuple(r)
        try:
            if t in model: g.remove_tuple(*t); model-={t}
            else: g.add_tuple(*t); model|={t}
        except zanzibar.AdmissionRejected: pass
        if r.random()<.3: b.catch_up()
        if r.random()<.5: g.check(*GRID[0])
        if r.random()<.6: n+=surfaces(b,sch,model,r); assert g.check_many(GRID)==truth(sch,model)
        if r.random()<.1: b.rebuild()
    b.verify()
print(kind,'same session facts',n)
# one transient failure in a read's catch-up: who can read afterwards?
s,s2,s3=Session(e),Session(e),Session(e)
BitmapStore(s,'tr',schema=SCHEMA).add_tuple(*U_VIEWS_D); build_index(s,'tr'); g=Store(s,'tr',paranoia=False); b=BitmapStore(s2,'tr'); g.add_tuple(*X_VIEWS_D)
fired=[]
def h(c,cu,st,*a):
    if not fired and st.startswith('INSERT INTO zanzibar_bm'): fired.append(1); raise OperationalError(st,{},Exception('canceling statement due to statement timeout'))
event.listen(e,'before_cursor_execute',h)
for x in (b,b,BitmapStore(s3,'tr')):
    try: print(x.check(*OK))
    except Exception as z: print(type(z).__name__,str(z)[:140])
g.add_tuple('...','user','z','viewer','doc','d')
try: print(b.check(*OK))
except Exception as z: print('after another graph write',type(z).__name__)
print('manual catch_up',b.catch_up(),b.check(*OK))
