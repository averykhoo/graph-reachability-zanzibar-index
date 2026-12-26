"""Old code against new, write by write: every statement with its parameters, the outcome, and
every row of every table. Run it in each tree, then compare the two files with ``cmp``:

    PYTHONPATH=<tree>:<tree>/src PYTHONHASHSEED=0 python differential.py OUT MODE FIRST LAST

``MODE``: ``plain`` or ``cut`` (every third write is cut at a random statement or a random
change in memory). Each seed draws its bound on waiting pairs, ids per statement, fan-out and
path limits, paranoia level and schema. With ``ZANZIBAR_TEST_DSN`` set it uses that server
(and WIPES it), else a new SQLite file.
"""
import collections
import hashlib
import os
import random
import sys
import tempfile
import warnings

from sqlalchemy import event, select
from sqlmodel import Session, SQLModel, create_engine

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from differential_plain import plain                     # noqa: E402

from tests.test_tk349_scope_fuzz import _batch, _draw
from zanzibar.graphindex import core, overlay
from zanzibar.schema import parse_openfga_schema
from zanzibar.store import Store

OUT, MODE = sys.argv[1], sys.argv[2]
FIRST, LAST = int(sys.argv[3]), int(sys.argv[4])
DSN = os.environ.get('ZANZIBAR_TEST_DSN')
BATCHES = 10
warnings.filterwarnings('ignore')

GRAPH = '''
model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define viewer: [user, group#member]
'''

log: list[str] = []
cut = {'at': 0, 'what': None, 'seen': 0}


class Cut(Exception):
    pass


def hit(what):
    if cut['what'] == what:
        cut['seen'] += 1
        if cut['seen'] == cut['at']:
            cut['what'] = None
            raise Cut(what)


def statement(conn, cursor, sql, params, context, many):
    if log is not None:
        log.append(f'{sql} | {plain(params)!r}')
    hit('statement')


real_set = overlay.Overlay._set


def _set(self, *a):
    hit('memory')
    real_set(self, *a)


overlay.Overlay._set = _set


def fresh_engine():
    if DSN:
        engine = create_engine(DSN)
    else:
        engine = create_engine(f'sqlite:///{tempfile.mkdtemp()}/d.db')
    SQLModel.metadata.drop_all(engine)
    SQLModel.metadata.create_all(engine)
    return engine


def dump(engine):
    out = []
    with engine.connect() as conn:
        for table in SQLModel.metadata.sorted_tables:
            rows = conn.execute(select(table).order_by(*table.primary_key.columns))
            out.append(f'{table.name}: {[plain(tuple(r)) for r in rows]!r}')
    return out


def graph_case(rng):
    """Plain groups in groups: many paths a pair, long pieces, path and fan-out refusals."""
    users = [('...', 'user', f'u{i}', 'member', 'group', f'g{rng.randrange(7)}')
             for i in range(8)]
    nest = [('member', 'group', f'g{i}', 'member', 'group', f'g{j}')
            for i in range(7) for j in range(i + 1, 7)]
    docs = [('member', 'group', f'g{i}', 'viewer', 'doc', f'd{j}')
            for i in range(7) for j in range(3)]
    return GRAPH, users + nest + docs


