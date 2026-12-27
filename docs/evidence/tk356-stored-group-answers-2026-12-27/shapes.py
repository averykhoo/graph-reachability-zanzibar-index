"""TK-356 static analysis: which userset shapes can have an answer that the stored one misses.

``analyse(schema_text)`` -> per declared (T, p): UP (same-type relations that rewrite to p),
EXPORTED (those of UP that another object can read), and CROSS (the self rule can change a
derived answer on another object). Over-approximation: it never says "no" when data could
say "yes"."""
import sys
from zanzibar.schema import syntax as sx
from zanzibar.schema.parser import parse_schema_ast


def walk(e):
    yield e
    for c in getattr(e, 'children', ()) or ():
        yield from walk(c)
    for name in ('base', 'subtract'):
        c = getattr(e, name, None)
        if c is not None:
            yield from walk(c)


class Analysis:
    def __init__(self, ast):
        self.ast = ast
        self.ts_types = {}
        for (t, r), e in ast.items():
            self.ts_types[t, r] = {x.type for n in walk(e) if isinstance(n, sx.Direct)
                                   for x in n.restrictions}
        self.readers = {k: set() for k in ast}          # (t, r) -> keys that read it
        self.cross_readers = {k: set() for k in ast}    # ... from another object
        for (t, r), e in ast.items():
            for n in walk(e):
                if isinstance(n, sx.Computed):
                    self.readers.setdefault((t, n.relation), set()).add((t, r))
                elif isinstance(n, sx.TTU):
                    for pt in self.ts_types.get((t, n.tupleset_rel), ()):
                        self.readers.setdefault((pt, n.target_rel), set()).add((t, r))
                        self.cross_readers.setdefault((pt, n.target_rel), set()).add((t, r))
                elif isinstance(n, sx.Direct):
                    for x in n.restrictions:
                        if x.predicate not in ('...', Ellipsis, None):
                            self.readers.setdefault((x.type, x.predicate), set()).add((t, r))
                            self.cross_readers.setdefault((x.type, x.predicate), set()).add((t, r))
        self.tainted = set()
        for k, e in ast.items():
            if any(isinstance(n, (sx.Intersection, sx.Exclusion)) for n in walk(e)):
                self.tainted |= self.downstream(k)

    def downstream(self, k):
        seen, stack = {k}, [k]
        while stack:
            for r in self.readers.get(stack.pop(), ()):
                if r not in seen:
                    seen.add(r)
                    stack.append(r)
        return seen

    def up(self, t, p):
        """Relations of ``t`` that reach ``p`` through computed references, ``p`` excluded."""
        seen, stack = {p}, [p]
        while stack:
            r = stack.pop()
            for (t2, r2), e in self.ast.items():
                if t2 == t and r2 not in seen and any(
                        isinstance(n, sx.Computed) and n.relation == r for n in walk(e)):
                    seen.add(r2)
                    stack.append(r2)
        return seen - {p}

    def possible(self, shape):
        """Every (type, relation) a subject of ``shape`` could be a member of, on any data."""
        got = {shape}

        def ev(e, t):
            if isinstance(e, sx.Direct):
                return any(
                    x.predicate not in ('...', Ellipsis, None)
                    and ((x.type, x.predicate) == shape or (x.type, x.predicate) in got)
                    for x in e.restrictions)
            if isinstance(e, sx.Computed):
                return (t, e.relation) in got
            if isinstance(e, sx.TTU):
                return any((pt, e.target_rel) == shape or (pt, e.target_rel) in got
                           for pt in self.ts_types.get((t, self.cur_ts(e)), ()))
            if isinstance(e, sx.Union):
                return any([ev(c, t) for c in e.children])
            if isinstance(e, sx.Intersection):
                return all([ev(c, t) for c in e.children])
            return ev(e.base, t)
        changed = True
        while changed:
            changed = False
            for (t, r), e in self.ast.items():
                if (t, r) not in got and ev(e, t):
                    got.add((t, r))
                    changed = True
        return got

    @staticmethod
    def cur_ts(e):
        return e.tupleset_rel

    def changed(self, t, p):
        """Where the self rule of (t, p) can change an answer: ``(key -> True once the change
        arrived from another object)``. A change passes ``and`` only if the whole side can
        hold, and ``but not`` only if the base can."""
        shape = (t, p)
        poss = self.possible(shape)
        out = {(t, p): False}

        def holds(e, at):
            if isinstance(e, sx.Direct):
                return any((x.type, x.predicate) == shape or (x.type, x.predicate) in poss
                           or getattr(x, 'wildcard', False) and x.type == t and x.predicate == p
                           for x in e.restrictions if x.predicate not in ('...', Ellipsis, None))
            if isinstance(e, sx.Computed):
                return (at, e.relation) in poss
            if isinstance(e, sx.TTU):
                return any((pt, e.target_rel) == shape or (pt, e.target_rel) in poss
                           for pt in self.ts_types.get((at, e.tupleset_rel), ()))
            if isinstance(e, sx.Union):
                return any(holds(c, at) for c in e.children)
            if isinstance(e, sx.Intersection):
                return all(holds(c, at) for c in e.children)
            return holds(e.base, at)

        def moves(e, at):
            """None: cannot change. False: changes from this object. True: from another."""
            if isinstance(e, sx.Direct):
                got = [x for x in e.restrictions
                       if (x.type, x.predicate) in out and (x.type, x.predicate) != shape]
                return True if got else None
            if isinstance(e, sx.Computed):
                return out.get((at, e.relation))
            if isinstance(e, sx.TTU):
                got = [out[pt, e.target_rel] for pt in self.ts_types.get((at, e.tupleset_rel), ())
                       if (pt, e.target_rel) in out and (pt, e.target_rel) != shape]
                return True if got else None
            if isinstance(e, (sx.Union, sx.Intersection)):
                got = [m for c in e.children if (m := moves(c, at)) is not None]
                if not got or isinstance(e, sx.Intersection) and not holds(e, at):
                    return None
                return any(got)
            got = [m for c in (e.base, e.subtract) if (m := moves(c, at)) is not None]
            if not got or not holds(e.base, at):
                return None
            return any(got)

        again = True
        while again:
            again = False
            for key, e in self.ast.items():
                m = moves(e, key[0])
                if m is not None and (key not in out or m and not out[key]):
                    out[key] = bool(m) or out.get(key, False)
                    again = True
        return out

    def shape(self, t, p):
        up = self.up(t, p)
        exported = {r for r in up if self.cross_readers.get((t, r))}
        live = {k for k, crossed in self.changed(t, p).items() if crossed and k in self.tainted}
        return up, exported, live

    def cross_shapes(self):
        return {(t, p) for (t, p) in self.ast if self.shape(t, p)[2]}


def analyse(text):
    return Analysis(parse_schema_ast(text))


if __name__ == '__main__':
    for path in sys.argv[1:]:
        try:
            a = analyse(open(path).read())
        except Exception as e:                                        # not a DSL fixture
            print(path, 'skipped:', type(e).__name__)
            continue
        rows = {k: a.shape(*k) for k in a.ast}
        print(f'{path}: {len(a.ast)} shapes; UP non-empty {sum(bool(v[0]) for v in rows.values())}; '
              f'exported {sum(bool(v[1]) for v in rows.values())}; CROSS {sorted(a.cross_shapes())}')
        if 'jira' in path or 'confluence' in path:
            usersets = sorted({(x.type, x.predicate) for e in a.ast.values() for n in walk(e)
                               if isinstance(n, sx.Direct) for x in n.restrictions
                               if x.predicate not in ('...', Ellipsis, None)})
            for k in usersets:
                print('   written userset shape', k, 'up', sorted(rows[k][0]),
                      'exported', sorted(rows[k][1]), 'cross', sorted(rows[k][2]))
