"""Random small schemas and tuple worlds, and the oracle with the self rule switched off."""
import random
import sys
import types
from pathlib import Path

from tests import oracle as O
from zanzibar.schema import syntax as sx
from zanzibar.schema.parser import parse_schema_ast
from shapes import walk

ROOT = Path(__file__).resolve().parents[3]


def _nonreflexive_oracle():
    src = (ROOT / 'tests' / 'oracle.py').read_text()
    rule = "result = ((subject[2] != '...' and subject[1] != '*' and subject == key)\n                      or sat_expr"
    assert src.count(rule) == 1, 'the self rule moved'
    mod = types.ModuleType('oracle_noself')
    sys.modules[mod.__name__] = mod
    exec(compile(src.replace(rule, "result = (False\n                      or sat_expr"), 'oracle_noself', 'exec'),
         mod.__dict__)
    return mod


NOSELF = _nonreflexive_oracle()


def random_schema(r: random.Random) -> str:
    """types user, group, box, doc; box/doc have a parent link; operators of every kind."""
    lines = ['model', '  schema 1.1', 'type user', 'type group', '  relations']
    g = ['member']
    lines.append('    define member: [user, group#member]')
    for name in ('lead', 'admin')[:r.randint(0, 2)]:
        a = r.choice(g)
        lines.append('    define %s: %s' % (name, r.choice(
            [a, f'{a} or [user]', f'[user] or {a}', f'{a} but not [user]', f'[user, group#member] and {a}'])))
        g.append(name)
    usersets = [f'group#{x}' for x in g]
    for t, parent in (('box', 'box'), ('doc', 'box')):
        lines += [f'type {t}', '  relations', f'    define parent: [{parent}]']
        rels = []
        for i in range(r.randint(2, 4)):
            name = f'r{i}'
            extra = [u for u in usersets if r.random() < 0.3]
            if t == 'doc' or i:
                extra += [f'{parent}#r{j}' for j in range(2) if r.random() < 0.15 and (t == 'doc' or j < i)]
            direct = '[' + ', '.join(['user'] + (['user:*'] if r.random() < 0.2 else []) + extra) + ']'
            atoms = [direct]
            atoms += rels
            if parent == 'box' and (t == 'doc' or i > 0):
                atoms += ['r0 from parent', 'r1 from parent']
            a, b = r.choice(atoms), r.choice(atoms)
            expr = r.choice([a, f'{a} or {b}', f'{a} or {b}', f'{a} and {b}', f'{a} but not {b}'])
            if a == b:
                expr = a
            if expr.count('[') > 1:
                expr = a
            lines.append(f'    define {name}: {expr}')
            rels.append(name)
    return '\n'.join(lines) + '\n'


def schema_ok(text: str) -> bool:
    try:
        parse_schema_ast(text)
        O.parse_schema_ast(text)
        return True
    except Exception:
        return False


def declared_types(ast):
    out = {t for t, _ in ast}
    for e in ast.values():
        for n in walk(e):
            if isinstance(n, sx.Direct):
                out |= {x.type for x in n.restrictions}
    return out


def slots(ast):
    """(subject_type, predicate, star, relation, object_type) every writable tuple shape."""
    out = []
    for (t, rel), e in ast.items():
        for n in walk(e):
            if isinstance(n, sx.Direct):
                for x in n.restrictions:
                    pred = '...' if x.predicate in (Ellipsis, None) else x.predicate
                    out.append((x.type, pred, bool(x.wildcard), rel, t))
    return sorted(set(out))


def random_tuple(r, sl, names):
    st, pred, star, rel, ot = r.choice(sl)
    sn = '*' if star else r.choice(names)
    return (pred, st, sn, rel, ot, r.choice(names))


def userset_queries(ast, names):
    """Every concrete userset of a declared relation x every (relation, object)."""
    for (st, p) in sorted(ast):
        for sn in names:
            for (ot, rel) in sorted(ast):
                for on in names:
                    yield (p, st, sn, rel, ot, on)
