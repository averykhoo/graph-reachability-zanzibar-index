"""A group as the subject (``T:o#p``) reads the STORED answer of an ``and`` / ``but not``
relation, as a person does. Only the keys ``schema/selfmoves.py::UsersetMoves`` names are still
evaluated. The dangerous side is a key it does not name whose answer OpenFGA's self-relation
changes: a wrong ALLOW when the change was an exclusion.

Row: TK-356. Evidence: docs/tk356-group-reads-2026-12-27.md. Sabotage runs are in the
docstrings. With ``ZANZIBAR_TEST_DSN`` set the store worlds live on that server.
"""
from __future__ import annotations

import itertools
import random
import sys
import types
from collections import Counter
from pathlib import Path

import pytest
from sqlalchemy import event
from sqlmodel import Session

import tests.oracle as oracle_module
import tests.test_tk369_pair_reads as t369
from formal.conformance import corpus
from tests.dbengine import shared_engine
from tests.test_bulk_build import _seed_source
from zanzibar.schema.errors import AdmissionRejected
from zanzibar.schema.parser import parse_schema_ast
from zanzibar.schema.selfmoves import UsersetMoves
from zanzibar.schema.syntax import Exclusion, Intersection, Union
from zanzibar.store import Store, rebuild_index
from zanzibar.store.schema_io import open_graph_index

pytestmark = pytest.mark.filterwarnings('ignore')

FORMS = pytest.mark.parametrize('form', ['rows', 'sets'])
FIXTURES = Path(__file__).parent / 'fga_schemas'


@pytest.fixture
def engine(tmp_path):
    e = shared_engine(tmp_path, 'tk356.db')
    yield e
    e.dispose()


# --------------------------------------------------------------------------- #
# The oracle without the rule: what the processor stores
# --------------------------------------------------------------------------- #

_RULE = "(subject[2] != '...' and subject[1] != '*' and subject == key)"
_RETURN = '        return sat(object_type, object_name, relation)\n'


def _variant(name: str, *changes):
    """A copy of ``tests/oracle.py`` with text replaced; the file itself is not touched."""
    source = Path(oracle_module.__file__).read_text()
    for old, new in changes:
        assert source.count(old) == 1, old
        source = source.replace(old, new)
    module = types.ModuleType(name)
    sys.modules[name] = module
    exec(compile(source, name, 'exec'), module.__dict__)  # noqa: S102
    return module


# ``check`` with no object name hands out its memoized ``sat``, so that one world of tuples and
# one subject answers many objects.
_SHARED = (_RETURN, '        if object_name is None:\n            return sat\n' + _RETURN)
ON = _variant('tk356_oracle_with_rule', _SHARED)
OFF = _variant('tk356_oracle_without_rule', _SHARED, (_RULE, '(False)'))


class _Pair:
    """One schema, asked with and without the self-relation."""

    def __init__(self, text: str):
        self.sides = []
        for module in (ON, OFF):
            side = module.Oracle.__new__(module.Oracle)
            side.ast = module.parse_schema_ast(text)
            self.sides.append(side)

    def answers(self, tuples, subject):
        """``(with, without)``: two ``f(type, name, relation)`` for one userset subject."""
        out = []
        for module, side in zip((ON, OFF), self.sides, strict=True):
            side.tuples = [module.OracleTuple(*t) for t in tuples]
            out.append(side.check(*subject, None, None, None))
        return out


def _missed(pair, moves, keys, derived, tuples, subjects, names, seen: Counter):
    """The first ``(subject, object)`` where the rule changes a derived answer that ``moves``
    does not name."""
    for subject in subjects:
        s_pred, s_type, s_name = subject
        with_rule, without = pair.answers(tuples, subject)
        for o_type, rel in derived:
            for o_name in names[o_type]:
                own = (o_type, o_name) == (s_type, s_name)
                if (own and rel == s_pred) or moves.moved(s_type, s_pred, o_type, rel,
                                                          own_object=own):
                    continue
                seen['asked'] += 1
                if with_rule(o_type, o_name, rel) != without(o_type, o_name, rel):
                    return subject, (o_type, o_name, rel)
    return None


def _derived(ast) -> list:
    """Relations with ``and`` / ``but not`` in or under them."""
    def boolean(expr):
        if isinstance(expr, (Intersection, Exclusion)):
            return True
        return isinstance(expr, Union) and any(boolean(c) for c in expr.children)
    moves = UsersetMoves(ast)
    out = {k for k, e in ast.items() if boolean(e)}
    todo = list(out)
    while todo:
        for reader in moves._readers.get(todo.pop(), ()):
            if reader not in out:
                out.add(reader)
                todo.append(reader)
    return sorted(out)


def _slots(ast):
    """``(subject type, predicate, star, relation, object type)`` a tuple can have."""
    out = set()
    for (o_type, rel), expr in ast.items():
        stack = [expr]
        while stack:
            e = stack.pop()
            if hasattr(e, 'restrictions'):
                out |= {(r.type, r.predicate, r.wildcard, rel, o_type) for r in e.restrictions}
            stack += getattr(e, 'children', ())
            stack += [x for x in (getattr(e, 'base', None), getattr(e, 'subtract', None))
                      if x is not None]
    return sorted(out)


def _parse(text):
    try:
        return parse_schema_ast(text)
    except ValueError:
        return None


