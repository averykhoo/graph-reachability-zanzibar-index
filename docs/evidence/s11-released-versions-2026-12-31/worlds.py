"""The stores of the S11 run: schema, the tuples a write may add or remove, and the query grid.

Pure data and pure functions, imported by ``worker.py`` (under any release) and ``run.py``.
The oracle module and the Jira / Confluence files are read from the checkout given by path.
"""
import importlib.util
import sys
from pathlib import Path


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


HEAD = 'model\n  schema 1.1\n'

PLAIN = HEAD + '''type user
type group
  relations
    define member: [user]
type doc
  relations
    define owner: [user]
    define editor: [user, group#member]
    define viewer: [user, group#member] or editor or owner
'''

NESTED = HEAD + '''type user
type group
  relations
    define member: [user, group#member]
type folder
  relations
    define parent: [folder]
    define viewer: [user, group#member] or viewer from parent
type doc
  relations
    define parent: [folder]
    define editor: [user, group#member]
    define viewer: [user] or editor or viewer from parent
'''

BOOLEAN = HEAD + '''type user
type group
  relations
    define member: [user, group#member]
type folder
  relations
    define viewer: [user, user:*, group#member]
type doc
  relations
    define parent: [folder]
    define editor: [user, group#member]
    define blocked: [user, group#member]
    define viewer: [user, user:*, group#member] or viewer from parent
    define can_view: viewer but not blocked
    define can_edit: editor and can_view
'''

WILDCARDS = HEAD + '''type user
type employee
type group
  relations
    define member: [user, employee]
type folder
  relations
    define viewer: [user, user:*, employee:*, group#member, group:*#member]
type doc
  relations
    define parent: [folder]
    define banned: [user, user:*, group#member]
    define public: [user:*]
    define viewer: [user, group:*#member] or viewer from parent or public
    define can_view: viewer but not banned
'''

# Confluence-shaped, written so that 0.1.3 accepts it: the recursion is on a plain relation and
# the operators sit on top of it (0.1.3 refuses tests/fga_schemas/confluence.fga).
CONFLUENCE_SHAPED = HEAD + '''type user
type group
  relations
    define member: [user, group#member]
type space
  relations
    define perm_view: [user, group#member]
    define perm_edit: [user, group#member]
    define admin: [user, group#member]
type page
  relations
    define space: [space]
    define parent: [page]
    define view_open: [user:*]
    define restricted_viewer: [user, group#member]
    define reach_view: perm_view from space or reach_view from parent
    define view_ok: view_open or restricted_viewer
    define can_view: (reach_view and view_ok) or admin from space
    define can_edit: can_view and perm_edit from space
'''


def _u(n):
    return [f'user:u{i}' for i in range(n)]


def _nested_groups(n, users, prefix='group:g'):
    out = []
    for i in range(n):
        out += [(u, 'member', f'{prefix}{i}') for u in users]
        out += [(f'{prefix}{j}#member', 'member', f'{prefix}{i}') for j in range(i + 1, n)]
    return out


def _plain():
    users, groups, docs = _u(5), [f'group:g{i}' for i in range(3)], [f'doc:d{i}' for i in range(5)]
    out = [(u, 'member', g) for g in groups for u in users]
    for d in docs:
        out += [(u, 'owner', d) for u in users[:2]]
        out += [(s, r, d) for r in ('editor', 'viewer') for s in users + [g + '#member' for g in groups]]
    return out


def _nested():
    users = _u(5)
    out = _nested_groups(4, users)
    folders = [f'folder:f{i}' for i in range(4)]
    for i, f in enumerate(folders):
        out += [(p, 'parent', f) for p in folders[:i]]
        out += [(s, 'viewer', f) for s in users[:3] + ['group:g0#member', 'group:g2#member']]
    for d in (f'doc:d{i}' for i in range(4)):
        out += [(f, 'parent', d) for f in folders]
        out += [(s, 'editor', d) for s in users + ['group:g1#member']]
        out += [(s, 'viewer', d) for s in users]
    return out


def _boolean():
    users, groups = _u(5), [f'group:g{i}' for i in range(3)]
    out = _nested_groups(3, users)
    folders = ['folder:f0', 'folder:f1']
    for f in folders:
        out += [(s, 'viewer', f) for s in users + ['user:*', 'group:g0#member', 'group:g1#member']]
    for d in (f'doc:d{i}' for i in range(4)):
        out += [(f, 'parent', d) for f in folders]
        for r in ('editor', 'blocked'):
            out += [(s, r, d) for s in users + [g + '#member' for g in groups]]
        out += [(s, 'viewer', d) for s in users + ['user:*', 'group:g0#member']]
    return out


