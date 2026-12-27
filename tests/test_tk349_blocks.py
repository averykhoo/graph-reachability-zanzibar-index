"""The cascade evaluates the keys of a stratum as blocks (``graphindex/blocks.py``, TK-349
part B): the same rows and outbox as one object at a time (``tests/one_at_a_time.py``), and
the answers of ``tests/oracle.py``.

* the witness worlds of ``test_tk349_overlay.py``, a person at a time and an object at a time,
  at the shipped bound and at a bound of 1, against a rebuild from the tuples;
* random schemas and histories, each batch sent one of the ways a caller can send it, with a
  side forced and bounds that cut the pieces;
* each rule of the evaluation broken once (``tests/blocks_mutants.py``).

The long runs are on SQLite in memory whatever the DSN; ``..._on_the_database_of_the_run`` are
the server's share (the PostgreSQL job has little time to spare).
"""

import os
import random
from contextlib import closing

import pytest

from tests import blocks_mutants, cascade_world as cw
from tests import test_tk349_overlay as ov
from tests.cascade_world import World, engine_for
from tests.one_at_a_time import OneAtATime
from tests.test_matrix import AdmissionRejected
from tests.test_tk349_set_evaluation import OPEN_GRID, TWO_OPEN_FOLDERS
from zanzibar.graphindex import blocks, core, overlay
from zanzibar.graphindex.core import PathCountExceeded
from zanzibar.graphindex.outbox import outbox_watermark

SIDES = ('across', 'down')

# --------------------------------------------------------------------------- #
# The witness worlds
# --------------------------------------------------------------------------- #


@pytest.fixture
def memory():
    """``memory(schema, **kw)``: one more world on a SQLite database of this test's own."""
    engine, made = cw._memory_engine(None), []

    def make(schema, **kw):
        made.append(World(engine, schema, store_id=f'w{len(made)}', **kw))
        return made[-1]
    yield make
    for w in made:
        w.close()


def _witness(make, name, *, side, size=overlay.PAIRS_IN_MEMORY, how='public', rule=None):
    def patch(mp):
        mp.setattr(blocks, 'SIDE', side)
        if rule is not None:
            evaluate = blocks_mutants.mutant(rule)
            evaluate.__globals__['SIDE'] = side
            mp.setattr(blocks, 'evaluate', evaluate)
    return ov.run_witness(make, name, how, size=size, patch=patch, paranoia='off')


@pytest.mark.parametrize('size', [overlay.PAIRS_IN_MEMORY, 1])
@pytest.mark.parametrize('side', SIDES)
def test_the_witness_worlds_both_ways(memory, side, size):
    got = {name: _witness(memory, name, side=side, size=size) for name in ov.WITNESSES}
    assert {k: v for k, v in got.items() if v != 'green'} == {}


@pytest.mark.parametrize('side', SIDES)
def test_the_witness_worlds_in_one_open_call(memory, side):
    got = {name: _witness(memory, name, side=side, size=5, how='outer2')
           for name in ov.WITNESSES}
    assert {k: v for k, v in got.items() if v != 'green'} == {}


def test_the_witness_worlds_on_the_database_of_the_run(tmp_path):
    engine, made = engine_for(tmp_path), []

    def make(schema, **kw):
        made.append(World(engine, schema, store_id=f'w{len(made)}', **kw))
        return made[-1]
    got = {name: _witness(make, name, side=SIDES[i % 2], size=1)
           for i, name in enumerate(ov.WITNESSES)}
    assert {k: v for k, v in got.items() if v != 'green'} == {}


# --------------------------------------------------------------------------- #
# Each rule broken once
# --------------------------------------------------------------------------- #

