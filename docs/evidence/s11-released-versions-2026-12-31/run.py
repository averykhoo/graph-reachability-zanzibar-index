"""The S11 run for one release on one database. See README.md.

    python run.py --repo CHECKOUT --old OLD_PYTHON --work DIR (--sqlite | --pg ADMIN_URL)

Runs under any python with sqlalchemy and, for --pg, psycopg2; it never imports ``zanzibar``
itself (every step that does is a ``worker.py`` process). Exit status 0 only when every
expectation held, sabotages included.
"""
import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

from sqlalchemy import create_engine, inspect, text

HERE = Path(__file__).resolve().parent
sys.path.insert(1, str(HERE))
sys.dont_write_bytecode = True
import worlds as W

p = argparse.ArgumentParser()
p.add_argument('--repo', required=True, help='checkout with the current code')
p.add_argument('--old', required=True, help="python of a venv with the released zanzibar-index")
p.add_argument('--new', default=sys.executable, help='python to run the current code with')
p.add_argument('--work', required=True, help='empty directory for databases and dumps')
p.add_argument('--stores', default='plain,nested,boolean,wildcards,jira,confluence-shaped')
p.add_argument('--prefix', default='s11', help='PostgreSQL database name prefix')
group = p.add_mutually_exclusive_group(required=True)
group.add_argument('--sqlite', action='store_true')
group.add_argument('--pg', help='PostgreSQL URL without a database; databases are made and dropped')
A = p.parse_args()

REPO, WORK = Path(A.repo).resolve(), Path(A.work).resolve()
WORK.mkdir(parents=True, exist_ok=True)
ORACLE, WORLDS = W.load(str(REPO))
STORES = A.stores.split(',')
SHARED = ('zanzibar_relation_tuple', 'zanzibar_tuple_log', 'zanzibar_schema_record')
FAILED = []
T0 = time.time()
made = []


def expect(ok, what):
    print(f'  {"ok  " if ok else "FAIL"} {what}', flush=True)
    if not ok:
        FAILED.append(what)


def admin(sql):
    e = create_engine(A.pg + '/postgres', isolation_level='AUTOCOMMIT')
    with e.connect() as c:
        c.execute(text(sql))
    e.dispose()


def new_db(name, template=None):
    """A new database (empty, or a copy of ``template``); returns its DSN."""
    if A.sqlite:
        path = WORK / f'{name}.db'
        path.unlink(missing_ok=True)
        if template:
            shutil.copy(template.split('///', 1)[1], path)
        return f'sqlite:///{path}'
    full = f'{A.prefix}_{name}'
    admin(f'drop database if exists {full} with (force)')
    admin(f'create database {full}' + (f' template {template.rsplit("/", 1)[1]}' if template else ''))
    made.append(full)
    return f'{A.pg}/{full}'


def worker(python, code, dsn, *args, show=True):
    cmd = [python, '-I', str(HERE / 'worker.py'), '--repo', str(REPO), '--dsn', dsn,
           '--code', code, *args]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if show or r.returncode:
        print(r.stdout, end='', flush=True)
    if r.returncode:
        print(r.stderr[-4000:])
        sys.exit(f'worker failed ({r.returncode}): {" ".join(args)}')


def old(dsn, *args, **kw):
    worker(A.old, 'installed', dsn, *args, **kw)


def new(dsn, *args, **kw):
    worker(A.new, str(REPO / 'src'), dsn, *args, **kw)


def csv(ids):
    return '--stores=' + ','.join(ids)


# --- comparing answers -------------------------------------------------------

_oracle_cache = {}


def expected(world, tuples):
    key = (world, json.dumps(tuples))
    if key not in _oracle_cache:
        w = WORLDS[world]
        subjects, objects = w.grid(ORACLE)
        ref = ORACLE.Oracle(w.schema, [ORACLE.t(*W.split(s), r, *W.split(o)[1:])
                                       for s, r, o in tuples])
        check = [''.join('1' if ref.check(*s, r, t, n) else '0' for t, n, r in objects)
                 for s in subjects]
        _oracle_cache[key] = {
            'check': check, 'lookup': check,
            'reverse': [''.join(row[j] for row in check) for j in range(len(objects))]}
    return _oracle_cache[key]


