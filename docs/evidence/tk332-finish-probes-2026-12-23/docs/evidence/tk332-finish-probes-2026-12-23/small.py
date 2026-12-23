import warnings, os; warnings.simplefilter('ignore')
from sqlalchemy import create_engine, event, text
from sqlalchemy.schema import CreateTable
from sqlalchemy.dialects import postgresql
from sqlmodel import Session, SQLModel
from zanzibar.bitmapengine import BitmapEngine, BmEntity, BmSubj, BmStore, BmObj
# 1 column types on PostgreSQL
for m in (BmStore, BmEntity, BmSubj, BmObj):
    ddl = str(CreateTable(m.__table__).compile(dialect=postgresql.dialect()))
    print(m.__name__, [l.strip() for l in ddl.splitlines() if 'INT' in l or 'SERIAL' in l])
# 2 the epoch repeats after a rollback, with other content
S = 'type user\ntype doc\n  relations\n    define viewer: [user]\n'
e = create_engine('sqlite:///:memory:'); SQLModel.metadata.create_all(e); s = Session(e)
b = BitmapEngine(s, 'x', S); s.commit()
b.add('...','user','u','viewer','doc','d1'); s1 = (b.store.epoch(), b.store.generation(), set(b.lookup_ordinals('...','user','u','doc','viewer'))); s.rollback()
b.add('...','user','u','viewer','doc','d2'); s2 = (b.store.epoch(), b.store.generation(), set(b.lookup_ordinals('...','user','u','doc','viewer'))); s.commit()
print('epoch,gen,ordinals', s1, 'd1 rolled back |', s2, 'd2', 'names now', b.store.names('doc', s1[2]))
# same tuple set reached by two routes: equal fingerprint, other ordinals
f1 = BitmapEngine(s, 'y', S); f1.add('...','user','u','viewer','doc','d1'); fp1=(f1.store.fingerprint(), f1.store.generation(), f1.store.ordinal('doc','d1')); s.rollback()
f1 = BitmapEngine(s, 'y', S); f1.add('...','user','u','viewer','doc','d2'); f1.remove('...','user','u','viewer','doc','d2'); f1.add('...','user','u','viewer','doc','d1')
print('fingerprint equal', fp1[0]==f1.store.fingerprint(), 'gen', fp1[1], f1.store.generation(), 'ordinal of d1', fp1[2], f1.store.ordinal('doc','d1'))
# 3 a many-statement read on SQLite mixes two states
p='torn.db'
if os.path.exists(p): os.remove(p)
e = create_engine('sqlite:///'+p)
@event.listens_for(e,'connect')
def w(c,_): c.execute('PRAGMA journal_mode=WAL')
SQLModel.metadata.create_all(e); r, w1 = Session(e), Session(e)
T='type user\ntype group\n  relations\n    define member: [user]\ntype doc\n  relations\n    define viewer: [user, group#member]\n'
bw = BitmapEngine(w1,'z',T); bw.add('...','user','u','member','group','g'); w1.commit()
br = BitmapEngine(r,'z',T); r.commit()
orig = br.store.subj_rows; n=[0]
def hook(*a, **k):
    if not n[0] and a[1]=='viewer':
        n[0]=1
        # one writer: first take u out of g, commit; then grant g on doc d. u never could see d.
        bw.remove('...','user','u','member','group','g'); w1.commit()
        bw.add('member','group','g','viewer','doc','d'); w1.commit()
    return orig(*a, **k)
br.store.subj_rows = hook
print('torn check on SQLite, never true in any state:', br.check('...','user','u','viewer','doc','d'), 'writer ran', n)
# 4 pyroaring features
import pyroaring; print('pyroaring', pyroaring.__version__, hasattr(pyroaring,'BitMap64'))
bm = pyroaring.BitMap(range(0,1000,3)); print('rank/select', bm.rank(30), bm[5], [x for x in bm[10:13]], hasattr(bm,'iter_equal_or_larger'))