# --------------------------------------------------------------------------- #
# The exhaustive family: two types, a derived reader on the second
# --------------------------------------------------------------------------- #

_HEAD = 'model\n  schema 1.1\ntype user\n'


def _family():
    ms = ['[g#m]', '[g#a]', '[g#m, g#a]', '[g:*#m]', '[g:*#a]', 'a', '[g#m] or a', '[g#a] or a',
          'm from par', 'a from par', 'a or a from par', 'a or m from par',
          '[g#a] but not [g:*#m]', '[user]']
    as_ = ['[g#a]', '[g#m]', '[g:*#m]', 'm', 'm or [g#m]', 'm or [g:*#a]', 'm from par',
           'm or m from par', 'm but not [g#m]', 'm and [g#m]', 'm and m from par', '[user]']
    vs = ['[g#m] but not b', '[g#a] but not b', 'b but not [g#m]', 'b but not [g#a]',
          'b and [g#m]', 'b and [g#a]', 'm from par but not b', 'a from par but not b',
          'b but not a from par', 'b and a from par', '[g:*#a] but not b',
          '(b or a from par) but not [g#m]']
    for m, a, b, v in itertools.product(ms, as_, ('[g#m]', '[g#a]', 'm from par', '[g:*#m]'), vs):
        yield (_HEAD + f'type g\n  relations\n    define par: [g]\n    define m: {m}\n'
               f'    define a: {a}\ntype d\n  relations\n    define par: [g]\n'
               f'    define b: {b}\n    define v: {v}\n')


def _exhaust(schemas: int, seen: Counter):
    """Every tuple set of up to 2 tuples over every ``schemas``-th schema of the family (two
    ``g``, one ``d``). The first miss, or None."""
    names = {'g': ('1', '2'), 'd': ('1',)}
    texts = list(_family())
    random.Random(1).shuffle(texts)
    for text in texts[::schemas]:
        ast = _parse(text)
        if ast is None:
            continue
        seen['schemas'] += 1
        pair, moves = _Pair(text), UsersetMoves(ast)
        tuples = [(p, st, sn, rel, ot, on)
                  for st, p, star, rel, ot in _slots(ast) if st != 'user'
                  for sn in (('*',) if star else ('1', '2')) for on in names[ot]]
        derived = _derived(ast)
        for size in range(3):
            for world in itertools.combinations(tuples, size):
                got = _missed(pair, moves, sorted(ast), derived, world,
                              [('m', 'g', '1'), ('a', 'g', '1')], names, seen)
                if got:
                    return text, world, got
    return None


#: all of them: bound 3 takes minutes and was run once (the doc), bound 2 stays in the gate.
EVERY = 1


def test_no_miss_in_the_exhaustive_family():
    """Sabotage (2026-12-27): ``moved`` returns False -- this, the random schemas and every
    counterexample red."""
    seen: Counter = Counter()
    assert _exhaust(EVERY, seen) is None
    assert seen['schemas'] >= 200 and seen['asked'] >= 300_000, seen


def test_the_old_exemption_is_caught_by_the_family(monkeypatch):
    """The design's first analysis skipped every reader of the subject's own shape. Planted here,
    the family finds a miss."""
    monkeypatch.setattr(UsersetMoves, '_travels', lambda self, ref, shape, flags: ref != shape)
    miss = _exhaust(EVERY, Counter())
    assert miss is not None, 'the old exemption went unnoticed'


# --------------------------------------------------------------------------- #
# Random schemas, with [T#r] and `r from parent` on the relation r rewrites to
# --------------------------------------------------------------------------- #

def _random_schema(r: random.Random) -> str:
    """2 or 3 entity types, links to any type (their own too), nested operators."""
    types_ = ['a', 'b', 'c'][:r.randint(1, 3)]
    rels = {t: [f'r{i}' for i in range(r.randint(2, 4))] for t in types_}
    links = {t: ['p'] + (['q'] if r.random() < .3 else []) for t in types_}
    parents = {(t, l): r.sample(types_, r.randint(1, min(2, len(types_))))
               for t in types_ for l in links[t]}
    star = r.choice([0, .2, .5])
    lines = ['model', '  schema 1.1', 'type user']

    def direct():
        out = ['user'] if r.random() < .35 else []
        for _ in range(r.randint(0 if out else 1, 3)):
            t = r.choice(types_)
            out.append(t + (':*' if r.random() < star else '') + '#' + r.choice(rels[t]))
        if r.random() < .08:
            out.append('user:*')
        return '[' + ', '.join(dict.fromkeys(out)) + ']'

    def expr(t, depth):
        if depth == 0 or r.random() < .3:
            y = r.random()
            if y < .4:
                return direct()
            if y < .7:
                return r.choice(rels[t])
            link = r.choice(links[t])
            return f'{r.choice(rels[r.choice(parents[t, link])])} from {link}'
        op = r.choice(['or', 'or', 'and', 'but not'])
        return f'({expr(t, depth - 1)} {op} {expr(t, depth - 1)})'
    deep = r.choice([1, 2, 2, 3])
    for t in types_:
        lines += [f'type {t}', '  relations']
        for link in links[t]:
            lines.append(f'    define {link}: [' + ', '.join(
                p + (':*' if r.random() < star / 3 else '') for p in parents[t, link]) + ']')
        for rel in rels[t]:
            body = expr(t, r.randint(0, deep))
            lines.append(f'    define {rel}: ' + (body[1:-1] if body[0] == '(' else body))
    return '\n'.join(lines) + '\n'


