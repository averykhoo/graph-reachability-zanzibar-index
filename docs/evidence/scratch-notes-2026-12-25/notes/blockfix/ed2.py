import os; os.chdir(os.environ['F'])
def sub(f,a,b):
    s=open(f).read(); assert s.count(a)==1,(f,a[:60],s.count(a)); open(f,'w').write(s.replace(a,b))
sub('seam.py','''        for objs, subs in again.items(): self.load_rect(objs, subs)
''','''        self.load_rects(again.items())
''')
sub('seam.py','''    def row(self, s, o): r = self.by_o''','''    def load_rects(self, asked):
        """Several rectangles ``(objects, subjects)``.  Many small ones (each edge another person and another object) are read as one that covers them, up to ``top`` pairs with the absent ones."""
        top, xs, ys = min(1024, BOUND // 16), set(), set()
        for objs, subs in asked:
            if len(objs) * len(subs) > top // 8 or 'apart' in SAB: self.load_rect(objs, subs); continue
            a, b = xs.union(subs), ys.union(objs)
            if len(a) * len(b) > top: self.load_rect(ys, xs); a, b = set(subs), set(objs)
            xs, ys = a, b
        self.load_rect(ys, xs)
    def row(self, s, o): r = self.by_o''')
sub('glue.py','''    for who, ids in rects.items(): m.load_rect(ids, star_ids + [d[*s, ''].id for s in who if d[*s, ''] is not None])   ''','''    m.load_rects((ids, star_ids + [d[*s, ''].id for s in who if d[*s, ''] is not None]) for who, ids in rects.items())   ''')
sub('seam.py','''        for who, objs in names_off.items():
''','''        if len(names_off) > 8:                                          # as in ``Rows.write``: names that share no object go by key
            lone = [dict(st=self.st, a=o, b=i) for who, objs in names_off.items() if len(who) * len(objs) < 3 for i in who for o in objs]; names_off = {w: os_ for w, os_ in names_off.items() if len(w) * len(os_) > 2}
            if lone: self.ex(delete(tRR).where(RR.store_id == B('st'), RR.object_node_id == B('a'), RR.subject_node_id == B('b')), lone)
        for who, objs in names_off.items():
''')
sub('seam.py','''        for subs, objs in blocks_of(dead):  ''','''        dead = list(blocks_of(dead)); lone = [(s, o) for ss, os_ in dead if len(dead) > 8 and len(ss) * len(os_) < 3 for s in ss for o in os_]
        if lone: STAT['ex'] += 1; self.con.execute(self.DEL, [dict(st=self.st, s=s, o=o) for s, o in lone]); dead = [(ss, os_) for ss, os_ in dead if len(ss) * len(os_) > 2]     # pairs that share neither side: by key, as ``UPD``
        for subs, objs in dead:  ''')
sub('seam.py','''    def __init__(self, con, st): self.con, self.st = con, st
    def ex(self, q, **p)''','''    DEL = delete(tE).where(KEY)
    def __init__(self, con, st): self.con, self.st = con, st
    def ex(self, q, **p)''')
sub('seam.py','''        got = self.ex(I_NODE, [dict(store_id=self.st, predicate=p, type=t, name=n, wildcard=w, implicit=implicit, reference_count=0) for p, t, n, w in keys]).fetchall()
''','''        rows = [dict(store_id=self.st, predicate=p, type=t, name=n, wildcard=w, implicit=implicit, reference_count=0) for p, t, n, w in keys]
        if len(rows) > 8 and self.con.dialect.name == 'sqlite':                     # SQLAlchemy sends INSERT ... RETURNING row by row there: insert, then ask for the ids
            self.ex(insert(tN), rows); fam, at = {}, {}
            for p, t, n, w in keys: fam.setdefault((p, t, w), []).append(n)
            for (p, t, w), ns in fam.items():
                for c in pieces(ns): at.update({(p, t, r[3], w): r[0] for r in self.ex(Q_FAM, dict(st=self.st, p=p, t=t, w=w, x=c))})
            got = [(at[k],) for k in map(tuple, keys)]
        else: got = self.ex(I_NODE, rows).fetchall()
''')
sub('glue.py','''    over(WI, '_node_by_id')''','''    if hasattr(WI, '_write_people'): over(WI, '_write_people')(lambda self, m, *a, **k: False)      # newer src than c1128f0: its batch is SQL of its own; False: one by one, through the overlay
    over(WI, '_node_by_id')''')