#: rule -> (the witness that needs it, side, bound, how that world then fails). RUN 2026-12-26,
#: SQLite; every one of these worlds is 'green' with the rule in place (the tests above).
CAUGHT = {
    'a person looked up where an object belongs': (
        'one person is excepted from a star that three pages read', 'down', 50_000,
        'stale ALLOW'),
    'an exception ignored, an object at a time': (
        'one person is excepted from a star that three pages read', 'down', 50_000,
        'stale ALLOW'),
    'an exception ignored, a person at a time': (
        'one person is excepted from a star that three pages read', 'across', 50_000,
        'stale ALLOW'),
    'the star of an operand ignored': (
        'a person is no longer hidden under a star', 'down', 50_000,
        'wrong deny'),
    'no pairs read for names': (
        'a person leaves a two page cycle', 'across', 1, 'UndeclaredRead'),
    'no pairs read for names, and nothing asks': (
        'one person gains three pages', 'across', 50_000, 'wrong deny'),
    'no pairs read for everyone': (
        'an exception goes and comes back in one write', 'across', 50_000, 'UndeclaredRead'),
    'the dead-node barrier removed': (
        'a person dies in one key and is recorded in the next', 'across', 1,
        'InvariantViolation'),
    'one of several people not written': (
        'two people leave what three pages read', 'across', 50_000, 'stale ALLOW'),
    'usersets not evaluated': (
        'an exception goes and comes back in one write', 'across', 50_000, 'rows'),
    'the stars of a key not recomputed': (
        'a person dies in one key and is recorded in the next', 'across', 1,
        'InvariantViolation'),
    'a record not forgotten, an object at a time': (
        'a person dies in one key and is recorded in the next', 'down', 50_000,
        'InvariantViolation'),
    'a record not forgotten, a person at a time': (
        'a person dies in one key and is recorded in the next', 'across', 50_000,
        'InvariantViolation'),
    'an edge not removed': (
        'a person leaves a two page cycle', 'across', 50_000, 'stale ALLOW'),
    'nothing collected': (
        'a person dies in one key and is recorded in the next', 'across', 50_000, 'rows'),
}

#: Broken and NOT seen by any world or by the random histories (RUN 2026-12-26). Collection
#: takes only a node with no edge, residue or reference, so no edge write touches it: collecting
#: last is a precaution (REASONED).
NOT_SEEN = ('dropped nodes collected before the edges',)


def test_every_mutant_is_accounted_for():
    assert (set(CAUGHT) | set(NOT_SEEN) | {r for r, *_ in SMALL_CAUGHT} | {HELD}
            == set(blocks_mutants.MUTANTS))
    for rule in blocks_mutants.MUTANTS:     # each still applies to the source as it is
        blocks_mutants.mutant(rule)


@pytest.mark.parametrize('rule', CAUGHT)
def test_each_broken_rule_of_the_blocks_is_seen(memory, rule):
    name, side, size, failure = CAUGHT[rule]
    assert _witness(memory, name, side=side, size=size, rule=rule) == failure


# --------------------------------------------------------------------------- #
# Worlds of their own, compared with one object at a time
# --------------------------------------------------------------------------- #

def _u(person, rel, doc='d'):
    return ('...', 'user', person, rel, 'doc', doc)


# A star arrives on an operand while a key still has the old stars: for one round a person who
# holds no stored tuple any more gains the key.
LATE_STAR = '''model
  schema 1.1
type user
type doc
  relations
    define x: [user]
    define n: [user]
    define c: [user, user:*] but not n
    define a: [user] but not c
    define b: ([user] or c) but not x
'''
# stored wildcard usersets: a record keeps the verdict its last evaluation reached (TK-356), so a
# wrong one shows both in the rows and in the answers
USERSET_STAR = '''model
  schema 1.1
type user
type group
  relations
    define member: [user]
type folder
  relations
    define blocked: [group#member]
    define viewer: [group#member, group:*#member] but not blocked
type doc
  relations
    define parent: [folder]
    define no: [group#member]
    define view: viewer from parent but not no
'''


def _g(name, rel, obj_type='folder', obj='f'):
    return ('member', 'group', name, rel, obj_type, obj)


def _star_history(with_a):
    held = [_u('p', 'b'), _u('p', 'x'), *([_u('p', 'a')] if with_a else [])]
    return [[('add', t) for t in (*held, _u('q', 'a'))],
            [*(('remove', t) for t in held), ('add', _u('*', 'c'))]]


