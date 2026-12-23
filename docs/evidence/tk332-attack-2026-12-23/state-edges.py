"""Single scenarios. Each prints what happened; nothing is asserted."""
import warnings

warnings.simplefilter('ignore')
from sqlalchemy import insert, text
from sqlmodel import Session, SQLModel, create_engine

import zanzibar

print('zanzibar', zanzibar.__file__)
from zanzibar.bitmapengine import BitmapEngine, BmEntity
from zanzibar.setengine import SetEngine

S = '''
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define viewer: [user, group#member]
    define blocked: [user]
    define ok: viewer but not blocked
'''


def db(**kw):
    e = create_engine('sqlite://')
    SQLModel.metadata.create_all(e)
    return Session(e, **kw)


def scen(f):
    print(f'\n== {f.__name__}: {f.__doc__}')
    try:
        f()
    except Exception as ex:
        print('   RAISED', type(ex).__name__, str(ex)[:300])


def attempt(label, fn):
    try:
        print('  ', label, '->', fn())
    except Exception as ex:
        print('  ', label, '-> RAISED', type(ex).__name__, str(ex)[:160].replace('\n', ' '))


V = ('...', 'user', 'a', 'viewer', 'doc', 'd')
B = ('...', 'user', 'a', 'blocked', 'doc', 'd')


@scen
def rollback_of_an_add_then_retry():
    """same instance, no reopen; BitmapEngine then SetEngine for comparison"""
    for cls in (BitmapEngine, SetEngine):
        s = db()
        e = cls(s, 'x', S)
        s.commit()
        e.add_tuple(*V)
        s.rollback()
        print(' ', cls.__name__)
        attempt('check after rollback', lambda: e.check(*V))
        attempt('retry the add', lambda: e.add_tuple(*V))
        s.commit()
        attempt('check after the committed retry', lambda: e.check(*V))
        print('   RelationTuple rows', s.execute(text('select count(*) from zanzibar_relation_tuple')).scalar())
        if cls is BitmapEngine:
            attempt('check_invariants', e.check_invariants)


@scen
def rollback_of_a_block_then_retry():
    """`viewer but not blocked`: the BLOCK is rolled back and retried"""
    s = db()
    e = BitmapEngine(s, 'x', S)
    e.add(*V)
    s.commit()
    e.add(*B)
    s.rollback()
    attempt('retry the block', lambda: e.add(*B))
    s.commit()
    attempt('ok(a,d) after the block was "added"', lambda: e.check('...', 'user', 'a', 'ok', 'doc', 'd'))


@scen
def rollback_of_a_remove_then_retry():
    """the revocation is rolled back and retried"""
    s = db()
    e = BitmapEngine(s, 'x', S)
    e.add(*V)
    s.commit()
    e.remove(*V)
    s.rollback()
    attempt('check', lambda: e.check(*V))
    attempt('retry the remove', lambda: e.remove(*V))
    attempt('check', lambda: e.check(*V))


@scen
def tuples_changed_by_another_engine_then_reopened():
    """a SetEngine on the same store revokes; the BitmapEngine is REOPENED"""
    s = db()
    BitmapEngine(s, 'x', S).add(*V)
    s.commit()
    SetEngine(s, 'x', S).remove_tuple(*V)
    s.commit()
    e = BitmapEngine(s, 'x', S)
    attempt('BitmapEngine.check (revoked)', lambda: e.check(*V))
    attempt('SetEngine.check', lambda: SetEngine(s, 'x', S).check(*V))
    attempt('BitmapEngine.add again', lambda: e.add(*V))


@scen
def under_a_tuple_source():
    """Store/TupleSource writes; the BitmapEngine is opened before, and reopened after"""
    from zanzibar.store import TupleSource
    s = db()
    src = TupleSource(s, 'x', S)
    src.add(*V)
    s.commit()
    e = BitmapEngine(s, 'x', S)
    s.commit()
    attempt('check', lambda: e.check(*V))
    src.remove(*V)
    s.commit()
    attempt('check after TupleSource.remove, REOPENED', lambda: BitmapEngine(s, 'x', S).check(*V))
    attempt('source evaluator', lambda: SetEngine(s, 'x', S).check(*V))


