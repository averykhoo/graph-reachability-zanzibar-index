"""commits in every attempt: 1 and 2 are hit by a pair and its undo, the third by X then Y at statement j. third.py [dsn]"""
import sys, os; sys.path.insert(0, os.path.dirname(__file__))
from gen import *; import gen2
from strike_mk import mk
e = mk(sys.argv[1] if len(sys.argv) > 1 else None); w = make(2, e, 't')[1]
T='''type user
type group
  relations
    define member: [user]
type folder
  relations
    define rd: [user, group#member]
type doc
  relations
    define parent: [folder]
    define bl: [user, group#member]
    define rd: [user, group#member]
    define view: (rd or rd from parent) but not bl
'''
import gen
for t, r in dict(RELS).items(): pass
w = W(e, T, frozenset(), 'third'); o = w.twin()
base = [('...','folder','x','parent','doc','p'), ('member','group','g','rd','doc','p'), ('member','group','h','rd','folder','x')]
w.run([('add', t) for t in base]); o.stored = set(w.stored)
X, Y = ('member','group','i','bl','doc','p'), ('member','group','i','rd','doc','p')     # blocked FIRST, then granted: i never has view
on = [None]; event.listen(e, 'before_cursor_execute', lambda *a: on[0] and on[0]())
for attempts_hit in (0, 1, 2):
    bad = []; n3 = None
    for j in range(1, 80):
        n = [0]; busy = [0]; pos = [0]
        def f():
            if busy[0]: return
            n[0] += 1
            if n[0] in marks:
                busy[0] = 1
                for op, x in marks[n[0]]: assert o.run([(op, x)]) is None
                busy[0] = 0
        undo = [('add', X), ('add', Y), ('remove', Y), ('remove', X)]
        # length of one attempt
        c = [0]; on[0] = lambda: c.__setitem__(0, c[0]+1); raw_ask(w, ('r','view','doc','p')); on[0] = None; w.session.rollback(); L = c[0]
        marks = {1 + L*i + 2: undo for i in range(attempts_hit)}; marks[L*attempts_hit + j] = [('add', X), ('add', Y)]
        # also keep X busy: the last attempt of the shipped code reads without a position
        on[0] = f; r = raw_ask(w, ('r','view','doc','p')); on[0] = None
        ids = {x.id: (x.type, x.name, x.predicate) for x in o.session.exec(select(Node)).all()}; o.session.rollback(); w.session.rollback()
        g = render(w, r, ids)
        if ('group','i','member') in g[0]: bad.append(j)
        hit = Y in o.stored
        if hit: o.run([('remove', Y)]); o.run([('remove', X)])
        w.stored = set(o.stored)
        if not hit: break
    print('attempts hit before the last strike:', attempts_hit, 'one attempt =', L, 'statements; strikes', j - 1, 'STALE ALLOW at', bad)
e.dispose(); hasattr(e, '_p') and os.unlink(e._p)