#: world -> (schema, batches, grid)
SMALL = {
    'a star arrives, the person held by an edge that goes': (
        LATE_STAR, _star_history(True), [_u(p, r) for p in 'pq*' for r in 'abc']),
    'a star arrives, the person without a node': (
        LATE_STAR, _star_history(False), [_u(p, r) for p in 'pq*' for r in 'abc']),
    'two open folders, blocked in one': (
        TWO_OPEN_FOLDERS,
        [[('add', t) for t in (
            ('...', 'folder', 'f', 'parent', 'doc', 'd'),
            ('...', 'folder', 'g', 'parent', 'doc', 'd'), cw.bare('a', 'base', 'doc:d'),
            cw.bare('*', 'viewer', 'folder:f'), cw.bare('*', 'viewer', 'folder:g'),
            cw.bare('b', 'blocked', 'folder:g'))],
         [('add', cw.bare('a', 'blocked', 'folder:f'))]], OPEN_GRID),
    'a userset excepted under a userset star': (
        USERSET_STAR,
        [[('add', ('...', 'folder', 'f', 'parent', 'doc', 'd')),
          ('add', _g('*', 'viewer'))], [('add', _g('g', 'blocked'))]],
        [_g('g', 'view', 'doc', 'd')]),
    'a userset no longer excepted': (
        USERSET_STAR,
        [[('add', ('...', 'folder', 'f', 'parent', 'doc', 'd')), ('add', _g('*', 'viewer')),
          ('add', _g('g', 'blocked'))], [('remove', _g('g', 'blocked'))]],
        [_g('g', 'view', 'doc', 'd')]),
}


def _small(name, monkeypatch, *, side, size, rule=None, rows=None):
    """What the last batch of world ``name`` shows: 'green', 'stale ALLOW', 'wrong deny',
    'rows', 'outbox', or the name of the exception. ``rows``, a list, also takes whether the
    rows differ, which a wrong answer would otherwise hide."""
    schema, batches, grid = SMALL[name]
    engine = cw._memory_engine(None)
    with closing(World(engine, schema, store_id='new', paranoia='off')) as new, \
            closing(World(engine, schema, store_id='old', paranoia='off',
                          processor=OneAtATime)) as old:
        for step, ops in enumerate(batches):
            seen = []
            for w, is_new in ((new, True), (old, False)):
                last = outbox_watermark(w.session, w.store_id)
                with monkeypatch.context() as mp:
                    if is_new:
                        mp.setattr(blocks, 'SIDE', side)
                        mp.setattr(overlay, 'PAIRS_IN_MEMORY', size)
                        if rule is not None and step == len(batches) - 1:
                            evaluate = blocks_mutants.mutant(rule)
                            evaluate.__globals__['SIDE'] = side
                            mp.setattr(blocks, 'evaluate', evaluate)
                    try:
                        ov.send(w, ops)
                    except Exception as exc:
                        return type(exc).__name__
                seen.append(w.outbox(last))
        allow, deny = new.diffs(grid)
        if rows is not None:
            rows.append(new.rows() != old.rows())
        if allow or deny:
            return 'stale ALLOW' if allow else 'wrong deny'
        if new.rows() != old.rows():
            return 'rows'
        return 'green' if seen[0] == seen[1] else 'outbox'


@pytest.mark.parametrize('size', [overlay.PAIRS_IN_MEMORY, 1])
@pytest.mark.parametrize('side', [None, *SIDES])
@pytest.mark.parametrize('name', SMALL)
def test_the_small_worlds(monkeypatch, name, side, size):
    assert _small(name, monkeypatch, side=side, size=size) == 'green'


#: (rule, world, side, how it then fails), at the shipped bound. RUN 2026-12-26, SQLite. With
#: ``blocks.py`` itself removing first: ``4 failed``, ``assert 'ValueError' == 'green'``
SMALL_CAUGHT = [
    ('removals before additions', 'a star arrives, the person held by an edge that goes',
     'across', 'ValueError'),
    ('a person without a node not written', 'a star arrives, the person without a node',
     'across', 'outbox'),
    ('exceptions of one operand for all, a person at a time',
     'two open folders, blocked in one', 'across', 'stale ALLOW'),
    ('exceptions of one operand for all, an object at a time',
     'two open folders, blocked in one', 'down', 'stale ALLOW'),
    ('a userset excepted by an operand admitted', 'a userset excepted under a userset star',
     None, 'stale ALLOW'),
    ('a userset exception not forgotten', 'a userset no longer excepted', None, 'wrong deny'),
]

#: of those, the two a check read past until it took the stored answer (TK-356): the rows differ
#: as well, which was all that showed them before
SHOWN_BY_ROWS = ('a userset excepted by an operand admitted',
                 'a userset exception not forgotten')


@pytest.mark.parametrize('rule, name, side, failure', SMALL_CAUGHT,
                         ids=[r for r, *_ in SMALL_CAUGHT])
