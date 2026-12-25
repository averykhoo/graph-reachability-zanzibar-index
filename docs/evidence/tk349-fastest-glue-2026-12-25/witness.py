"""witness.py: small worlds that each need one rule of the prototype, run with the rule and without it.  One line a case: the stale ALLOWs and wrong
denies against the oracle, or the exception.  SEAM_SAB is set here; every line must say GREEN, and RED under its sabotage."""
import os, sys, warnings
from pathlib import Path
warnings.simplefilter('ignore'); HERE = Path(__file__).resolve().parent; sys.path[:0] = [str(HERE), os.getcwd()]
import seam, glue; glue.install()
from tests import cascade_world as W
b = W.bare; up = lambda a, c: ('...', 'page', a, 'parent', 'page', c)
HEAD = 'model\n  schema 1.1\ntype user\ntype group\n  relations\n    define member: [user, group#member]\ntype page\n  relations\n    define parent: [page]\n    define entry: [user, user:*, group#member]\n    define blocked: [user]\n    define ok: [user]\n'
TREE = HEAD + '    define view: (entry or view from parent) but not blocked\n'
BOTH = HEAD + '    define view: (entry or view from parent) and ok\n    define final: view but not blocked\n'
oks = [b(u, 'ok', f'page:{p}') for u in 'ab' for p in ('p0', 'p1', 'p2')]
KIN = HEAD + '    define view: entry but not blocked\n    define final: view from parent but not hidden\n    define hidden: [user]\n'
fan = [up('p0', 'p1'), up('p0', 'p2'), up('p0', 'p3')]
KID = HEAD + '    define view: entry but not blocked\n    define final: view and ok\n'
chain = [up('p0', 'p1'), up('p1', 'p2'), up('p2', 'p3')]
CASES = {
    'a person leaves a two page cycle': (BOTH, [up('p0', 'p1'), up('p1', 'p0'), *oks, b('a', 'entry', 'page:p0'), b('b', 'entry', 'page:p1')], [[('remove', b('a', 'entry', 'page:p0'))]], ['noclear', 'nocycle']),
    'a page is its own parent': (BOTH, [up('p0', 'p0'), *oks, b('a', 'entry', 'page:p0'), b('b', 'entry', 'page:p0')], [[('remove', b('a', 'entry', 'page:p0'))]], ['noclear', 'nocycle']),
    'a cycle below a tree': (BOTH, [up('p0', 'p1'), up('p1', 'p2'), up('p2', 'p1'), *oks, b('a', 'entry', 'page:p0'), b('b', 'entry', 'page:p0')], [[('remove', b('a', 'entry', 'page:p0'))]], ['noclear', 'nocycle', 'nodirty']),
    'two people leave a tree': (TREE, [*chain, b('a', 'entry', 'page:p0'), b('b', 'entry', 'page:p0')], [[('remove', b('a', 'entry', 'page:p0')), ('remove', b('b', 'entry', 'page:p0'))]], ['nodirty', 'onename']),
    'a star with exceptions in a tree': (TREE, [*chain, b('*', 'entry', 'page:p0'), b('a', 'entry', 'page:p2')], [[('add', b('a', 'blocked', 'page:p0'))], [('add', b('b', 'blocked', 'page:p1')), ('add', b('c', 'blocked', 'page:p1'))], [('remove', b('a', 'blocked', 'page:p0'))]], ['nodirty', 'onename']),
    'a page moves, two keys of one path wait at once': (TREE, [up('p0', 'p1'), up('p1', 'p2'), up('p2', 'p3'), b('a', 'entry', 'page:p0'), b('b', 'entry', 'page:p1')], [[('remove', b('a', 'entry', 'page:p0')), ('add', b('a', 'blocked', 'page:p3')), ('add', b('c', 'entry', 'page:p1'))]], ['send_new', 'send_dead']),
    'a membership and its group leave in one write': (TREE, [('member', 'group', 'g', 'entry', 'page', 'p0'), up('p0', 'p1'), b('a', 'member', 'group:g'), b('b', 'member', 'group:g')], [[('remove', b('a', 'member', 'group:g')), ('remove', ('member', 'group', 'g', 'entry', 'page', 'p0'))]], ['row_stale', 'send_dead']),
    'one person is excepted from a star that three pages read': (KIN, [*fan, b('*', 'entry', 'page:p0')], [[('add', b('a', 'blocked', 'page:p0'))]], ['negignored']),
    'three people are excepted from a star that one page reads': (KIN, [fan[0], b('*', 'entry', 'page:p0')], [[('add', b(u, 'blocked', 'page:p0')) for u in 'abc']], ['negignored']),
    'one person loses three pages': (KIN, [*fan, b('a', 'entry', 'page:p0'), b('b', 'entry', 'page:p0')], [[('remove', b('a', 'entry', 'page:p0'))]], ['losssign', 'row_stale']),
    'one person gains three pages': (KIN, [*fan, b('b', 'entry', 'page:p0')], [[('add', b('a', 'entry', 'page:p0'))]], ['side', 'send_new']),
    'a page with two parents': (KIN, [up('p0', 'p2'), up('p1', 'p2'), b('a', 'entry', 'page:p0'), b('a', 'entry', 'page:p1')], [[('remove', b('a', 'entry', 'page:p0'))], [('remove', b('a', 'entry', 'page:p1')), ('add', b('b', 'entry', 'page:p1'))]], ['oneparent']),
    'an operand nobody declared': (KID, [b('a', 'entry', 'page:p0'), b('b', 'entry', 'page:p0'), b('a', 'ok', 'page:p0')], [[('add', b('b', 'ok', 'page:p0'))]], ['undeclared', 'undeclared,blind', 'unread', 'unread,blind']),
}
def run(schema, first, steps, sab):
    seam.SAB.clear(); seam.SAB.update(sab); w = W.World(W._memory_engine(None), schema, paranoia='off'); out = []
    grid = [('...', 'user', u, r, 'page', f'p{i}') for u in ('a', 'b', 'c', 'x', '*') for r in (('view', 'final') if 'final' in schema else ('view',)) for i in range(4)]
    try:
        seam.SAB.clear()                                   # the world is built unbroken
        for ops in [[('add', t) for t in first], *steps]:
            glue.write(w.widx, w.proc, w.rs, ops); w.session.commit(); seam.SAB.update(sab)
            for o, t in ops: (w.stored.add if o == 'add' else w.stored.discard)(t)
        allow, deny = w.diffs(grid); out = f'{len(allow)} stale ALLOW, {len(deny)} wrong deny of {len(grid)}'; ok = not allow and not deny
    except Exception as e: out, ok = f'{type(e).__name__}: {str(e)[:70]}', False
    w.close(); return ('GREEN ' if ok else 'RED   ') + out
for name, (schema, first, steps, sabs) in CASES.items():
    print(f'{name}: {run(schema, first, steps, ())}')
    for s in sabs: print(f'    {s}: {run(schema, first, steps, s.split(','))}')
# the tables that say who hears of a change: one entry gone is refused at the next cascade, and without the refusal a change is not handed on
def table(sab):
    seam.SAB.clear(); seam.SAB.update(sab); w = W.World(W._memory_engine(None), KID, paranoia='off'); first = [b('a', 'entry', 'page:p0'), b('a', 'ok', 'page:p0')]
    try:
        glue.write(w.widx, w.proc, w.rs, [('add', t) for t in first]); w.session.commit(); w.stored.update(first); del w.proc.compiled.dependents['page', 'view']; glue.CHECKED.clear()
        glue.write(w.widx, w.proc, w.rs, [('remove', first[0])]); w.session.commit(); w.stored.discard(first[0]); allow, deny = w.diffs([('...', 'user', 'a', 'final', 'page', 'p0')]); return f'{len(allow)} stale ALLOW'
    except Exception as e: return f'{type(e).__name__}: {str(e)[:90]}'
    finally: w.close()
print(f'an entry of the change tables is missing: RED   {table(())}\n    notables: RED   {table(("notables",))}')
