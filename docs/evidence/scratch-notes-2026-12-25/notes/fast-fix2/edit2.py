def edit(p,*rs):
    s=open(p).read()
    for a,b in rs: assert s.count(a)==1,(s.count(a),a[:90]); s=s.replace(a,b)
    open(p,'w').write(s)
edit('seam.py',("""            self.ready([p for p in part if (x := self.weight(*p)) <= BOUND and not (cap and x > cap + 1)])
            for s, o in part:
                if 'recount' not in SAB: self.bound(self.weight(s, o))                                      # an edge before it in this write may have made it larger than it was when the pieces were cut
                self.edge(s, o, sign, derived)
""","""            planned = [self.weight(*p) for p in part]; self.ready([p for p, x in zip(part, planned) if x <= BOUND and not (cap and x > cap + 1)])
            for (s, o), was in zip(part, planned):
                now = self.weight(s, o)
                if now > was and 'grown' not in SAB: self.bound(now)                                        # an edge before it in this batch has made it larger than it was when the pieces were cut
                self.edge(s, o, sign, derived)
"""),
("self.loaded += len(rows)\n","self.loaded += len(rows); STAT['peak_read'] = max(STAT['peak_read'], self.loaded)\n"),
("""        a, n = array('q'), array('q'); STAT['ex'] += 1
""","""        a, n = array('q'), array('q')
        if 'idpage' in SAB:
            q = sel(E.subject_id, E.indirect_edge_count).where(E.store_id == B('st'), E.object_id == B('k'), E.subject_id > B('after')).order_by(E.subject_id).limit(300); got = [(-1, 0)]
            while got: got = self.ex(q, k=k, after=got[-1][0]).fetchall(); a.extend(r[0] for r in got); n.extend(r[1] for r in got)
            return a, n
        STAT['ex'] += 1
"""),
("""        ask = [o for o in live if o not in self.full_s]; stored""","""        if 'heldread' in SAB: self.load_out(live)
        ask = [o for o in live if o not in self.full_s]; stored"""))
edit('glue.py',("""        new = [k for k in ks if k not in inputs]
        while new:
            structure(self, m, new); nxt = set()
            for k in new: inputs[k] = {o for o in operands(self, k) if o[:2] in members}; nxt |= inputs[k]
            new = sorted(k for k in nxt if k not in inputs)
""","""        new = [k for k in ks if k not in inputs]
        while new:
            nxt = set()
            for some in pieces(new, max(1, min(2000, seam.BOUND))) if 'climbread' not in SAB else [new]:      # their stored parents and grants, forgotten again when there are many; only names are kept
                m.bound(); structure(self, m, some)
                for k in some: inputs[k] = {o for o in operands(self, k) if o[:2] in members}; nxt |= inputs[k]
            new = sorted(k for k in nxt if k not in inputs)
"""))
edit('packed.py',("for n in ('into', 'out', 'rect', 'reach', 'page'): setattr(Twin, n, asked(n))","""for n in ('into', 'out', 'rect', 'reach', 'page', 'held'): setattr(Twin, n, asked(n))
def who(self, k): x, y = Packed.who(self, k), self.rows.who(k); assert sorted(zip(*x)) == sorted(zip(*y)), 'who'; STAT['twin_reads'] += 1; return x
Twin.who = who"""))