def differences(got, want):
    """(answers that differ, of them ALLOW where the reference says DENY, answers compared)"""
    n = allow = total = 0
    for a, b in zip(got, want, strict=True):
        assert len(a) == len(b)
        total += len(a)
        for x, y in zip(a, b):
            if x != y:
                n += 1
                allow += x == '1'
    return n, allow, total


def describe(world, route, got, want, limit=3):
    subjects, objects = WORLDS[world].grid(ORACLE)
    rows = []
    for i, (a, b) in enumerate(zip(got, want)):
        for j, (x, y) in enumerate(zip(a, b)):
            if x != y:
                s, o = (subjects[i], objects[j]) if route != 'reverse' else (subjects[j], objects[i])
                rows.append(f'        {route}: {s} {o[2]} {o[0]}:{o[1]} got {x} oracle {y}')
    return '\n'.join(rows[:limit])


def judge(path, label, fresh=True):
    """Compare a dump with the oracle. ``fresh``: everything must agree and the index must
    have been at the log head. Returns the number of differences of each surface."""
    data = json.loads(path.read_text())
    totals = {'index': [0, 0, 0], 'api': [0, 0, 0]}
    lines, lags, refused, fallbacks, stores_hit = [], 0, [], 0, []
    for sid, d in data.items():
        want = expected(d['world'], d['tuples'])
        lags += d.get('lag', 0)
        fallbacks += d.get('fallbacks', 0)
        if 'refused' in d:
            refused.append(d['refused'])
        for surface in ('index', 'api'):
            for route, got in d.get(surface, {}).items():
                n, allow, total = differences(got, want[route])
                for i, v in enumerate((n, allow, total)):
                    totals[surface][i] += v
                if n:
                    stores_hit.append(sid)
                    lines.append(f'      {sid} {surface}.{route}: {n} of {total} differ '
                                 f'({allow} of them ALLOW)\n'
                                 + describe(d['world'], route, got, want[route]))
    summary = '; '.join(f'{k}: {v[0]} of {v[2]} answers differ from the oracle, {v[1]} of them ALLOW'
                        for k, v in totals.items())
    print(f'  {label}: {len(data)} indexes; {summary}; log rows the indexes lack: {lags}; '
          f'Store.check calls served by the set engine: {fallbacks}'
          + (f'; lookups refused: {sorted(set(refused))} on {len(refused)} stores' if refused else ''))
    if fresh:
        expect(totals['index'][0] == 0 and totals['api'][0] == 0 and not lags and not fallbacks
               and not refused, f'{label}: graph index and Store equal the oracle, index at head')
        for line in lines[:12]:
            print(line)
    else:
        print(f'      stores with a difference: {sorted(set(stores_hit))}')
        for line in lines[:4]:
            print(line)
    return totals['index'][0], totals['api'][0]


def same_grid(a, b, label):
    x, y = json.loads(a.read_text()), json.loads(b.read_text())
    bad = [(sid, s) for sid in x for s in ('tuples', 'index', 'api') if x[sid].get(s) != y[sid].get(s)]
    expect(x.keys() == y.keys() and not bad, f'{label}: identical tuples and grids ({len(x)} indexes) {bad[:4]}')


# --- comparing rows ----------------------------------------------------------

def rows(dsn):
    """Every row of every ``zanzibar_*`` table, as text, by table."""
    e = create_engine(dsn)
    out = {}
    with e.connect() as c:
        for t in sorted(inspect(c).get_table_names()):
            if not t.startswith('zanzibar_'):
                continue
            cols = [col['name'] for col in inspect(c).get_columns(t)]
            out[t] = sorted(
                repr([bytes(v).hex() if isinstance(v, (bytes, memoryview)) else v for v in row])
                for row in c.execute(text(f'select {", ".join(cols)} from {t}')))
    e.dispose()
    return out