def _random_tuple(r, slots, names):
    st, p, star, rel, ot = r.choice(slots)
    return p, st, '*' if star else r.choice(names), rel, ot, r.choice(names)


def test_no_miss_on_random_schemas():
    seen: Counter = Counter()
    for seed in range(7000):
        r = random.Random(seed)
        text = _random_schema(r)
        ast = _parse(text)
        if ast is None or not _derived(ast) or len(ast) > 14:
            continue
        seen['schemas'] += 1
        pair, moves, derived, slots = _Pair(text), UsersetMoves(ast), _derived(ast), _slots(ast)
        names = {t: ('1', '2') for t, _ in ast}
        subjects = [(p, t, '1') for t, p in sorted(ast)]
        for _ in range(4):
            tuples = sorted({_random_tuple(r, slots, names['a'])
                             for _ in range(r.choice([3, 6, 12]))})
            seen['worlds'] += 1
            got = _missed(pair, moves, sorted(ast), derived, tuples, subjects, names, seen)
            assert got is None, (seed, text, tuples, got)
    assert seen['schemas'] >= 500 and seen['asked'] >= 100_000, seen


# --------------------------------------------------------------------------- #
# The shipped schemas: what is still evaluated
# --------------------------------------------------------------------------- #

#: Every ``shape>key`` of a shipped schema on which a userset is evaluated on an object other
#: than its own. Jira has none; Confluence only ``organization#member``. A new entry costs that
#: lookup its speed; a lost one needs the argument why the answer cannot move.
PINNED = {
    'fga/boolean_wildcards': 'doc#editor>doc#inherited doc#public>doc#inherited',
    'fga/confluence': 'organization#member>page#can_manage_restrictions '
        'organization#member>page#can_remove_restrictions '
        'organization#member>space#can_add_restrictions '
        'organization#member>space#can_delete_restrictions '
        'organization#member>space#can_edit_blogs organization#member>space#can_edit_pages '
        'organization#member>space#can_remove_any_restrictions '
        'organization#member>space#can_view_pages organization#member>space#granted_view',
    'fga/demorgans_law_2': 'attr#_all_users>cond#user_missing_requirement '
                           'cond#_all_users>role#role_user_met',
    'fga/demorgans_reverse': 'attr#_all_docs>cond#requirement_not_met '
                             'cond#_all_docs>role#access cond#_all_docs>user#access',
    'fga/star_admitting_intersection': 'attr#_all_users>cond#user_missing_requirement '
                                       'cond#_all_users>role#role_user_met',
    'fga/userset_over_derived': 'team#member>doc#editor team#member>doc#inherited '
                                'team#member>folder#editor',
    'fga/wildcard_userset_cross': 'folder#owner>doc#reader team#lead>doc#reader '
                                  'team#lead>folder#owner team#lead>folder#viewer',
    'corpus/derived_userset_subject': 'group#allowed>doc#viewer',
    'corpus/selfrel_cross_object': 'group#admin>doc#nb',
    'corpus/selfrel_cross_object_no_admin_restriction': 'group#admin>doc#nb',
    'corpus/derived_userset': 'group#base>doc#viewer',
    'corpus/derived_ttu_fromchain': 'folder#editor>doc#inherited',
}


def _shipped():
    out = {f'fga/{p.stem}': p.read_text() for p in sorted(FIXTURES.glob('*.fga'))}
    for name in dir(corpus):
        value = getattr(corpus, name)
        if name.isupper() and isinstance(value, dict):
            for key, entry in value.items():
                if isinstance(entry, tuple) and isinstance(entry[0], str):
                    out.setdefault(f'corpus/{key}', entry[0])
    return out


def test_the_keys_shipped_schemas_still_evaluate():
    found, count = {}, 0
    for name, text in _shipped().items():
        ast = _parse(text)
        if ast is None:
            continue
        count += 1
        moves, derived = UsersetMoves(ast), _derived(ast)
        keys = [f'{t}#{p}>{o}#{rel}' for t, p in sorted(ast) for o, rel in derived
                if moves.moved(t, p, o, rel, own_object=False)]
        if keys:
            found[name] = ' '.join(keys)
    assert count >= 55
    assert {n: sorted(k.split()) for n, k in found.items()} == {
        n: sorted(k.split()) for n, k in PINNED.items()}


# --------------------------------------------------------------------------- #
# The counterexamples of the failed design, on the index itself
# --------------------------------------------------------------------------- #

def _text(*blocks):
    return _HEAD + ''.join(blocks)


def _type(name, **relations):
    return f'type {name}\n  relations\n' + ''.join(
        f'    define {k}: {v}\n' for k, v in relations.items())


def T(p, st, sn, rel, ot, on):
    return p, st, sn, rel, ot, on


_GROUP = _type('group', member='[user, group#any]', any='member')
NESTED = T('any', 'group', '1', 'member', 'group', '2')

