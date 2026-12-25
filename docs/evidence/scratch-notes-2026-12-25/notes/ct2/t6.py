from cm import *
from sqlalchemy import text
url=sys.argv[1]; pg=url.startswith('pg')
e=eng(url,fresh=True); x,y=Session(e),Session(e)
b=BitmapStore(x,'z',schema=S1); b.add_tuple('user:u0','viewer','doc:d'); other=BitmapStore(Session(e),'other',schema=S1)
build_index(y,'z'); g=Store(y,'z'); t1=g.add_tuple('user:u1','viewer','doc:d'); t2=g.remove_tuple('user:u0','viewer','doc:d')
def tr(f):
    try: return f()
    except Exception as z: return type(z).__name__+': '+str(z).split('\n')[0][:120]
if pg:
    ro=create_engine(e.url,isolation_level='READ COMMITTED',connect_args={'options':'-c default_transaction_read_only=on'},pool_size=1,max_overflow=0,pool_timeout=1)
    with Session(ro) as s:
        q=BitmapStore(s,'z'); print('ro lag',tr(lambda:q.check('user:u0','viewer','doc:d'))); print('ro token old',q.check('user:u0','viewer','doc:d',at_least=t1-1) if tr(lambda:q.lag())==2 else tr(lambda:q.lag())); print('ro catch_up',tr(q.catch_up)); print('ro write',tr(lambda:q.add_tuple('user:u2','viewer','doc:d'))); print('ro rebuild',tr(q.rebuild)); print('ro verify',tr(q.verify))
        b.catch_up(); print('ro now',q.check('user:u0','viewer','doc:d'),q.check('user:u1','viewer','doc:d'),q.verify())
for iso in ('REPEATABLE READ','SERIALIZABLE','AUTOCOMMIT'):
    if pg or iso!='REPEATABLE READ':
        i=eng(url,isolation_level=iso) if not pg else create_engine(e.url,isolation_level=iso)
        with Session(i) as s: print(iso,tr(lambda:BitmapStore(s,'z'))if 1 else 0); print('   build',tr(lambda:build_bitmap_view(s,'z')))
b.catch_up()
# tokens
h=b.watermark(); o=other.add_tuple('user:u0','own','doc:d')
for k in (0,1,h,h+1,o,o+5,-1,True,'1',2**62,2**70): print('token',k,tr(lambda:b.check('user:u1','viewer','doc:d',at_least=k)),'| lag surface',tr(lambda:type(b.lookup('user:u1',at_least=k)).__name__))
# held lock by another writer: read beside an open TupleSource transaction (uncommitted)
s2=Session(e); ts=TupleSource(s2,'z')
if pg: s2.execute(text("set lock_timeout='300ms'"))
ts.remove('user:u1','viewer','doc:d'); print('beside uncommitted',b.check('user:u1','viewer','doc:d'),b.lag()); s2.commit()
print('after commit',b.check('user:u1','viewer','doc:d'),b.lag(),b.verify())
# caller's open tx, then reads with lag inside the same session
g2=Store(Session(e),'z'); x.execute(select(T.c.id)).all(); g2.add_tuple('user:u3','viewer','doc:d')
print('in caller tx',b.check('user:u3','viewer','doc:d'),x.in_transaction()); x.rollback()
# savepoint of the caller, pending rows
x.begin_nested(); print('sp write',tr(lambda:b.add_tuple('user:u2','viewer','doc:d'))); x.rollback()
# one-connection pool: reads, lag, write
p1=eng(url,pool_size=1,max_overflow=0,pool_timeout=1)
with Session(p1) as s:
    q=BitmapStore(s,'z'); g2.remove_tuple('user:u3','viewer','doc:d'); print('pool1',q.check('user:u3','viewer','doc:d'),q.lag(),q.verify()); tr(lambda:q.add_tuple('user:u2','viewer','doc:d')); print(q.check('user:u2','viewer','doc:d'))
# changed schema
print('schema',tr(lambda:BitmapStore(Session(e),'z',schema=S2))); print('other wildcard shapes',tr(lambda:BitmapStore(Session(e),'z',schema=S1,object_wildcard_shapes=frozenset({('doc','viewer')}))))
print('same text spaced',type(BitmapStore(Session(e),'z',schema=S1.replace('\n','\n\n'))).__name__)