@scen
def lookup_result_across_a_rollback():
    """ordinals are reused after a rollback; the id stamp does not move"""
    s = db()
    e = BitmapEngine(s, 'x', S)
    s.commit()
    e.add(*V[:5], 'secret')
    r = e.lookup('...', 'user', 'a')
    s.rollback()
    e.rebuild_admission = e.set_engine.rebuild()
    e.add('...', 'user', 'a', 'viewer', 'doc', 'other')
    s.commit()
    attempt('keys of the old result', lambda: sorted(e.result_keys(r)))


@scen
def rolled_back_rebuild_reuses_a_generation():
    """rebuild (gen 2), lookup, rollback (gen 1), rebuild (gen 2 again)"""
    s = db()
    e = BitmapEngine(s, 'x', S)
    e.add('...', 'user', 'a', 'viewer', 'doc', 'gone')
    e.add('...', 'user', 'a', 'viewer', 'doc', 'd1')
    s.commit()
    e.rebuild()
    r = e.lookup('...', 'user', 'a')
    print('   before', sorted(e.result_keys(r)))
    s.rollback()
    e.remove('...', 'user', 'a', 'viewer', 'doc', 'gone')
    e.add('...', 'user', 'a', 'viewer', 'doc', 'd2')
    e.rebuild()
    s.commit()
    attempt('keys of the old result', lambda: sorted(e.result_keys(r)))


@scen
def top_ordinal():
    """a type whose last ordinal is 2**32-1"""
    s = db()
    e = BitmapEngine(s, 'x', S)
    s.execute(insert(BmEntity.__table__).values(store_id='x', type='group', name='pad', ordinal=2 ** 32 - 2, mentions=0))
    e.add('...', 'user', 'a', 'member', 'group', 'last')
    attempt('check on ordinal 2**32-1', lambda: e.check('...', 'user', 'a', 'member', 'group', 'last'))
    attempt('ghost userset subject read', lambda: e.check('member', 'group', 'zz', 'member', 'group', 'last'))
    attempt('one more', lambda: e.add('...', 'user', 'a', 'member', 'group', 'over'))
    attempt('after the refused write: RelationTuple rows',
            lambda: s.execute(text('select count(*) from zanzibar_relation_tuple')).scalar())


@scen
def no_autoflush_session():
    """Session(autoflush=False): add, rebuild, remove"""
    s = db(autoflush=False)
    e = BitmapEngine(s, 'x', S)
    e.add(*V)
    attempt('check', lambda: e.check(*V))
    e.rebuild()
    attempt('check after rebuild with the tuple still pending', lambda: e.check(*V))
    s.commit()
    attempt('check after commit', lambda: e.check(*V))
    attempt('SetEngine reopened', lambda: SetEngine(s, 'x', S).check(*V))


@scen
def two_live_instances():
    """A and B on one store: B removes / re-adds what A added"""
    s = db()
    a, b = BitmapEngine(s, 'x', S), BitmapEngine(s, 'x', S)
    a.add(*V)
    s.commit()
    attempt('B.check', lambda: b.check(*V))
    attempt('B.remove', lambda: b.remove(*V))
    attempt('B.add duplicate', lambda: b.add(*V))
    s.rollback()
    c = BitmapEngine(s, 'x', S)
    c.remove(*V)
    s.commit()
    attempt('A.add after C removed it', lambda: a.add(*V))
    s.commit()
    attempt('A.check', lambda: a.check(*V))


@scen
def a_different_schema_over_an_existing_view():
    """same store id, another schema"""
    s = db()
    BitmapEngine(s, 'x', S).add(*V)
    s.commit()
    e = BitmapEngine(s, 'x', S.replace('define viewer: [user, group#member]', 'define viewer: [group#member]'))
    attempt('bitmap', lambda: e.check(*V))