def tables_unchanged(before, after, names, label):
    bad = [t for t in names if before.get(t) != after.get(t)]
    count = sum(len(before.get(t, ())) for t in names)
    expect(not bad, f'{label}: {len(names)} tables, {count} rows, unchanged row for row {bad}')


def history_kept(before, after, label):
    """After writes: every earlier log row is there unchanged, and every tuple row that still
    exists is unchanged; schema records only get new ones."""
    def by_id(table, r):
        return {line.split(',', 1)[0]: line for line in r[table]}

    log0, log1 = by_id('zanzibar_tuple_log', before), by_id('zanzibar_tuple_log', after)
    tup0, tup1 = by_id('zanzibar_relation_tuple', before), by_id('zanzibar_relation_tuple', after)
    lost = [k for k, v in log0.items() if log1.get(k) != v]
    changed = [k for k, v in tup0.items() if k in tup1 and tup1[k] != v]
    schema = set(before['zanzibar_schema_record']) - set(after['zanzibar_schema_record'])
    expect(not lost and not changed and not schema,
           f'{label}: {len(log0)} log rows all kept unchanged ({len(log1)} now), surviving tuple '
           f'rows unchanged ({len(tup0)} before, {len(tup1)} now) {lost[:3]} {changed[:3]}')


def same_state(a, b, label, show=True):
    x, y = json.loads(a.read_text()), json.loads(b.read_text())
    bad = []
    sizes = {k: sum(len(x[s][k]) for s in x) for k in ('nodes', 'pairs', 'residues', 'names')}
    for sid in x:
        for part in ('audit', 'nodes', 'pairs', 'residues', 'names'):
            if x[sid][part] != y[sid][part]:
                n = (len({json.dumps(r) for r in x[sid][part]} ^ {json.dumps(r) for r in y[sid][part]})
                     if part != 'audit' else 1)
                bad.append((sid, part, n))
    audits = {s: v['audit'] for d in (x, y) for s, v in d.items() if v['audit'] != 'clean'}
    if show:
        expect(not bad and not audits, f'{label}: stored state equal ({sizes}), audit clean '
                                       f'{bad} {audits}')
    else:
        print(f'  {label}: differs in {bad}; audit {audits}')
    return bad, audits


# --- the run -----------------------------------------------------------------