def _wildcards():
    users, emps = _u(4), ['employee:e0', 'employee:e1']
    groups = [f'group:g{i}' for i in range(3)]
    out = [(s, 'member', g) for g in groups for s in users + emps]
    folders = ['folder:f0', 'folder:f1']
    for f in folders:
        out += [(s, 'viewer', f) for s in users + ['user:*', 'employee:*', 'group:*#member']
                + [g + '#member' for g in groups]]
    for d in (f'doc:d{i}' for i in range(3)):
        out += [(f, 'parent', d) for f in folders]
        out += [(s, 'banned', d) for s in users + ['user:*', 'group:g0#member']]
        out += [('user:*', 'public', d)]
        out += [(s, 'viewer', d) for s in users + ['group:*#member']]
    # object wildcard (the shape ('folder', 'viewer') is enabled for this store)
    out += [(s, 'viewer', 'folder:*') for s in ('user:u0', 'user:u1', 'group:g1#member')]
    return out


def _confluence_shaped():
    users = _u(5)
    out = _nested_groups(3, users)
    spaces = ['space:s0', 'space:s1']
    for s in spaces:
        out += [(x, r, s) for r in ('perm_view', 'perm_edit')
                for x in users + ['group:g0#member', 'group:g1#member']]
        out += [(x, 'admin', s) for x in users[:2]]
    pages = [f'page:p{i}' for i in range(5)]
    for i, p in enumerate(pages):
        out += [(s, 'space', p) for s in spaces]
        out += [(q, 'parent', p) for q in pages[:i]]
        out += [('user:*', 'view_open', p)]
        out += [(x, 'restricted_viewer', p) for x in users[:3] + ['group:g2#member']]
    return out


def _as_strings(world):
    """(predicate, type, name, relation, type, name) rows as (user, relation, object)."""
    return [(f'{st}:{sn}' + ('' if sp == '...' else f'#{sp}'), rel, f'{ot}:{on}')
            for sp, st, sn, rel, ot, on in world]


def split(s):
    head, _, pred = s.partition('#')
    t, _, n = head.partition(':')
    return pred or '...', t, n


class World:
    def __init__(self, name, schema, universe, shapes=frozenset(), initial=0.55):
        self.name, self.schema, self.universe = name, schema, list(dict.fromkeys(universe))
        self.shapes = frozenset(shapes)
        self.initial = initial        # fraction of the universe a new store starts with

    def grid(self, oracle):
        """(subjects, objects): every declared relation on every name, plus one unknown name
        of each type; subjects are every bare name, the '*' and userset forms in use."""
        ast = oracle.parse_schema_ast(self.schema)
        names, subjects = {}, set()
        for s, _r, o in self.universe:
            sp, st, sn = split(s)
            _p, ot, on = split(o)
            names.setdefault(st, set()), names.setdefault(ot, set())
            if sn != '*':
                names[st].add(sn)
            if on != '*':
                names[ot].add(on)
            subjects.add((sp, st, sn))
        for t, ns in names.items():
            ns.add('ghost')
        bare_types = {st for sp, st, _n in subjects if sp == '...'}
        userset_shapes = {(st, sp) for sp, st, _n in subjects if sp != '...'}
        subjects |= {('...', t, n) for t in bare_types for n in names[t]}
        subjects |= {(p, t, n) for t, p in userset_shapes for n in names[t]}
        objects = [(t, n, r) for (t, r) in sorted(ast) for n in sorted(names.get(t, ()))]
        return sorted(subjects), objects


def load(repo: str):
    """(oracle module, {store id: World}) for a checkout."""
    root = Path(repo)
    oracle = _load('s11_oracle', root / 'tests' / 'oracle.py')
    atl = _load('s11_atlassian_worlds', root / 'tests' / 'atlassian_worlds.py')
    fga = root / 'tests' / 'fga_schemas'
    worlds = [
        World('plain', PLAIN, _plain()),
        World('nested', NESTED, _nested()),
        World('boolean', BOOLEAN, _boolean()),
        World('wildcards', WILDCARDS, _wildcards(), shapes={('folder', 'viewer')}, initial=0.4),
        World('jira', (fga / 'jira.fga').read_text(), _as_strings(atl.JIRA_WORLD), initial=0.85),
        World('confluence-shaped', CONFLUENCE_SHAPED, _confluence_shaped()),
        # 0.1.4 only: 0.1.3 refuses this schema (recursion through `and`).
        World('confluence', (fga / 'confluence.fga').read_text(),
              _as_strings(atl.CONFLUENCE_WORLD), initial=0.85),
    ]
    out = {w.name: w for w in worlds}
    # Stores first made after the upgrade ('late-new') and after going back ('late-old').
    out['late-new'], out['late-old'] = out['plain'], out['boolean']
    return oracle, out