def test_each_broken_rule_is_seen_in_a_small_world(monkeypatch, rule, name, side, failure):
    rows: list = []
    assert _small(name, monkeypatch, side=side, size=overlay.PAIRS_IN_MEMORY,
                  rule=rule, rows=rows) == failure
    if rule in SHOWN_BY_ROWS:
        assert rows[-1], 'the stored rows no longer show the broken rule'


# --------------------------------------------------------------------------- #
# How much is held, and what the path bound refuses
# --------------------------------------------------------------------------- #

HELD = 'a piece that does not fit is accepted'
MANY = '''model
  schema 1.1
type user
type group
  relations
    define member: [user]
type doc
  relations
    define no: [user]
    define g: [group#member]
    define view: g but not no
'''


@pytest.mark.parametrize('rule', [None, HELD])
def test_a_small_bound_bounds_what_is_held(memory, monkeypatch, rule):
    """20 people gain 60 documents at a bound of 50 pairs: a piece is halved until it fits, so
    no more than four times the bound is ever held."""
    monkeypatch.setattr(overlay, 'PAIRS_IN_MEMORY', 50)
    held, done = [], overlay.Overlay._done

    def note(self, was):
        done(self, was)
        held.append(self.most_held)
    monkeypatch.setattr(overlay.Overlay, '_done', note)
    w = memory(MANY, paranoia='off')
    w.run(*(('add', ('member', 'group', 'g', 'g', 'doc', f'd{i}')) for i in range(60)))
    if rule is not None:
        monkeypatch.setattr(blocks, 'evaluate', blocks_mutants.mutant(rule))
    held.clear()
    w.run(*(('add', cw.bare(f'u{i}', 'member', 'group:g')) for i in range(20)))
    assert (max(held) <= 4 * 50) == (rule is None), max(held)
    assert w.diffs([('...', 'user', 'u3', 'view', 'doc', 'd9')]) == ([], [])


# person p moves from group 1 to group 2, both of which view one page
MOVED = '''model
  schema 1.1
type user
type group
  relations
    define x: [user]
    define a: [user] but not x
type page
  relations
    define z: [user]
    define v: [group#a] but not z
'''


@pytest.mark.parametrize('size, moved', [(1, True), (2, True), (50_000, False)])
def test_a_move_at_the_path_bound_is_refused_when_one_piece_holds_both(
        memory, monkeypatch, size, moved):
    """All additions of a piece go before its removals, so both paths are counted for a moment
    (``blocks.py::_write``). One object at a time accepts this move (RUN 2026-12-26)."""
    def t(person, group):
        return ('...', 'user', person, 'a', 'group', group)
    monkeypatch.setattr(core, 'MAX_PATH_COUNT', 1)
    monkeypatch.setattr(overlay, 'PAIRS_IN_MEMORY', size)
    w = memory(MOVED, paranoia='off')
    ov.send(w, [('add', ('a', 'group', g, 'v', 'page', '1')) for g in '12']
            + [('add', t('p', '1'))])
    move = [('remove', t('p', '1')), ('add', t('p', '2'))]
    if moved:
        ov.send(w, move)
    else:
        with pytest.raises(PathCountExceeded):
            ov.send(w, move)
    assert w.diffs([('...', 'user', 'p', 'v', 'page', '1')]) == ([], [])


# --------------------------------------------------------------------------- #
# Random schemas and histories
# --------------------------------------------------------------------------- #

def _show(e):
    if e[0] == 'd':
        kinds = {'u': 'user', '*': 'user:*', 'g': 'group#member', 'v': 'folder#v0'}
        return '[' + ', '.join(kinds[k] for k in e[1]) + ']'
    if e[0] == 'r':
        return e[1]
    if e[0] == 'f':
        return e[1] + ' from up'
    op = {'or': ' or ', 'and': ' and ', 'not': ' but not '}[e[0]]
    return '(' + _show(e[1]) + op + _show(e[2]) + ')'


def _kinds(e):
    if e[0] == 'd':
        return set(e[1])
    return set() if e[0] in 'rf' else _kinds(e[1]) | _kinds(e[2])