#: name -> (schema, tuples, the question, its answer). The first three are the check's A, B and
#: C; the next two its second fault (the subject's own relation on ANOTHER object).
CASES = {
    'A-wrong-ALLOW': (
        _text(_GROUP, _type('doc', blocked='[group#member]',
                            viewer='[group#member] but not blocked')),
        [NESTED, T('member', 'group', '2', 'blocked', 'doc', '1'),
         T('member', 'group', '1', 'viewer', 'doc', '1')],
        T('member', 'group', '1', 'viewer', 'doc', '1'), False),
    'B-wrong-DENY': (
        _text(_type('g', m='a', a='[g#m]'),
              _type('d', b='[g#a]', v='b but not [g#a]')),
        [T('m', 'g', '1', 'a', 'g', '2'), T('a', 'g', '2', 'b', 'd', '1')],
        T('m', 'g', '1', 'v', 'd', '1'), True),
    'C-from': (
        _text(_type('folder', parent='[folder]', viewer='[user] or can_view from parent',
                    can_view='viewer'),
              _type('doc', parent='[folder]', blocked='[user]',
                    viewer='viewer from parent but not blocked')),
        [T('...', 'folder', '1', 'parent', 'folder', '2'),
         T('...', 'folder', '2', 'parent', 'doc', '1')],
        T('viewer', 'folder', '1', 'viewer', 'doc', '1'), True),
    'shape-on-another': (
        _text(_type('group', member='[user, group#any]', any='member', banned='[user]',
                    active='member but not banned')),
        [NESTED], T('member', 'group', '1', 'active', 'group', '2'), True),
    'derived-shape-on-another': (
        _text(_type('group', banned='[user]', member='[user, group#any] but not banned',
                    any='member')),
        [NESTED], T('member', 'group', '1', 'member', 'group', '2'), True),
}


def _keys(side, ids, implicit):
    nodes = side.idx._load_nodes(ids)
    return {(n.type, n.name, n.predicate) for n in nodes.values() if n.wildcard == ''} | implicit


def _compare_reads(w, side, subjects, seen: Counter, filtered: bool = True):
    """``check``, ``lookup`` (whole, filtered and as a bitmap) and ``lookup_reverse`` of every
    userset subject against the oracle."""
    ast = w.ast
    mentioned = {(t[1], t[2]) for t in w.stored} | {(t[4], t[5]) for t in w.stored}
    names = sorted({n for _t, n in mentioned if n != '*'})
    objects = sorted({(rel, t, n) for t, rel in ast for tt, n in mentioned
                      if tt == t and n != '*'})
    truth = {}
    for s in subjects:
        for rel, t, n in objects:
            truth[s, rel, t, n] = want = w.oc(*s, rel, t, n)
            assert side.check(*s, rel, t, n) is want, ('check', s, (rel, t, n), want)
            seen['check allow' if want else 'check deny'] += 1
    for s in subjects:
        whole = side.lookup(*s)
        got = _keys(side, whole.node_ids, whole.implicit_keys)
        every = {(t, rel) for t, rel, v in whole.markers if v == 'all'}
        for rel, t, n in objects:
            assert ((t, n, rel) in got or (t, rel) in every) is truth[s, rel, t, n], (
                'lookup', s, (rel, t, n), truth[s, rel, t, n])
        seen['lookup'] += 1
        if not filtered:
            continue
        for t, rel in sorted(ast):
            some = side._lookup_filtered(*s, t, rel)
            want = side.filter_result(whole, t, rel)
            assert (some.node_ids, some.implicit_keys, some.markers) == (
                want.node_ids, want.implicit_keys, want.markers), ('filtered', s, t, rel)
            names_, everything = side._forward_names(*s, t, rel)
            for n in (n for r2, t2, n in objects if (t2, r2) == (t, rel)):
                assert (everything or n in names_) is truth[s, rel, t, n], (
                    'names', s, (rel, t, n))
            seen['filtered ids'] += len(some.node_ids)
    for rel, t, n in objects:
        res = side.lookup_reverse(rel, t, n)
        got = _keys(side, res.node_ids, res.implicit_keys)
        out = _keys(side, res.excluded_node_ids, res.implicit_excluded_keys)
        any_ = {(mt, mp) for mt, mp, v in res.markers if v == 'any'}
        for s in subjects:
            p, st, sn = s
            if (st, sn) not in mentioned and (st, sn) != (t, n):
                continue
            key = (st, sn, p)
            has = key in got or ((st, p) in any_ and key not in out)
            assert has is truth[s, rel, t, n], ('reverse', s, (rel, t, n), truth[s, rel, t, n])
        seen['reverse'] += 1
    assert names


def _usersets(w):
    names = sorted({n for t in w.stored for n in (t[2], t[5]) if n != '*'})
    return [(p, t, n) for t, p in sorted(w.ast) for n in names]


@FORMS
@pytest.mark.parametrize('case', sorted(CASES))
def test_the_counterexamples(engine, case, form):
    """Sabotage (2026-12-27), ``selfmoves.py``, SQLite:

    * the old exemption (``_travels`` returns ``ref != shape``) -- A, B and C red on both
      forms; A: ``assert True is False`` where
      ``True = check(*('member', 'group', '1', 'viewer', 'doc', '1'))``
    * ``moved`` drops the shape's own relation on other objects (the prototype's second
      fault) -- ``derived-shape-on-another`` alone red on both forms,
      ``False = check(*('member', 'group', '1', 'member', 'group', '2'))``"""
    text, tuples, question, answer = CASES[case]
    with Session(engine) as s:
        w = t369.World(s, (text, frozenset(), tuples))
        assert sorted(w.stored) == sorted(tuples)
        assert w.oc(*question) is answer
        side = getattr(w, form)
        side.idx.sets_form = form == 'sets'
        assert side.check(*question) is answer
        seen: Counter = Counter()
        _compare_reads(w, side, _usersets(w), seen)
        assert seen['check allow'] and seen['check deny'], seen