def run(seed, out):
    rng = random.Random(seed)
    kind = rng.choice(('general', 'general', 'recursive', 'graph'))
    if kind == 'graph':
        text, pool = graph_case(rng)
    else:
        _, text, pool, _ = _draw(kind, seed)
    compiled_ok = True
    try:
        parse_openfga_schema(text)
    except Exception as exc:                                    # noqa: BLE001
        compiled_ok = False
        out.write(f'seed {seed}: schema refused {type(exc).__name__}\n')
    if not compiled_ok:
        return
    overlay.PAIRS_IN_MEMORY = rng.choice((1, 2, 3, 5, 12, 50_000))
    core.IDS_PER_STATEMENT = rng.choice((8, 16, 900))
    core.MAX_PATH_COUNT = rng.choice((3, 40, 2**31 - 1, 2**31 - 1))
    fanout = rng.choice((0, 6, 100_000, 100_000))
    os.environ['ZANZIBAR_MAX_CLOSURE_FANOUT'] = str(fanout)
    paranoia = rng.choice(('off', 'residue', 'full'))
    out.write(f'seed {seed} {kind} bound {overlay.PAIRS_IN_MEMORY} ids {core.IDS_PER_STATEMENT} '
              f'paths {core.MAX_PATH_COUNT} fanout {fanout} paranoia {paranoia}\n')
    engine = fresh_engine()
    sync = rng.random() < .75
    stored: set = set()
    try:
        session = Session(engine)
        try:
            store = Store(session, 's', schema=text, sync=sync, paranoia=paranoia)
        except Exception as exc:                                # noqa: BLE001
            out.write(f'store refused {type(exc).__name__}\n')
            session.close()
            return
        session.commit()
        event.listen(engine, 'before_cursor_execute', statement)
        for step in range(BATCHES):
            if kind == 'graph':
                ops = []
                for _ in range(rng.choice((1, 1, 2, 4))):
                    if stored and rng.random() < .4:
                        ops.append(('remove', rng.choice(sorted(stored))))
                    else:
                        ops.append(('add', rng.choice(pool)))
            else:
                ops = _batch(rng, stored, pool)
            log.clear()
            if MODE == 'cut' and rng.random() < .34:
                what = rng.choice(('statement', 'statement', 'memory'))
                cut.update(at=rng.randrange(1, 60 if what == 'statement' else 20), what=what,
                           seen=0)
            removed = rng.random() < .04                       # a node goes, with its edges
            pending = set(stored)
            verdict = 'ok'
            try:
                for op, raw in ops:
                    if op == 'add':
                        if kind == 'graph' and raw in pending and rng.random() < .7:
                            continue
                        store.add_tuple(*raw)
                        pending.add(raw)
                    elif raw in pending:
                        store.remove_tuple(*raw)
                        pending.discard(raw)
                if not sync:
                    store.catch_up()
                if removed and ops:
                    raw = rng.choice(ops)[1]
                    store.widx.remove_node(raw[0], raw[1], raw[2])
                    store.proc.run_cascade(0) if store.proc is not None else None
                session.commit()
                stored = pending
            except BaseException as exc:                        # noqa: BLE001
                if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                    raise
                verdict = f'{type(exc).__name__}: {str(exc)[:200]}'
                try:                                            # a caller who commits anyway
                    if rng.random() < .3 and MODE != 'cut':
                        session.commit()
                        verdict += ' (committed)'
                except BaseException as late:                   # noqa: BLE001
                    verdict += f' / commit {type(late).__name__}'
                session.rollback()
            left = cut['what']
            cut['what'] = None
            sql = hashlib.sha256('\n'.join(log).encode()).hexdigest()[:16]
            log.clear()
            rows = dump(engine)
            out.write(f'write {step} {ops} removed {removed}\n  -> {verdict} cut-left {left}\n'
                      f'  sql {sql}\n')
            out.writelines(f'  {line}\n' for line in rows)
            if removed:
                break                                           # the log and the index part
        session.close()
    finally:
        engine.dispose()


# In the new tree, say how often each pair method was asked (stderr): what was exercised.
calls: collections.Counter = collections.Counter()
try:
    from zanzibar.graphindex.pairstore import RowPairs
except ImportError:
    RowPairs = None
for name, method in list(vars(RowPairs).items() if RowPairs else []):
    if not name.startswith('__'):
        def counted(*a, _m=method, _n=name, **k):
            calls[_n] += 1
            return _m(*a, **k)
        setattr(RowPairs, name, counted)

with open(OUT, 'w') as out:
    for seed in range(FIRST, LAST):
        try:
            run(seed, out)
        except BaseException as exc:                            # noqa: BLE001
            out.write(f'seed {seed} CRASHED {type(exc).__name__}: {str(exc)[:300]}\n')
        out.flush()
if RowPairs:
    print(f'calls {dict(sorted(calls.items()))}', file=sys.stderr)