def _schema(r):
    """Folders and documents, each with a parent folder; boolean relations over grants,
    other relations and ``from``, the folders' recursive now and then."""
    out = {}
    group_excludes = r.random() < .35
    for t in ('folder', 'doc'):
        rels: dict = {}
        for i in range(r.randint(3, 5)):
            name = f'v{i}'

            def direct(t=t):
                k = [x for x in 'u*g' if r.random() < {'u': .7, '*': .4, 'g': .6}[x]] or ['u']
                if t == 'doc' and r.random() < .2:
                    k.append('v')
                return ('d', k)

            def leaf(t=t, i=i, direct=direct):
                x = r.random()
                if i and x < .38:
                    return ('r', f'v{r.randrange(i)}')
                if x < .62:
                    return ('f', f'v{r.randrange(3 if t == "doc" else i + 1)}')
                return direct()

            def clean(e, t=t, name=name):      # no recursion under a negation
                if e[0] == 'f' and t == 'folder' and e[1] == name:
                    return ('d', ['u'])
                if e[0] in ('or', 'and', 'not'):
                    return (e[0], clean(e[1], t, name), clean(e[2], t, name))
                return e

            def tree(d, leaf=leaf, clean=clean):
                if d == 0:
                    return leaf()
                op = r.choice(['or', 'and', 'not', 'not'])
                a, b = tree(r.randrange(d)), tree(r.randrange(d))
                return (op, a, clean(b) if op == 'not' else b)
            if i == 0:
                e = direct()
            else:
                e = tree(r.choice([1, 2, 2, 3]))
                if t == 'folder' and r.random() < .4:
                    e = ('or', e, ('f', name))
                if r.random() < .35:
                    e = ('not', e, ('d', ['u'] + (['g'] if r.random() < .4 else [])))
            rels[name] = e
        out[t] = rels
    text = 'model\n  schema 1.1\ntype user\ntype group\n  relations\n'
    if group_excludes:
        text += ('    define raw: [user, group#member]\n    define out: [user]\n'
                 '    define member: raw but not out\n')
    else:
        text += '    define member: [user, group#member]\n'
    for t, rels in out.items():
        text += f'type {t}\n  relations\n    define up: [folder]\n'
        text += ''.join(f'    define {n}: {_show(e)}\n' for n, e in rels.items())
    return group_excludes, out, text


def _history(r, group_excludes, sch, big, steps):
    """``(batches, people, keys)``: each batch a list of ``(op, raw)`` over what the ones
    before it left, one of several kinds of change."""
    people = [f'p{i}' for i in range(r.choice([9, 14]) if big else 5)]
    names = dict(group=['g0', 'g1', 'g2'], folder=[f'f{i}' for i in range(6 if big else 3)],
                 doc=[f'd{i}' for i in range(14 if big else 5)])
    raw_rel = 'raw' if group_excludes else 'member'

    def anytuple():
        x = r.random()
        if x < .3:
            g = r.choice(names['group'])
            if group_excludes and r.random() < .25:
                return ('...', 'user', r.choice(people), 'out', 'group', g)
            other = r.choice(names['group'])
            if r.random() < .25 and other < g:
                return ('member', 'group', other, raw_rel, 'group', g)
            return ('...', 'user', r.choice(people), raw_rel, 'group', g)
        t = r.choice(['folder', 'doc', 'doc'])
        o = r.choice(names[t])
        if x < .55:
            return ('...', 'folder', r.choice(names['folder']), 'up', t, o)
        rel = r.choice(list(sch[t]))
        kinds = sorted(_kinds(sch[t][rel]))
        if not kinds:
            return anytuple()
        return {'u': ('...', 'user', r.choice(people), rel, t, o),
                '*': ('...', 'user', '*', rel, t, o),
                'g': ('member', 'group', r.choice(names['group']), rel, t, o),
                'v': ('v0', 'folder', r.choice(names['folder']), rel, t, o)}[r.choice(kinds)]

    held: set = set()
    batches = []
    for step in range(steps):
        now, ops = set(held), []

        def put(x, now=now, ops=ops):
            if x not in now:
                now.add(x)
                ops.append(('add', x))

        def drop(x, now=now, ops=ops):
            now.discard(x)
            ops.append(('remove', x))
        mode = r.choice(['mix', 'mix', 'leave', 'swap', 'wide']) if step else 'seed'
        if mode == 'seed':
            for _ in range(60 if big else 20):
                put(anytuple())
        elif mode == 'mix':
            for _ in range(r.choice([2, 4, 9])):
                if now and r.random() < .5:
                    drop(r.choice(sorted(now)))
                else:
                    put(anytuple())
        elif mode == 'leave':       # everything of some people, some of it back at once
            for p in r.sample(people, r.choice([1, 2])):
                mine = [x for x in sorted(now) if x[2] == p]
                for x in mine:
                    drop(x)
                for x in mine:
                    if r.random() < .4:
                        put(x)
        elif mode == 'swap':        # parents and stars change together with joins
            for x in [x for x in sorted(now) if x[3] == 'up' or x[2] == '*']:
                if r.random() < .35:
                    drop(x)
                    if x[3] == 'up':
                        put((*x[:2], r.choice(names['folder']), *x[3:]))
            put(anytuple())
        else:                       # several people on a widely used group, and a loss
            g = r.choice(names['group'])
            for p in r.sample(people, r.choice([1, 3])):
                x = ('...', 'user', p, raw_rel, 'group', g)
                (drop if x in now else put)(x)
            stars = [x for x in sorted(now) if x[2] == '*' or x[3] == 'out']
            if stars:
                drop(r.choice(stars))
        if ops:
            batches.append(ops)
            held = now
    keys = ([('group', 'member', g) for g in names['group']]
            + [(t, n, o) for t in sch for n in sch[t] for o in names[t]])
    return batches, people, keys