# --------------------------------------------------------------------------- #
# Random worlds on the index, both forms
# --------------------------------------------------------------------------- #

def _graph_worlds(seed: int):
    """``(schema, no object wildcards, tuples)`` the graph index takes, endlessly."""
    r = random.Random(seed)
    while True:
        text = _random_schema(r)
        ast = _parse(text)
        if ast is None or not _derived(ast) or len(ast) > 11:
            continue
        slots = _slots(ast)
        yield text, frozenset(), sorted({_random_tuple(r, slots, ['1', '2'])
                                         for _ in range(r.choice([6, 10, 16]))})


@pytest.mark.parametrize('seed', range(3))
def test_random_worlds_match_the_oracle(engine, seed):
    """Sabotage (2026-12-27), one at a time, then restored:

    * ``_self_lookup`` reads no stored residue -- ``[0]``:
      ``('lookup', ('r0', 'a', '2'), ('r3', 'a', '1'), True)``
    * ``_self_lookup`` keeps a stored answer that ``check`` refuses -- ``[2]``:
      ``('lookup', ('r2', 'b', '1'), ('r0', 'a', '1'), False)`` (and counterexample A)
    * ``_usersets_to_decide`` names no far shape -- ``[1]`` and ``[2]``:
      ``('reverse', ('r2', 'a', '2'), ('r3', 'a', '1'), True)``
    * ``_residues_that_can_grant`` asks starred rows only -- ``[0]``: the first line above;
      the same on sets (``pairreads.py::_grants``):
      ``('filtered', ('r0', 'a', '2'), 'a', 'r3')``"""
    seen: Counter = Counter()
    worlds = _graph_worlds(seed)
    with Session(engine) as s:
        n = 0
        while seen['worlds'] < 6:
            drawn = next(worlds)
            n += 1
            try:
                w = t369.World(s, drawn, src=f'src{n}', rows=f'rows{n}', sets=f'sets{n}')
            except ValueError:             # a schema the graph index does not take
                s.rollback()
                continue
            seen['worlds'] += 1
            for form in ('rows', 'sets'):
                side = getattr(w, form)
                side.idx.sets_form = form == 'sets'
                _compare_reads(w, side, _usersets(w), seen, filtered=form == 'rows' or n % 2 == 0)
    assert seen['check allow'] >= 100 and seen['check deny'] >= 1000, seen
    assert seen['filtered ids'] >= 50, seen


# --------------------------------------------------------------------------- #
# The stored answer is the answer without the rule
# --------------------------------------------------------------------------- #

def _star_schema(r: random.Random) -> str:
    """Star usersets and exclusions, over parents."""
    base = r.choice(['[g:*#m]', '[g:*#m, g:*#a]', '[g:*#a, g#m, user]', '(b or [g:*#m])',
                     'v from par', 'v2'])
    return _HEAD + _type('g', m=r.choice(['[user, g#m]', '[user, g#a]', '[user]', 'a']),
                         a=r.choice(['[user]', '[user, g#m]'])) + _type(
        'd', par='[d]', b=f"[{r.choice(['g:*#a', 'g:*#m', 'user'])}]",
        x=f"[{r.choice(['g#m', 'g#a', 'g#m, g#a'])}]", v2='[g:*#m, g#a] but not x',
        v=f'{base} but not x',
        w=r.choice(['v from par', 'v and b', 'v but not b', 'v2 or v from par']))


@FORMS
def test_the_stored_answer_is_the_answer_without_the_rule(engine, form):
    """Adds, removes and a rebuild; every userset, a ghost among them, against the oracle with
    the self-relation switched off.

    Sabotage (2026-12-27): ``_residue_state`` returns no exclusions -- both forms red,
    ``('stored', ('m', 'g', '1'), ('v', 'd', '2'), False)``."""
    seen: Counter = Counter()
    with Session(engine) as s:
        for seed in range(14):
            r = random.Random(seed)
            text = _star_schema(r)
            if _parse(text) is None:
                continue
            try:
                store = Store(s, f's{seed}', schema=text)
            except ValueError:
                s.rollback()
                continue
            store.widx.idx.sets_form = form == 'sets'
            pair, slots = _Pair(text), _slots(_parse(text))
            derived = sorted(store.widx.schema_info.derived_families)
            present: list = []
            for step in range(24):
                if present and r.random() < .3:
                    raw = r.choice(present)
                    store.remove_tuple(*raw)
                    present.remove(raw)
                    seen['removed'] += 1
                else:
                    raw = _random_tuple(r, slots, ['1', '2'])
                    if raw in present:
                        continue
                    try:
                        store.add_tuple(*raw)
                    except AdmissionRejected:
                        s.rollback()
                        continue
                    present.append(raw)
                s.commit()
                if step % 8 == 7:
                    if step == 23:
                        rebuild_index(s, f's{seed}')
                        s.commit()
                        store.refresh()
                    _stored_matches(store.widx, pair, derived, present, seen)
    assert seen['true'] >= 100 and seen['false'] >= 700 and seen['removed'] >= 20, seen


