import re
p='seam.py'; s=open(p).read()
def r(a,b,n=1):
    global s; assert s.count(a)==n,(s.count(a),a[:80]); s=s.replace(a,b)
r("import json, os\n","import json, os\nfrom array import array\n")
r("""    PAGE = [sel(far, E.indirect_edge_count).where(E.store_id == B('st'), near == B('k'), far > B('after')).order_by(far).limit(B('top')) for near, far in ((E.object_id, E.subject_id), (E.subject_id, E.object_id))]
    def page(self, k, side, after, top): return self.ex(self.PAGE[side], k=k, after=after, top=top).fetchall()        # one stretch of one side, by id
    HELD = sel(func.coalesce(func.sum(E.direct_edge_count), 0)).where(E.store_id == B('st'), E.subject_id == B('k'))
    def held(self, k): return self.ex(self.HELD, k=k).scalar()
""","""    PAGE = sel(E.object_id, E.indirect_edge_count).where(E.store_id == B('st'), E.subject_id == B('k'), E.object_id > B('after')).order_by(E.object_id).limit(B('top'))
    def page(self, k, after, top): return self.ex(self.PAGE, k=k, after=after, top=top).fetchall()        # one stretch of what ``k`` leads to, by id: the unique index (store, subject, object) in its own order
    WHO = sel(E.subject_id, E.indirect_edge_count).where(E.store_id == B('st'), E.object_id == B('k'))
    def who(self, k):
        \"\"\"Everybody who reaches ``k``: ``(ids, path counts)``, 16 bytes a person.  NOT paged by id: no index has (store, object, subject) in order, and ORDER BY
        subject LIMIT made both databases walk the pairs of the whole store (plan section 12).  Without an order it is one probe of (store, object), as ``into`` is; streamed, and closed before anything is written.\"\"\"
        a, n = array('q'), array('q'); STAT['ex'] += 1
        with self.con.execute(self.WHO, dict(st=self.st, k=k), execution_options=dict(stream_results=True, max_row_buffer=5000)) as got:
            for part in got.partitions(5000): a.extend(r[0] for r in part); n.extend(r[1] for r in part)
        return a, n
    HELD = sel(N.id, sel(func.coalesce(func.sum(E.direct_edge_count), 0)).select_from(tE).where(E.store_id == B('st'), E.subject_id == N.id).correlate(tN).scalar_subquery()).where(N.id.in_(many('x')))
    def held(self, ks): return [r for c in pieces(ks) for r in self.ex(self.HELD, x=c)]        # ``[(id, sum of the direct counts of what it leads to)]``, one index probe an id
""")
r("""        big = {o for o in live if o not in self.full_s and self.nout.get(o, 0) > BOUND}; self.load_out(o for o in live if o not in big); mine = lambda o: self.by_s.get(o, NOROWS).values()
        return {o for o in live if d[o].reference_count > (self.store.held(o) + sum(r.d - r.d0 for r in mine(o)) if o in big else sum(r.d for r in mine(o)))}
""","""        ask = [o for o in live if o not in self.full_s]; stored = dict(self.store.held(ask)) if ask else {}; mine = lambda o: self.by_s.get(o, NOROWS).values()        # not read whole (any more): summed by the database, plus what is pending
        return {o for o in live if d[o].reference_count > (stored[o] + sum(r.d - r.d0 for r in mine(o)) if o in stored else sum(r.d for r in mine(o)))}
""")
r("""    def ahead(self, o): return self.nin[o] if o in self.nin else len(self.into(o))
    def behind(self, s): return self.nout[s] if s in self.nout else len(self.outof(s))
""","""    def ahead(self, o):
        \"\"\"How many reach ``o``.  Never by reading them: a count dropped by ``forget`` is taken again.\"\"\"
        if o not in self.nin and o not in self.full_o and 'recount' not in SAB: self.sizes([o], ())
        return self.nin[o] if o in self.nin else len(self.into(o))
    def behind(self, s):
        if s not in self.nout and s not in self.full_s and 'recount' not in SAB: self.sizes((), [s])
        return self.nout[s] if s in self.nout else len(self.outof(s))
""")
r("""            self.bound(w); self.ready([p for p in part if (x := self.weight(*p)) <= BOUND and not (cap and x > cap + 1)])
            for s, o in part: self.edge(s, o, sign, derived)
""","""            self.bound(w)
            if 'recount' not in SAB: self.sizes([s for s, _ in part], [o for _, o in part])                 # ``bound`` may have forgotten the counts: together again, not one by one
            self.ready([p for p in part if (x := self.weight(*p)) <= BOUND and not (cap and x > cap + 1)])
            for s, o in part:
                if 'recount' not in SAB: self.bound(self.weight(s, o))                                      # an edge before it in this write may have made it larger than it was when the pieces were cut
                self.edge(s, o, sign, derived)
""")
i=s.index("    def pages(self, k, side, top):"); j=s.index("    def wide(self"); s=s[:i]+'''    def stretches(self, k, top):
        """What ``k`` leads to in stretches, ``k`` itself first (one path): asked of the tables, so only with nothing pending on it.  This edge changes no pair of its own two sides."""
        first, after = [(k, 1)], -1
        while True:
            got = self.store.page(k, after, top); page = [*first, *map(tuple, got)]; first = []
            if page: yield page
            if len(got) < top: return
            after = got[-1][0]
'''+s[j:]
r("""        for A in self.pages(s, 0, side):
            for D in self.pages(o, 1, max(1, BOUND // (2 * side))):
""","""        ids, paths = self.store.who(s); ids.append(s); paths.append(1)
        for i in range(0, len(ids), side):
            A = list(zip(ids[i:i + side], paths[i:i + side]))
            for D in self.stretches(o, max(1, BOUND // (2 * side))):
""")
open(p,'w').write(s)
p='packed.py'; s=open(p).read()
r("""    def page(self, k, side, after, top): return sorted((r[side], r[3]) for r in (self.out([k]) if side else self.into([k])) if r[side] > after)[:top]
    def held(self, k): return sum(r[2] for r in self.out([k]))
""","""    def page(self, k, after, top): return sorted((r[1], r[3]) for r in self.out([k]) if r[1] > after)[:top]
    def who(self, k): got = sorted((r[0], r[3]) for r in self.into([k])); return array('q', [a for a, _ in got]), array('q', [n for _, n in got])
    def held(self, ks): at = Counter({k: 0 for k in ks}); at.update(Counter(r[0] for r in self.out(ks) for _ in range(r[2]))); return list(at.items())
""")
r("import json\n","import json\nfrom array import array\n")
open(p,'w').write(s)
