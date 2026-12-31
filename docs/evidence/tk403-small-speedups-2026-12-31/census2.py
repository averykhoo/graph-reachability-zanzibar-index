"""census2.py run.py ...: of the keys ``blocks._read`` asks ``find`` for, which are only operands
(their id is all that is used), which are keys being decided, and how many of each are changed."""
import atexit, runpy, sys
from zanzibar.graphindex import overlay, blocks
from zanzibar.graphindex.core import persisted_id
seen = {'operand': set(), 'own': set(), 'other': set()}
written = set()
_o = blocks._Object.__init__
own, ops = set(), set()
def init(self, k, leaves):
    _o(self, k, leaves)
    own.add((k[1], k[0], k[2], ''))
    for o in leaves.values():
        ops.update((x[1], x[0], x[2], '') for x in o.keys)
blocks._Object.__init__ = init
_f = overlay.Overlay.find
def find(self, keys):
    out = _f(self, keys)
    if sys._getframe(1).f_code.co_name == '_read':
        for k, n in out.items():
            seen['own' if k in own else 'operand' if k in ops else 'other'].add(persisted_id(n))
    return out
overlay.Overlay.find = find
_s = overlay.Overlay.set_node
def set_node(self, node, count=0, implicit=None):
    written.add(persisted_id(node)); _s(self, node, count, implicit)
overlay.Overlay.set_node = set_node
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name='__main__')
o, p = seen['own'], seen['operand'] - seen['own']
print(f'own {len(o)} (written {len(o & written)}); operand only {len(p)} (written {len(p & written)}); other {len(seen["other"] - o - p)}')