def _stored_matches(widx, pair, derived, present, seen: Counter):
    for subject in [(p, 'g', n) for p in ('m', 'a') for n in ('1', '2', 'ghost')]:
        _with, without = pair.answers(present, subject)
        for o_type, rel in derived:
            for o_name in ('1', '2'):
                want = without(o_type, o_name, rel)
                got = widx._check_internal(*subject, rel, o_type, o_name, reflexive=False)
                assert got is want, ('stored', subject, (rel, o_type, o_name), want)
                seen['true' if want else 'false'] += 1


# --------------------------------------------------------------------------- #
# Depth, cycles and statement counts
# --------------------------------------------------------------------------- #

DEPTH, DENSE = 1000, 8
_ORG = 'org1'


def _deep_confluence():
    """A page chain ``DEPTH`` long and ``DENSE`` pages that are all parents of each other, in a
    space of the shipped Confluence schema, each page open to everyone but restricted to
    ``group:g0``."""
    yield T('...', 'organization', _ORG, 'organization', 'space', 'XS')
    yield T('member', 'group', 'g0', 'perm_view', 'space', 'XS')
    yield T('member', 'group', 'g0', 'member', 'organization', _ORG)
    yield T('member', 'organization', _ORG, 'perm_view', 'space', 'XS')
    pages = [f'DEEP{i}' for i in range(DEPTH)] + [f'DENSE{i}' for i in range(DENSE)]
    for page in pages:
        yield T('...', 'space', 'XS', 'home_space', 'page', page)
        yield T('...', 'user', '*', 'view_open', 'page', page)
        yield T('member', 'group', 'g0', 'restricted_viewer', 'page', page)
    for first in ('DEEP0', 'DENSE0'):
        yield T('...', 'space', 'XS', 'space', 'page', first)
    for i in range(1, DEPTH):
        yield T('...', 'page', f'DEEP{i - 1}', 'parent', 'page', f'DEEP{i}')
    for i, j in itertools.permutations(range(DENSE), 2):
        yield T('...', 'page', f'DENSE{i}', 'parent', 'page', f'DENSE{j}')


def _statements(engine, ask):
    heard: list = []

    def note(*_args):
        heard.append(1)
    event.listen(engine, 'before_cursor_execute', note)
    try:
        return ask(), len(heard)
    finally:
        event.remove(engine, 'before_cursor_execute', note)


def test_a_thousand_pages_down(engine):
    """Before TK-356: ``RecursionError`` for the group's check and for "who can see" 100 pages
    down, and seconds for a dense cycle of 6.

    Sabotage (2026-12-27): ``_moved`` returns True (the live evaluation everywhere) --
    ``RecursionError: maximum recursion depth exceeded``; ``_residues_that_can_grant`` asks
    starred rows only -- ``assert 0 == (1000 + 8)``."""
    text = (FIXTURES / 'confluence.fga').read_text()
    with Session(engine) as s:
        _seed_source(s, 'deep', text, frozenset(), list(_deep_confluence()))
        t369._build(s, 'deep', 'ix', sets=False)
        side, _ = open_graph_index(s, 'ix', create_store_row=False)
        g0, org = ('member', 'group', 'g0'), ('member', 'organization', _ORG)
        counts = []
        for page in ('DEEP1', 'DEEP10', f'DEEP{DEPTH - 1}', 'DENSE5'):
            answer, n = _statements(engine, lambda p=page: side.check(*g0, 'can_view', 'page', p))
            assert answer is True, page
            counts.append(n)
            # page#can_view cannot move for organization#member either (a cross shape)
            assert side.check(*org, 'can_view', 'page', page) is False, page
        assert len(set(counts)) == 1 and counts[0] <= 4, counts
        for page in (f'DEEP{DEPTH - 1}', 'DENSE5'):
            res = side.lookup_reverse('can_view', 'page', page)
            keys = _keys(side, res.node_ids, res.implicit_keys)
            assert ('group', 'g0', 'member') in keys
            assert ('organization', _ORG, 'member') not in keys
        res, n = _statements(engine, lambda: side.lookup(*g0))
        keys = _keys(side, res.node_ids, res.implicit_keys)
        assert sum(k[2] == 'can_view' and k[0] == 'page' for k in keys) == DEPTH + DENSE
        assert n <= 20, n


def test_statements_do_not_grow_with_the_answer(engine):
    """A group's lookup, filtered and whole, and "who can see" take the same statements for 20
    and 200 objects in the answer (before TK-356: a ``check`` per derived object).

    Sabotage (2026-12-27): ``_moved`` returns True -- ``[(48, 47, 48, 30), (408, 407, 408,
    211)]``."""
    counts = []
    for i, objects in enumerate((20, 200)):
        schema = _text(_type('group', member='[user]'),
                       _type('doc', blocked='[group#member]',
                             view='[group#member] but not blocked'))
        with Session(engine) as s:
            tuples = [T('member', 'group', 'g', 'view', 'doc', f'd{n}') for n in range(objects)]
            _seed_source(s, f'src{i}', schema, frozenset(), tuples)
            t369._build(s, f'src{i}', f'ix{i}', sets=False)
            side, _ = open_graph_index(s, f'ix{i}', create_store_row=False)
            me = ('member', 'group', 'g')
            res, whole = _statements(engine, lambda: side.lookup(*me))  # noqa: B023
            assert len(res.node_ids) + len(res.implicit_keys) == objects + 1
            some, kind = _statements(engine, lambda: side._lookup_filtered(*me, 'doc', 'view'))  # noqa: B023
            assert len(some.node_ids) == objects
            bitmap, bits = _statements(engine, lambda: side.lookup_bitmap(  # noqa: B023
                *me, object_type='doc', relation='view'))  # noqa: B023
            assert len(bitmap.bitmap()) == objects
            _res, reverse = _statements(engine, lambda: side.lookup_reverse('view', 'doc', 'd1'))  # noqa: B023
            counts.append((whole, kind, bits, reverse))
    assert counts[0] == counts[1], counts
    assert max(counts[0]) <= 12, counts


