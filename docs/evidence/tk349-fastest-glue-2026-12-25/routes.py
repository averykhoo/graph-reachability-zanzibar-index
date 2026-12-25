"""The ways a caller can send one write, all legal, all to give the same rows.
write   ``glue.write``: edges and cascade are one call          public  each edge a call of its own, then ``run_cascade(watermark)``: what ``Store`` and the test worlds do
two     public, in two halves, each with its cascade, BOTH from the watermark taken before the first          outer   one open call round edges and cascade, the watermark taken before it
outer2  one open call round two halves with their cascades, the second watermark taken in the middle of it"""
import random
import glue
from seam import call, ov
from zanzibar.graphindex import outbox as OB
NAMES = ('write', 'public', 'two', 'outer', 'outer2')
def pick(asked, seed): return random.Random(f'route {seed}').choice(NAMES) if asked == 'mix' else asked
def send(w, ops, route):
    """No commit.  On a world whose index is ``_plain`` it is shipped code all through."""
    ops = list(ops); idx, wm = w.widx.idx, lambda: OB.outbox_watermark(w.session, w.store_id)
    if route == 'write' and not idx.__dict__.get('_plain'): return glue.write(w.widx, w.proc, w.rs, ops)
    def edges(part):
        for op, x in glue.triples(w.rs, part): (w.widx.add_tuple if op == 'add' else w.widx.remove_tuple)(*x)
    at = wm(); mid = len(ops) // 2 if route in ('two', 'outer2') else 0
    def go():
        nonlocal at
        for part in (ops[:mid], ops[mid:]) if mid else (ops,):
            if route == 'outer2': at = wm()
            edges(part); w.proc.run_cascade(at)
    if route.startswith('outer'):
        with call(idx): go()
    else: go()