def main():
    name = lambda x: WORK / f'{x}.json'
    old_stores, all_stores = STORES, STORES + ['late-new', 'late-old']
    old_version = subprocess.run(
        [A.old, '-I', '-c', 'import zanzibar; print(zanzibar.__version__); '
         'print(zanzibar.__file__)'], capture_output=True, text=True, check=True).stdout.split()
    print(f'old release: zanzibar {old_version[0]} {old_version[1]}')
    old_version = old_version[0]
    db = new_db('main')
    old_tables = None

    print('== 0. the old release makes and writes the database')
    old(db, 'init', '1', csv(old_stores))
    old(db, 'write', '2', '60', csv(old_stores))
    old(db, 'build-alt')
    old(db, 'dump', str(name('g0')), csv(old_stores), '--alt')
    judge(name('g0'), 'G0 old release')
    r0 = rows(db)
    old_tables = [t for t in r0 if t not in SHARED]
    print(f'  old release tables: {len(r0)} ({", ".join(r0)})')

    if 'confluence' not in old_stores:
        cmd = [A.old, '-I', str(HERE / 'worker.py'), '--repo', str(REPO), '--dsn',
               new_db('refusal'), '--code', 'installed', 'init', '1', csv(['confluence'])]
        r = subprocess.run(cmd, capture_output=True, text=True)
        print('  tests/fga_schemas/confluence.fga under the old release: exit '
              f'{r.returncode}: {(r.stderr.strip().splitlines() or ["accepted"])[-1][:160]}')

    print('== 1. upgrade by the CHANGELOG: create_all, build_index per store')
    new(db, 'build', csv(old_stores), '--alt')
    r1 = rows(db)
    tables_unchanged(r0, r1, SHARED, '1 after build: tuples, log, schemas')
    tables_unchanged(r0, r1, old_tables, '1 after build: tables of the old release')
    new(db, 'dump', str(name('g1')), csv(old_stores), '--alt')
    judge(name('g1'), 'G1 current code after upgrade')
    same_grid(name('g0'), name('g1'), 'G0 = G1, old release against current code')
    tables_unchanged(r1, rows(db), list(r1), '1 reads through the current code: all tables')

    print('== 4. state of the upgraded index against a fresh database with the same tuples')
    new(db, 'state', str(name('x1')), csv(old_stores))
    fresh = new_db('fresh')
    new(fresh, 'load', str(name('g1')), csv(old_stores))
    new(fresh, 'state', str(name('x2')), csv(old_stores))
    same_state(name('x1'), name('x2'), '4 upgraded (build_index) = fresh, written one by one')
    new(fresh, 'rebuild', csv(old_stores), show=False)
    new(fresh, 'state', str(name('x3')), csv(old_stores))
    same_state(name('x1'), name('x3'), '4 upgraded (build_index) = fresh, built in bulk')

    print('== 5b. sabotage: planted damage in the new tables must be seen')
    for how in ('pair', 'row'):
        copy = new_db(f'plant_{how}', template=db)
        new(copy, 'plant', how)
        new(copy, 'dump', str(name(f'p_{how}')), csv(['plain']), show=False)
        n_index, n_api = judge(name(f'p_{how}'), f'planted ({how})', fresh=False)
        new(copy, 'state', str(name(f'x_{how}')), csv(old_stores), show=False)
        bad, audits = same_state(name('x1'), name(f'x_{how}'), f'planted ({how}) state', show=False)
        expect(n_index > 0 and n_api > 0, f'planted ({how}): the grid comparison goes red')
        expect('plain' in audits, f'planted ({how}): the audit goes red')
        if how == 'pair':
            expect(any(part == 'pairs' for _s, part, _n in bad), 'planted (pair): the state comparison goes red')
    # The row comparison itself must see one altered log row.
    copy = new_db('plant_log', template=db)
    e = create_engine(copy)
    with e.begin() as c:
        c.execute(text("update zanzibar_tuple_log set subject_name = 'intruder' where id = "
                       '(select min(id) from zanzibar_tuple_log)'))
    e.dispose()
    seen = [t for t in SHARED if rows(copy)[t] != r1[t]]
    expect(seen == ['zanzibar_tuple_log'], f'planted (one log row altered): the row comparison names {seen}')

    print('== 2. writes through the current code (and a store first made after the upgrade)')
    new(db, 'init', '3', csv(['late-new']))
    new(db, 'write', '4', '60', csv(old_stores + ['late-new']))
    new(db, 'dump', str(name('g2')), csv(old_stores + ['late-new']))
    judge(name('g2'), 'G2 current code after its writes')
    r2 = rows(db)
    tables_unchanged(r1, r2, old_tables, '2 tables of the old release')
    history_kept(r1, r2, '2 writes through the current code')

    print('== 5a. sabotage: go back to the old release WITHOUT its catch-up')
    old(db, 'dump', str(name('g3_stale')), csv(old_stores))
    n_index, n_api = judge(name('g3_stale'), 'G3 stale: old release, no rebuild_index', fresh=False)
    expect(n_index > 0, '5a skipping the old catch-up: the old graph index differs from the oracle')
    if old_version == '0.1.3':
        expect(n_api > 0, '5a 0.1.3: its Store serves the stale answers')
    else:
        # 0.1.4's sync Store compares its cursor with the log head on every read.
        expect(n_api == 0 and json.loads(name('g3_stale').read_text())['plain']['refused'],
               f'5a {old_version}: its Store hides the stale index (set engine for check, '
               'lookups refused)')

    print('== 2. back to the old release, documented: rebuild_index (build_index for late-new)')
    old(db, 'rebuild', csv(old_stores + ['late-new']), '--first-built', 'late-new')
    # The index under its own id is not reached by those calls.
    old(db, 'dump', str(name('g3_alt')), csv(['plain']), '--alt', show=False)
    alt = json.loads(name('g3_alt').read_text())['plain-alt']
    want = expected('plain', alt['tuples'])
    stale = sum(differences(alt['index'][r], want[r])[0] for r in want)
    expect(stale > 0, f'2 index under its own id, not rebuilt by name: {stale} answers differ')
    old(db, 'rebuild', '--alt')
    old(db, 'dump', str(name('g3')), csv(old_stores + ['late-new']), '--alt')
    judge(name('g3'), 'G3 old release after its rebuild')
    old(db, 'init', '5', csv(['late-old']))
    old(db, 'write', '6', '60', csv(all_stores))
    old(db, 'dump', str(name('g4')), csv(all_stores))
    judge(name('g4'), 'G4 old release after its writes')
    r4 = rows(db)
    history_kept(r2, r4, '2 writes through the old release')

    print('== 2. the current code again, first without a rebuild (not the documented way)')
    new(db, 'dump', str(name('g5_stale')), csv(old_stores + ['late-new']))
    n_index, n_api = judge(name('g5_stale'), 'G5 stale: current code, no rebuild_index', fresh=False)
    expect(n_index > 0, '5 current code without rebuild_index: the index is seen to be stale')
    expect(n_api == 0, '5 current code without rebuild_index: Store still answers like the oracle '
                       '(set engine; lookups refused)')
    print('== 2. the current code again, documented: rebuild_index (build_index for late-old)')
    new(db, 'rebuild', csv(all_stores), '--alt', '--first-built', 'late-old')
    new(db, 'dump', str(name('g5')), csv(all_stores), '--alt')
    judge(name('g5'), 'G5 current code after its rebuild')
    r5 = rows(db)
    new_tables = [t for t in r5 if t.endswith('_v2')]
    older = [t for t in r4 if t not in SHARED and not t.endswith('_v2')]
    tables_unchanged(r4, r5, SHARED, '2 rebuild by the current code: tuples, log, schemas')
    tables_unchanged(r4, r5, older, '2 rebuild by the current code: tables of the old release')

    print('== 3. write through the current code, then drop every new table')
    new(db, 'write', '7', '60', csv(all_stores))
    new(db, 'dump', str(name('g5w')), csv(all_stores))
    judge(name('g5w'), 'G5w current code after more writes')
    r6 = rows(db)
    history_kept(r5, r6, '3 writes through the current code')
    new(db, 'drop')
    r7 = rows(db)
    expect(not [t for t in r7 if t.endswith('_v2')] and len(new_tables) > 0,
           f'3 dropped: {len(new_tables)} new tables gone')
    tables_unchanged(r6, r7, SHARED, '3 drop: tuples, log, schemas')
    tables_unchanged(r6, r7, older, '3 drop: tables of the old release')
    old(db, 'rebuild', csv(all_stores), '--alt')
    tables_unchanged(r7, rows(db), SHARED, '3 old rebuild_index after the drop: tuples, log, schemas')
    old(db, 'dump', str(name('g6')), csv(all_stores), '--alt')
    judge(name('g6'), 'G6 old release after the drop and its rebuild')
    old(db, 'write', '8', '60', csv(all_stores))
    old(db, 'dump', str(name('g7')), csv(all_stores))
    judge(name('g7'), 'G7 old release writing after the drop')
    history_kept(r7, rows(db), '3 writes through the old release after the drop')


try:
    main()
finally:
    for full in made:
        admin(f'drop database if exists {full} with (force)')
print(f'== done in {time.time() - T0:.0f}s; expectations that failed: {len(FAILED)}')
for f in FAILED:
    print('   ', f)
sys.exit(1 if FAILED else 0)