def test_a_moved_key_is_evaluated_and_reads_the_closure_once(engine):
    """A cross shape's lookup checks every object of a moved relation, but reads who the group's
    node reaches once.

    Sabotage (2026-12-27): ``_keep_reach`` does nothing -- red, ``assert not [...]``, 40 probes."""
    with Session(engine) as s:
        tuples = [NESTED, T('member', 'group', '1', 'viewer', 'doc', 'd0'),
                  *(T('member', 'group', '2', 'viewer', 'doc', f'd{n}') for n in range(40))]
        _seed_source(s, 'src', CASES['A-wrong-ALLOW'][0], frozenset(), tuples)
        t369._build(s, 'src', 'ix', sets=False)
        side, _ = open_graph_index(s, 'ix', create_store_row=False)
        me = ('member', 'group', '1')
        assert side._moved_anywhere(me[0], me[1], 'doc', 'viewer')
        heard: list = []

        def note(_c, _cur, sql, *_rest):
            if 'zanzibar_edge_v2' in sql and 'LIMIT' in sql:       # a probe of one check
                heard.append(sql)
        event.listen(engine, 'before_cursor_execute', note)
        try:
            res = side._lookup_filtered(*me, 'doc', 'viewer')
        finally:
            event.remove(engine, 'before_cursor_execute', note)
        assert len(res.node_ids) == 40
        assert not heard, len(heard)


def test_a_recursive_cross_shape_is_loud_when_too_deep(engine):
    """Where a MOVED key recurses through data (no shipped schema) the read still recurses.
    It must answer or raise, never answer wrong. TK-384 removes the recursion.

    Sabotage (2026-12-27): ``_derived_read_eval`` turns ``RecursionError`` into False --
    ``Failed: DID NOT RAISE RecursionError``."""
    text = _text(_type('group', banned='[user]',
                       member='[user, group#any] but not banned', any='member'))
    with Session(engine) as s:
        tuples = [T('any', 'group', str(i), 'member', 'group', str(i + 1)) for i in range(1, 400)]
        _seed_source(s, 'src', text, frozenset(), tuples)
        t369._build(s, 'src', 'ix', sets=False)
        side, _ = open_graph_index(s, 'ix', create_store_row=False)
        assert side.check('member', 'group', '1', 'member', 'group', '40') is True
        with pytest.raises(RecursionError):
            side.check('member', 'group', '1', 'member', 'group', '400')


# --------------------------------------------------------------------------- #
# Who a listing has to decide
# --------------------------------------------------------------------------- #

_G = _type('g', admin='[user]', member='[user] or admin')
_DOC = {'banned': '[user]', 'view': '[g#member] but not banned'}
_HELD = T('member', 'g', '1', 'view', 'doc', '1')
#: One world per way the walk finds a userset the stored answer lacks: in each, the ghost
#: ``g:1#admin`` is a member of ``g:1#member`` by the self-relation alone.
WALK = {
    'an edge': (_text(_G, _type('doc', **_DOC)), frozenset(), [_HELD]),
    'another relation of the object': (
        _text(_G, _type('doc', **_DOC, too='view')), frozenset(), [_HELD]),
    'a stored userset': (
        _text(_G, _type('doc', **_DOC, seen='[doc#view] but not banned')), frozenset(),
        [_HELD, T('view', 'doc', '1', 'seen', 'doc', '2')]),
    'a parent with the rule': (
        _text(_G, _type('doc', **_DOC, parent='[doc]', down='view from parent')), frozenset(),
        [_HELD, T('...', 'doc', '1', 'parent', 'doc', '2')]),
    'a parent without it': (
        _text(_G, _type('folder', view='[g#member]'),
              _type('doc', **_DOC, parent='[doc, folder]', down='view from parent')),
        frozenset(),
        [T('member', 'g', '1', 'view', 'folder', '1'), T('...', 'folder', '1', 'parent', 'doc', '2')]),
    'the second of two parents': (
        _text(_G, _type('folder', view='[g#member]'),
              _type('doc', **_DOC, parent='[doc, folder]', down='view from parent')),
        frozenset(),
        [T('member', 'g', '1', 'view', 'folder', '1'), T('member', 'g', '2', 'view', 'folder', '2'),
         T('...', 'folder', '1', 'parent', 'doc', '2'), T('...', 'folder', '2', 'parent', 'doc', '2')]),
    'a grant to every group': (
        _text(_type('g', admin='[user]', member='[user] or admin', other='[user]'),
              _type('doc', banned='[user]', view='[g:*#member] but not banned')),
        frozenset(),
        [T('member', 'g', '*', 'view', 'doc', '1'), T('...', 'user', 'u', 'other', 'g', '2')]),
}

