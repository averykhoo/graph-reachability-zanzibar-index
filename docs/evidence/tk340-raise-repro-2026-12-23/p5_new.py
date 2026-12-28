import os, tempfile, warnings
warnings.simplefilter('ignore')
from sqlalchemy import event, update, delete
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, SQLModel, create_engine, select
from tests.test_tk339_paranoia_worklist import _make, _populate, _commit, _ghost
from zanzibar.graphindex import ReachabilityIndex, IndexStore
from zanzibar.graphindex.models import Edge
from zanzibar.graphindex.invariants import install_paranoia
from zanzibar.graphindex.outbox import outbox_watermark, prune_outbox
from zanzibar.store import Store, rebuild_index

real = ReachabilityIndex._flush_outbox


def stub(self):
    self._outbox_buffer = []


def c(name, s, f=None):
    try:
        (f or (lambda: _commit(s)))()
        print(name, '-> ok')
    except Exception as e:
        print(name, '->', type(e).__name__, str(e)[:150])


def fresh(par='full'):
    s, w, g, si = _make(True, par)
    _populate(w)
    _commit(s)
    return s, w, g, si


def add(w, u, g='g2'):
    w.add_tuple('...', 'user', u, 'member', 'group', g)


def rem(w, u, g='g2'):
    w.remove_tuple('...', 'user', u, 'member', 'group', g)


def silent(w, u):
    ReachabilityIndex._flush_outbox = stub
    add(w, u)
    w.idx.session.flush()
    ReachabilityIndex._flush_outbox = real


# 1 Core delete then raw ORM reinsert of the same pair
s, w, g, _ = fresh()
e = s.exec(select(Edge)).first()
v = (e.subject_id, e.object_id, e.direct_edge_count, e.indirect_edge_count)
s.execute(delete(Edge).where(Edge.subject_id == v[0], Edge.object_id == v[1]))
s.add(Edge(store_id='test', subject_id=v[0], object_id=v[1], direct_edge_count=v[2], indirect_edge_count=v[3]))
c('1 Core delete + raw ORM reinsert same pair (healthy)', s)
# 2
s, w, g, _ = fresh()
add(w, 'carol')
s.execute(update(Edge).where(Edge.store_id == 'test').values(derived=Edge.derived))
rem(w, 'carol')
add(w, 'dave')
c('2 ORM+Core mix', s)
# 3 raise mid txn
for pre in (False, True):
    s, w, g, si = fresh('residue')
    add(w, 'carol')
    add(w, 'dave')
    s.flush()
    if pre:
        s.execute(update(Edge).values(derived=Edge.derived))
    install_paranoia(s, 'test', si, level='full')
    rem(w, 'carol')
    add(w, 'erin')
    rem(w, 'alice')
    c(f'3 raise mid-txn core={pre}', s)
    add(w, 'zed')
    c('3 next', s)
    s, w, g, si = fresh('residue')
    add(w, 'carol')
    s.flush()
    install_paranoia(s, 'test', si, level='full')
    rem(w, 'carol')
    s.rollback()
    c('3b raise, rollback, commit', s)
    add(w, 'carol')
    c('3b next', s)
s, w, g, si = fresh('residue')
silent(w, 'carol')
install_paranoia(s, 'test', si, level='full')
add(w, 'dave')
c('3c unreported flip before raise', s)
s, w, g, si = fresh('residue')
silent(w, 'carol')
install_paranoia(s, 'test', si, level='full')
rem(w, 'carol')
c('3d unreported before raise, reported removal after', s)
# 4 trace
s, w, g, _ = fresh()
ev = []
event.listen(s, 'after_transaction_end', lambda S, t: ev.append((t.parent is None, t.nested, len(g.touched))))
sp = s.begin_nested()
add(w, 'carol')
s.flush()
sp.commit()
print('4 (root?, nested, touched) release', ev, len(g.touched))
ev.clear()
sp = s.begin_nested()
add(w, 'x1')
s.flush()
sp.rollback()
print('4 sp rollback', ev, len(g.touched))
ev.clear()
sp = s.begin_nested()
try:
    s.add(IndexStore(id='test'))
    s.flush()
