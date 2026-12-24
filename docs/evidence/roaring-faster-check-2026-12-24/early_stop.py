"""PROTOTYPE, not in the product: stop a check as soon as what was read decides it.

    PYTHONPATH=$PWD:$PWD/src python docs/evidence/roaring-faster-check-2026-12-24/early_stop.py DATABASE-URL QUESTIONS.json

After every step of the walk each key gets a lower and an upper bound of its answer; a key that was not read yet has
(False, True). ``but not`` crosses the bounds over, and a cycle is iterated from (False, False). Recursion through
``but not`` is refused at parse, so the true answer always lies between the two, and equal bounds are the answer.
"""
import json, random, statistics, sys, time

from sqlalchemy import create_engine, event
from sqlmodel import Session

from zanzibar.bitmapengine import objects
from zanzibar.store.bitmap import BitmapStore


class Bounds(objects._Truth):
    def own(self, key):
        return (super().own(key),) * 2

    def stored(self, shape, ordinals):
        return (super().stored(shape, ordinals),) * 2

    def star(self, shape):
        return (super().star(shape),) * 2

    def union(self, values):
        values = list(values)
        return any(v[0] for v in values), any(v[1] for v in values)

    def intersect(self, a, b):
        return a[0] and b[0], a[1] and b[1]

    def subtract(self, a, b):
        return a[0] and not b[1], a[1] and not b[0]


def bounds(cone, alg, root):
    read, cone.deps = cone.deps, dict(cone.deps)
    unread = {d for got in read.values() for d in got if d not in read}
    cone.deps.update(dict.fromkeys(unread, ()))
    real = cone._eval
    cone._eval = lambda expr, key, alg_, values: (
        (False, True) if key in unread else real(expr, key, alg_, values))
    try:
        return cone.evaluate(alg, [root])[root]
    finally:
        cone.deps = read
        del cone._eval


class Decided(Exception):
    pass


def patched(self, requests, shipped=objects.ObjectEvaluator.check_many):
    if len(requests) != 1:
        return shipped(self, requests)
    seen, ahead = {}, objects.Cone._ahead
    p, st, sn, _r, ot, on = requests[0]
    names = self.view.ordinals_of

    def ordinals_of(asked):
        got = names(asked)
        seen['alg'] = Bounds((st, p), got[(st, sn)]) if (st, sn) in got and (st, sn) != (ot, on) else None
        return got

    def step(cone, frontier):                       # called once after every step, before the next read
        alg = seen['alg']
        if alg is not None and frontier:
            root = seen.setdefault('root', next(iter(cone.deps)))
            low, high = bounds(cone, alg, root)
            if low == high:
                raise Decided(low)
        return ahead(cone, frontier)
    self.view.ordinals_of, objects.Cone._ahead = ordinals_of, step
    try:
        return shipped(self, requests)
    except Decided as got:
        return [got.args[0]]
    finally:
        objects.Cone._ahead = ahead
        del self.view.ordinals_of


def main(url, path):
    eng, shipped, sent = create_engine(url), objects.ObjectEvaluator.check_many, []
    store = BitmapStore(Session(eng), 'w')

    def ask(form, q):
        objects.ObjectEvaluator.check_many = form
        try:
            t0 = time.perf_counter()
            got = store.check(*q)
            return got, (time.perf_counter() - t0) * 1e3
        finally:
            objects.ObjectEvaluator.check_many = shipped

    def note(*_x):
        sent.append(1)
    forms = {'as built': shipped, 'early stop': patched}
    for kind, qs in json.load(open(path))['by'].items():
        ms, st = {}, {}
        for q in qs:
            for k in random.sample(list(forms), 2):
                event.listen(eng, 'before_cursor_execute', note)
                sent.clear()
                got, _ = ask(forms[k], q)
                event.remove(eng, 'before_cursor_execute', note)
                assert got == ask(shipped, q)[0], q
                st.setdefault((k, got), []).append(len(sent))
                for _ in range(5):
                    ms.setdefault((k, got), []).append(ask(forms[k], q)[1])
        print(kind, ' | '.join(f"{'allow' if a else 'deny'} ({len(st[k, a])}) {k}: {statistics.median(ms[k, a]):.2f} ms, "
                               f'{statistics.fmean(st[k, a]):.1f} st' for a in (True, False) for k in forms if (k, a) in st), flush=True)


if __name__ == '__main__':
    main(*sys.argv[1:])