#: A stored exclusion that the check takes back: ``g:g#member`` is blocked by the stored grant
#: on ``blk`` and not by the plan, which reads the self-relation under ``blk``.
WALK['an exclusion taken back'] = (
    _text(_type('g', member='[user]', blk='[user, g#member] but not member',
                view='[g:*#member] but not blk')),
    frozenset(),
    [T('member', 'g', '*', 'view', 'g', 'g'), T('member', 'g', 'g', 'blk', 'g', 'g')])


@FORMS
@pytest.mark.parametrize('case', sorted(WALK))
def test_a_listing_names_every_userset_it_must(engine, case, form):
    """Sabotage (2026-12-27), ``wildcard.py``, SQLite, one at a time, then restored:

    * ``_usersets_to_decide`` takes nothing from the walk -- all red,
      ``('reverse', ('admin', 'g', '2'), ('view', 'doc', '1'), True)``
    * the walk drops its plain operands -- 10 red (all but the computed, userset and TTU
      walks alone); drops ``derived-computed`` -- ``another relation of the object``; the
      stored userset of a ``derived-userset`` -- ``a stored userset``; the parent's walk --
      ``a parent with the rule``; the parent's plain relation -- ``a parent without it``
    * ``_self_reverse_extra`` gets no wildcard markers -- ``a grant to every group``,
      ``('reverse', ('admin', 'g', '2'), ('view', 'doc', '1'), True)``
    * ``_self_reverse_derived`` leaves an allowed userset among the excluded -- ``an
      exclusion taken back``"""
    with Session(engine) as s:
        w = t369.World(s, WALK[case])
        side = getattr(w, form)
        side.idx.sets_form = form == 'sets'
        seen: Counter = Counter()
        _compare_reads(w, side, _usersets(w), seen)
        assert seen['reverse'], seen


def _own_cycle(store: Store, chain: int):
    """A page chain ``chain`` long, and a separate cycle of 4 pages one of which is open to
    the people of page ``p0``'s ``v2``: the shape ``page#view`` moves on other pages."""
    for i in range(chain - 1):
        store.add_tuple(*T('...', 'page', f'p{i}', 'parent', 'page', f'p{i + 1}'))
    for i in range(4):
        store.add_tuple(*T('...', 'page', f'c{i}', 'parent', 'page', f'c{(i + 1) % 4}'))
    store.add_tuple(*T('v2', 'page', 'p0', 'view', 'page', 'c0'))


def test_a_listing_decides_what_the_object_reads_not_the_store(engine, monkeypatch):
    """A moved shape lists by ``check``; the usersets checked are those the object's operands
    are reached by, so a store seven times the size costs the same.

    Sabotage (2026-12-27): ``_usersets_to_decide`` takes every entity of a far type --
    ``assert (12, 36) == (64, 36)`` (checks, statements at 8 and at 60 pages)."""
    from zanzibar.graphindex.wildcard import WildcardIndex
    text = _text(_type('page', parent='[page]', blocked='[user]', v2='view',
                       view='([user, page#v2] or view from parent) but not blocked'))
    cost = {}
    with Session(engine) as s:
        for chain in (8, 60):
            store = Store(s, f'c{chain}', schema=text)
            _own_cycle(store, chain)
            s.commit()
            assert store.widx.schema_info.userset_moves.moved(
                'page', 'view', 'page', 'view', own_object=False)
            asked, real = [], WildcardIndex.check

            def noted(self, *a, _asked=asked, _real=real):
                _asked.append(a)
                return _real(self, *a)
            with monkeypatch.context() as patch:
                patch.setattr(WildcardIndex, 'check', noted)
                got, statements = _statements(
                    engine, lambda side=store.widx: side.lookup_reverse('view', 'page', 'c2'))
            names = {(n.name, n.predicate)
                     for n in store.widx.idx._load_nodes(got.node_ids).values()}
            names |= {(n, p) for _t, n, p in got.implicit_keys}
            assert {('p0', 'v2'), ('p0', 'view'), ('c2', 'view')} <= names, names
            assert ('p5', 'v2') not in names, names
            cost[chain] = (len(asked), statements)
    assert cost[8] == cost[60], cost
    assert cost[8][0] <= 24, cost


def test_a_groups_names_are_refused_when_a_node_vanished(engine, monkeypatch):
    """A userset's object names are read after its ids: an id that has no node by then is a
    write in between, and the answer is refused, not returned short.

    Sabotage (2026-12-27): ``wildcard.py::_forward_names`` ignores ``gone`` -- red,
    ``Failed: DID NOT RAISE StaleLookupIds``."""
    from zanzibar.setengine.engine import StaleLookupIds
    from zanzibar.graphindex.wildcard import WildcardIndex
    with Session(engine) as s:
        store = Store(s, 'gone', schema=CASES['A-wrong-ALLOW'][0])
        me = ('member', 'group', '1')
        store.add_tuple(*me, 'viewer', 'doc', '1')
        s.commit()
        assert store.widx._reads_self_relation(*me)
        real = WildcardIndex._lookup_filtered

        def stale(self, *args):
            res = real(self, *args)
            res.node_ids.add(10 ** 9)                    # no node has this id
            return res
        assert store.widx._forward_names(*me, 'doc', 'viewer')[0] == {'1'}
        monkeypatch.setattr(WildcardIndex, '_lookup_filtered', stale)
        with pytest.raises(StaleLookupIds):
            store.widx._forward_names(*me, 'doc', 'viewer')
