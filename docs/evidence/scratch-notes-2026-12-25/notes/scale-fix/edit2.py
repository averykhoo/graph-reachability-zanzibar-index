import re
p='benchmarks/closure_sets.py'; s=open(p).read()
def R(a,b,n=1):
    global s
    assert s.count(a)==n,(s.count(a),a); s=s.replace(a,b)
R("self.cur, self.pg, self.drawn = cur, pg, 0","self.cur, self.pg, self.drawn, self.lowest = cur, pg, 0, 0")
R("last = c.fetchone()[0]; return [","last = c.fetchone()[0]; self.lowest = self.lowest or last - n; return [")
R("""        if not self.pg: self.cur.execute("update sqlite_sequence set seq=? where name='zanzibar_node'", (last,))""","""        if not self.pg and self.drawn: self.cur.execute("update sqlite_sequence set seq=? where name='zanzibar_node'", (max(last, self.lowest),))""")
R("self.map = array('q', bytes(8 * max(0, b.max_id - E))) if b.max_id + self.off >= 1 << 31 else array(","self.map = array(")
R("""(dec_out(old[k]) if k in old else 0) | fa""","""(masks[old[k]] if k in old else 0) | fa""")
R("        here = defaultdict(list)\n","        here = defaultdict(list); masks = {b: dec_out(b) for b in set(old.values())}\n")
R("[self.store, *ks[i:i + 800]]): old[(c, t, p)] = b\n","[self.store, *ks[i:i + 800]]): old[(c, t, p)] = bytes(b)\n")
R("    def everything(self):","    def everything(self, whole=False):")
R("Rows of other stores are left out by their node;","Rows of other stores are left out by their node, unless ``whole``;")
R("st = (self.store,)\n        for o","st = (self.store,)\n        if whole: mine, st = f'(select {{}})', ()\n        for o")
s=s.replace("f'(select {{}})'","None")
# simpler: build the filter once
R("w = {}, set(), defaultdict(set), set(); mine = '(select id from zanzibar_node where store_id=?)'; st = (self.store,)\n        if whole: mine, st = None, ()\n","w = {}, set(), defaultdict(set), set(); st = () if whole else (self.store,); mine = lambda k: '' if whole else f' where {k} in (select id from zanzibar_node where store_id=?)'\n")
for k in ('object_id','subject_id'): s=s.replace(f" where {k} in {{mine}}'",f"{{mine(\"{k}\")}}'")
open(p,'w').write(s)

p='benchmarks/closure_sets_check.py'; s=open(p).read()
R("a, b, f = r.everything()","a, b, f, wh = r.everything()"); R("r = C.Reach(s.connection(), sid); a","r = C.Reach(s.connection(), sid, ()); a")
R("def content(s, sid):","def content(s, sid, leaf):")
R("""    dead = {i for x in a""","""    of = {i: (t, p) for i, (p, t, n, w) in key.items() if not w and (t, p) not in leaf}; ww = {(s_, *of[o], o >> C.OUT) for s_, o in b if o in of}
    if ww != wh: bad.append(('reach_where differs from the pairs', sorted(ww - wh)[:3], sorted(wh - ww)[:3]))
    if r.strays(): bad.append(('rows of no node', r.strays()))
    dead = {i for x in a""")