except Exception as x:
    print('4 failed flush in sp', type(x).__name__, ev, len(g.touched))
    sp.rollback()
print('4 after sp.rollback', ev, len(g.touched))
ev.clear()
c('4 commit', s)
print(ev)
ev.clear()
add(w, 'y1')
s.flush()
s.expunge_all()
try:
    s.add(IndexStore(id='test'))
    s.flush()
except Exception as x:
    print('4 failed root flush', type(x).__name__, ev, len(g.touched), 'active', s.is_active)
    s.rollback()
    print(ev, len(g.touched))
# 5 refused commit retried
s, w, g, _ = fresh()
silent(w, 'carol')
for i in range(3):
    c(f'5 refused commit try {i}, touched={len(g.touched)} in_txn={s.in_transaction()}', s)
c('5 nested release', s, lambda: s.begin_nested().commit())
print(s.is_active, s.in_nested_transaction(), len(g.touched))
c('5 again', s)
s.rollback()
c('5 after rollback', s)

s, w, g, _ = fresh()
_ghost(s, w)
c('5b ghost', s)
c('5b ghost retry', s)
s, w, g, _ = fresh()
sp = s.begin_nested()
_ghost(s, w)
c('5c release', s, sp.commit)
c('5c root without sp rollback', s)
# 6 prune
for us in (['carol'], ['carol', 'dave']):
    s, w, g, _ = fresh()
    for u in us:
        add(w, u)
    s.flush()
    print('6 pruned', prune_outbox(s, 'test', outbox_watermark(s, 'test')))
    c(f'6 prune in the writing txn, {len(us)} rows', s)
# 7
s, w, g, _ = fresh()
s.query(Edge).filter(Edge.subject_id == -1).delete()
print('7 query.delete', g.verify_all)
s.commit()
s.query(Edge).filter(Edge.subject_id == -1).update({'derived': False})
print('7 query.update', g.verify_all)
# 8 Store
B = '''
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define banned: [user]
    define viewer: [user] but not banned
'''
for bulk in (True, False):
    for lvl in ('full', 'residue'):
        e = create_engine('sqlite:///' + os.path.join(tempfile.mkdtemp(), 'x.db'))
        SQLModel.metadata.create_all(e)
        s1, s2 = Session(e), Session(e)
        a = Store(s1, 'a', schema=B, paranoia=lvl)
        for i in range(6):
            a.add_tuple(f'user:u{i}', 'member', f'group:g{i % 3}')
            a.add_tuple(f'user:u{i}', 'viewer', 'doc:d')
        for i in range(3):
            a.remove_tuple(f'user:u{i}', 'member', f'group:g{i % 3}')
        s1.commit()
        b = Store(s2, 'a', paranoia='full')
        s2.commit()
        c(f'8 rebuild s2 bulk={bulk} {lvl}', s2, lambda: rebuild_index(s2, 'a', bulk=bulk))
        b.refresh()
        c('8 b write', s2, lambda: b.add_tuple('user:u9', 'member', 'group:g1'))
        s2.commit()
        a.refresh()
        c('8 a write after foreign rebuild', s1, lambda: a.add_tuple('user:u8', 'banned', 'doc:d'))
        if lvl == 'residue':
            c('8 raise', s1, lambda: install_paranoia(s1, 'a', None, level='full'))
            c('8 a write after raise', s1, lambda: a.add_tuple('user:u7', 'banned', 'doc:d'))
            s1.rollback()
        c('8 a rebuild', s1, lambda: rebuild_index(s1, 'a', bulk=bulk))
        a.refresh()
        c('8 a write', s1, lambda: a.remove_tuple('user:u8', 'banned', 'doc:d'))
