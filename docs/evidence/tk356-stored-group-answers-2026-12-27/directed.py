"""Directed cases the random worlds seldom reach. Each line: the ops, then oracle and prototype."""
import sys

import correct as C
from tests import oracle as O

LOST = """model
  schema 1.1
type user
type group
  relations
    define member: [user]
    define q: [group#member]
    define r1: member but not q
type doc
  relations
    define parent: [group]
    define viewer: r1 from parent
"""
S = ('member', 'group', '1')
SELF_PARENT = """model
  schema 1.1
type user
type doc
  relations
    define parent: [doc]
    define blocked: [user]
    define editor: [user]
    define viewer: editor but not blocked
    define inherited: viewer from parent
"""

CASES = {
    # the object is its own parent: a key of the userset's own object that does NOT rewrite
    # to it is still read through the parent link, and must be stored
    'self-parent': (SELF_PARENT, [('add', ('...', 'doc', '1', 'parent', 'doc', '1'))],
                    ('editor', 'doc', '1', 'inherited', 'doc', '1')),
    # the userset's answer on its own object is True with nothing stored, then becomes False
    'lost-own-answer': (LOST, [('add', ('...', 'group', '1', 'parent', 'doc', '1')),
                              ('add', ('member', 'group', '1', 'q', 'group', '1'))],
                        (*S, 'viewer', 'doc', '1')),
}

if __name__ == '__main__':
    C.sabotage(sys.argv[1] if len(sys.argv) > 1 else None)
    bad = 0
    for name, (text, ops, q) in CASES.items():
        g, present = C.Graph(text), []
        for op, raw in ops:
            assert g.apply(raw, op), raw
            present.remove(raw) if op == 'remove' else present.append(raw)
            want = O.Oracle(text, [O.OracleTuple(*t) for t in present]).check(*q)
            got = g.widx.check(*q)
            bad += got != want
            print(name, op, raw, 'oracle', want, 'prototype', got)
    # stored state must go with the data: add everything, remove everything, nothing is left
    g = C.Graph(LOST)
    ops = [('...', 'group', '1', 'parent', 'doc', '1'), ('member', 'group', '1', 'q', 'group', '1')]
    for raw in ops:
        assert g.apply(raw, 'add')
    for raw in reversed(ops):
        assert g.apply(raw, 'remove')
    print('residues left after removing everything', len(g.residues()))
    print('wrong answers', bad)