R("sets, bad = content(s2, 'i')","sets, bad = content(s2, 'i', rs.schema_info.leaf_families)")
R("r = C.Reach(s.connection(), store); ch","r = C.Reach(s.connection(), store, leaf); ch"); R("def mirror(session, store, box):","def mirror(session, store, box, leaf):")
R("def compare(s, sid='src'):\n    sets, bad = content(s, sid)","def compare(s, leaf, sid='src'):\n    sets, bad = content(s, sid, leaf)")
R("bad = compare(s); mirror(s, 'src', box)","bad = compare(s, leaf); mirror(s, 'src', box, leaf)"); R("b = compare(s); s.commit()","b = compare(s, leaf); s.commit()")
R("both_forms(en, schema, owc, raws); box = []; bad = []","both_forms(en, schema, owc, raws); box = []; bad = []; leaf = parse(schema, owc).schema_info.leaf_families")
R("r2 = C.Reach(s.connection(), 'src');","r2 = C.Reach(s.connection(), 'src', leaf);")
R("content(s1, 'src')[0] != content(s2, 'i')[0]","content(s1, 'src', leaf)[0] != content(s2, 'i', leaf)[0]")
R("x = C.Reach(s.connection(), 'i')\n","x = C.Reach(s.connection(), 'i', ())\n"); R("a, b, _ = C.Reach(s.connection(), 'i').everything()","a, b, _, _ = C.Reach(s.connection(), 'i', ()).everything(True)")
R("x = C.Reach(c, 'i'); ids","x = C.Reach(c, 'i', ()); ids"); R("x.everything()[0]","x.everything(True)[0]")
R("r = C.Reach(s.connection(), sid, ()); a, b, f, wh","r = C.Reach(s.connection(), sid, leaf); a, b, f, wh")
# small rows, both forms' flags and references, split runs
R("def build_sets(en, schema, owc, rows, edges=False, store='i'):","def build_sets(en, schema, owc, rows, edges=False, store='i', create=True):")
R("    C.create(cur, pg); sk, b = C.build(","    if create: C.create(cur, pg)\n    sk, b = C.build(")
open(p,'w').write(s)
p='benchmarks/closure_sets_writes.py'; s=open(p).read()
R("x = C.Reach(s.connection(), sid); bad","x = C.Reach(s.connection(), sid, ()); bad")
R("    T._seed_source = seed; K.both_forms(en,","    leaf = K.parse(G.schema_text('jira'), frozenset()).schema_info.leaf_families; T._seed_source = seed; K.both_forms(en,")
R("K.mirror(s, 'src', box)","K.mirror(s, 'src', box, leaf)"); R("x.store, x.pg, x.st, x.cur, x.p = 'src', True,","x.leaf = leaf; x.store, x.pg, x.st, x.cur, x.p = 'src', True,")
R("tr = con.begin(); x = C.Reach(con, 's'); x.lock(); x.st.clear()","tr = con.begin(); leaf = Z.schema_of(src).schema_info.leaf_families; x = C.Reach(con, 's', leaf); x.lock(); x.st.clear()")
R("tr = con.begin(); x = C.Reach(con, 's'); cp","tr = con.begin(); x = C.Reach(con, 's', rs.schema_info.leaf_families); cp"); R("y = C.Reach(con, 's')","y = C.Reach(con, 's', rs.schema_info.leaf_families)")
R("def join(target, sample='500'):","def join(src, target, sample='500'):")
s=s.replace("en = Z.open_db(target); pg = '://' in target; con = en.connect(); r = random.Random(2)","en = Z.open_db(target); leaf = Z.schema_of(src).schema_info.leaf_families; pg = '://' in target; con = en.connect(); r = random.Random(2)")
s=s.replace("C.Reach(con, 's'); gs","C.Reach(con, 's', leaf); gs").replace("C.Reach(con, 's'); c0","C.Reach(con, 's', leaf); c0")
assert "C.Reach(con, 's')" not in s
R("families_equal={","where_wrong=_where_wrong(x, subj, leaf), families_equal={")
R("def issue(src,",'''def _where_wrong(x, subj, leaf):
    """Subjects whose reach_where is not what their pairs and the families say."""
    fam = collections.defaultdict(list); bad = 0
    for c, t, p, b in x.q('select chunk,type,predicate,body from zanzibar_reach_family where store_id=?', (x.store,)):
        if (t, p) not in leaf: fam[c].append((t, p, C.dec_out(b)))
    for s in subj:
        want = {(t, p, c) for c, b in x.q('select chunk,body from zanzibar_reach_out where subject_id=?', (s,)) for m in [C.dec_out(b)] for t, p, g in fam[c] if m & g}
        bad += want != {(t, p, j * C.WHERE + i) for t, p, j, m in x.q('select type,predicate,block,chunks from zanzibar_reach_where where subject_id=?', (s,)) for i in C.bits_of(m)}
    return bad


def issue(src,''')
open(p,'w').write(s)