def _case(engine, seed, mp, tag):
    """One schema and history in two worlds. 'refused' where the compiler refuses the schema."""
    r = random.Random(seed * 104729 + 77)
    group_excludes, sch, text = _schema(r)
    big = r.random() < .5
    try:
        new = World(engine, text, store_id=f'new{tag}{seed}', paranoia='off')
    except (ValueError, NotImplementedError):
        return 'refused'
    with closing(new), closing(World(engine, text, store_id=f'old{tag}{seed}',
                                     paranoia='off', processor=OneAtATime)) as old:
        side = r.choice([None, *SIDES])
        size = r.choice([overlay.PAIRS_IN_MEMORY, 300, 60, 12, 3, 1])
        batches, people, keys = _history(r, group_excludes, sch, big, steps=7)
        for step, ops in enumerate(batches):
            how = r.choice(('public', *ov.ROUTES))
            here = f'seed {seed} step {step} {how} side {side} bound {size}'
            outcome = []
            for w, is_new in ((new, True), (old, False)):
                last = outbox_watermark(w.session, w.store_id)
                with mp.context() as m:
                    if is_new:
                        m.setattr(blocks, 'SIDE', side)
                        m.setattr(overlay, 'PAIRS_IN_MEMORY', size)
                    try:
                        ov.send(w, ops, how)
                        outcome.append(('ok', w.outbox(last)))
                    except AdmissionRejected:
                        outcome.append(('refused', None))
            assert outcome[0][0] == outcome[1][0], here
            if outcome[0][0] != 'ok':
                return 'run'
            assert new.rows() == old.rows(), here
            assert outcome[0][1] == outcome[1][1], here
            grid = []
            for _ in range(30):
                t, rel, o = r.choice(keys)
                z = r.random()
                grid.append(('...', 'user', r.choice([*people, 'ghost']), rel, t, o) if z < .6
                            else ('...', 'user', '*', rel, t, o) if z < .75
                            else ('member', 'group', r.choice(['g0', 'g1']), rel, t, o))
            assert new.diffs(grid) == ([], []), here
    return 'run'


#: ``ZANZIBAR_BLOCK_FUZZ=first:count`` for a longer run
_FIRST, _COUNT = (int(x) for x in os.environ.get('ZANZIBAR_BLOCK_FUZZ', '0:6').split(':'))


@pytest.mark.parametrize('chunk', range(4))
def test_random_histories_leave_what_one_object_at_a_time_leaves(monkeypatch, chunk):
    seeds = range(_FIRST + chunk * _COUNT, _FIRST + (chunk + 1) * _COUNT)
    engine = cw._memory_engine(None)
    ran = [_case(engine, seed, monkeypatch, 'm') for seed in seeds]
    assert ran.count('run') >= len(seeds) // 2, ran


def test_random_histories_on_the_database_of_the_run(tmp_path, monkeypatch):
    engine = engine_for(tmp_path)
    ran = [_case(engine, seed, monkeypatch, 's') for seed in range(3)]
    assert 'run' in ran, ran
