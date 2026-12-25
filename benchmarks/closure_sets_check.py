"""Is the closure as sets the same index? (prototype of docs/tk350-full-size-plan-2026-12-25.md, row 0)

    python -m benchmarks.closure_sets_check reads corpora|atlassian|rand|bsb|sb|rec FROM TO [DSN]
    python -m benchmarks.closure_sets_check writes corpora|atlassian|rand|bsb|rec|sb FROM TO [DSN]
    python -m benchmarks.closure_sets_check race DSN
    python -m benchmarks.closure_sets_check numbers [DSN]         a second store in the database, a rebuild, builders beside writers
    python -m benchmarks.closure_sets_check upgrade OLD|- [DSN]   a database made by the published library in folder OLD
                                                                  (pip install --no-deps --target OLD zanzibar-index==0.1.3), moved to the
                                                                  sets by the written steps; '-': tables of this checkout, for the breaks
    python -m benchmarks.closure_sets_check sabotage [DSN]

reads: one store built by the shipped builder, one by the streaming builder into the sets; every node, count, residue and
entity number compared, then every check, lookup and reverse lookup over a full grid, and a sample against the oracle.
writes: the store is built by the streaming builder in BOTH forms, then the shipped Store writes to today's rows, and what each
write changed (net, from triggers) is applied to the sets inside the same transaction; everything compared after every write.
In both, the rows are cut to 8 to 64 ids for three worlds of four, so that small stores cross rows; node ids start at a random
place; and the builder's runs of ids are split, as another writer would split them, for one world of three. ``--sizes`` keeps the real row sizes.
"""
import collections, os, random, sys, warnings; warnings.simplefilter('ignore')
import importlib, itertools
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, ROOT + '/tests', ROOT + '/benchmarks']
from sqlalchemy import event, text
from sqlmodel import SQLModel, Session, create_engine, select
import zanzibar.store.build as B
from zanzibar.store import Store, build_index, save_schema
from zanzibar.graphindex.models import IndexStore, IndexEntity
from zanzibar.schema import parse_openfga_schema
from benchmarks import closure_stream, closure_sets as C
import test_bulk_build as T
from oracle import Oracle, OracleTuple


def engine(url, tag):
    if url is None: en = create_engine('sqlite://')
    else:
        en = create_engine(f'{url}{tag}')
        with en.begin() as c:
            for t in C.TABLES + ('proto_log', 'proto_nodes'): c.execute(text(f'drop table if exists {t} cascade'))
        SQLModel.metadata.drop_all(en)
    SQLModel.metadata.create_all(en); return en


def parse(schema, owc): return parse_openfga_schema(schema, object_wildcard_shapes=owc) if owc else parse_openfga_schema(schema)


def shake(r, real=False):
    """Row sizes for one world, and whether its runs of ids come split (a stand-in for other writers on the sequence)."""
    C.row_sizes(*(() if real else r.choice(((), (3, 3, 2), (3, 4, 5), (4, 6, 3))))); split = r.random() < .33
    def draw(self, n, real_=REAL_DRAW):
        if not split: return real_(self, n)
        runs = []
        while n:
            k = min(n, r.choice((1, 2, 3, 7, 40))); runs += real_(self, k); real_(self, r.choice((1, 1, 5))); n -= k
        return runs
    C.Ids.draw = draw; return split
REAL_DRAW = C.Ids.draw


def bump(en, r):
    """Ids of other stores were given out before."""
    con = en.raw_connection(); REAL_DRAW(C.Ids(con.cursor(), en.dialect.name == 'postgresql'), r.choice((1, 6, 61, 5000))); con.commit(); con.close()


def refs(s, sid):
    k = T._id_to_key(s, sid)[0]; return collections.Counter((k.get(a, a), k.get(b, b)) for a, b in s.execute(text('select subject_node_id,object_node_id from zanzibar_residue_ref where store_id=:i'), {'i': sid}))


def build_sets(en, schema, owc, rows, edges=False, store='i', create=True):
    rs = parse(schema, owc)
    with Session(en) as s: s.add(IndexStore(id=store, description='')); s.commit()
    con = en.raw_connection(); cur = con.cursor(); pg = en.dialect.name == 'postgresql'
    if create: C.create(cur, pg)
    sk, b = C.build(cur, pg, store, rs, rows, edges); con.commit(); con.close(); return rs, sk, b


def entities(s, sid): return {(e.type, e.name, e.ordinal) for e in s.exec(select(IndexEntity).where(IndexEntity.store_id == sid)).all()}


def content(s, sid, leaf):
    """The sets of a store, by names, after the internal checks; and whether they agree with each other."""
    r = C.Reach(s.connection(), sid, leaf); a, b, f, wh = r.everything(); key = {i: (p, t, n, w) for i, p, t, n, w in r.q('select id,predicate,type,name,wildcard from zanzibar_node where store_id=?', (sid,))}
    bad = []
    if set(a) != b: bad.append(('the two tables differ', sorted(set(a) ^ b)[:4]))
    g = collections.defaultdict(set)
    for i, (p, t, n, w) in key.items():
        if not w: g[(t, p)].add(i)
    if g != f: bad.append(('families differ from nodes', [(k, g.get(k), f.get(k)) for k in g.keys() | f.keys() if g.get(k) != f.get(k)][:3]))
    of = {i: (t, p) for i, (p, t, n, w) in key.items() if not w and (t, p) not in leaf}; ww = {(s_, *of[o], o >> C.OUT) for s_, o in b if o in of}
    if ww != wh: bad.append(('reach_where differs from the pairs', sorted(ww - wh)[:3], sorted(wh - ww)[:3]))
    if r.strays(): bad.append(('rows of no node', r.strays()))
    dead = {i for x in a for i in x} - key.keys()
    if dead: bad.append(('a pair names a dead node', sorted(dead)[:4])); return {}, bad
    return {(key[s_], key[o]): v for (s_, o), v in a.items()}, bad


def shipped(en, schema, owc, raws):
    with Session(en) as s:
        rows = T._seed_source(s, 'src', schema, owc, raws)
        rep = build_index(s, 'src', index_store_id='i')
        return [tuple(r) if isinstance(r, tuple) else (r.subject_predicate, r.subject_type, r.subject_name, r.relation, r.object_type, r.object_name) for r in rows], T._nodes_proj(s, 'i'), T._edges_proj(s, 'i'), T._residues_proj(s, 'i'), entities(s, 'i'), rep.constructor


def keys_of(w, res):
    n = w.idx._load_nodes(res.node_ids | res.excluded_node_ids); k = lambda I: frozenset((n[i].type, n[i].name, n[i].predicate, n[i].wildcard) for i in I)
    return k(res.node_ids), frozenset(res.markers), k(res.excluded_node_ids), frozenset(res.implicit_keys), frozenset(res.implicit_excluded_keys)


def grid(rs, rows, r, limit):
    """Subjects and objects of the store, ghosts and stars, every declared relation."""
    si = rs.schema_info; rel = sorted(si.self_seeds and {(t, p) for (t, p) in _declared(rs)} or _declared(rs)); names = collections.defaultdict(set)
    for a, st, sn, d, ot, on in rows: names[st].add(sn); names[ot].add(on)
    for t in {t for t, _ in rel} | set(names): names[t] |= {'ghost', '*'}
    S = [('...', t, n) for t in names for n in names[t]] + [(p, t, n) for t, p in rel for n in names[t]]
    O = [(p, t, n) for t, p in rel for n in names[t]]; Q = [(a, b) for a in S for b in O]
    return S, O, r.sample(Q, limit) if len(Q) > limit else Q


def _declared(rs):
    from zanzibar.graphindex.wildcard import WildcardIndex
    return set(WildcardIndex(C._core.ReachabilityIndex(Session(create_engine('sqlite://')), store_id='x'), rs.schema_info)._declared_keys())


def reads(name, schema, owc, raws, url=None, limit=3000, oracle=60, r=random.Random(1), st=collections.Counter()):
    e1, e2 = engine(url, 'a'), engine(url, 'b')
    try:
        rows, n, e, res, ent, ctor = shipped(e1, schema, owc, raws); bump(e2, r); rs, sk, b = build_sets(e2, schema, owc, rows, edges=True); bad = []
        with Session(e1) as s1, Session(e2) as s2:
            sets, bad = content(s2, 'i', rs.schema_info.leaf_families)
            if ctor != 'bulk': res = {k: (*v[:-1], 1) for k, v in res.items()}
            have = entities(s2, 'i')
            if ctor != 'bulk':                                      # loaded name by name, numbered in order of arrival
                have = {t for t, _, _ in have if sorted(o for u, _, o in have if u == t) != list(range(sum(u == t for u, _, _ in have)))} | {e[:2] for e in have}; ent = {e[:2] for e in ent}
            want = {(a, b_): v[:2] for (a, b_), v in e.items()}
            for what, x, y in (('pairs and counts', want, sets), ('nodes', n, T._nodes_proj(s2, 'i')), ('residues', res, T._residues_proj(s2, 'i')), ('entity numbers', ent, have), ('rows form, with the derived mark', e, T._edges_proj(s2, 'i')), ('residue references', refs(s1, 'i'), refs(s2, 'i'))):
                if x != y: bad.append((what, sorted((set(x.items()) ^ set(y.items())) if isinstance(x, dict) else x ^ y, key=repr)[:4]))
            w1 = B.open_graph_index(s1, 'i', ruleset=rs)[0]; w2 = C.open_sets(s2, 'i', rs); S, O, Q = grid(rs, rows, r, limit); yes = 0
            for (sp, stt, sn), (rel, ot, on) in Q:
                a, z = w1.check(sp, stt, sn, rel, ot, on), w2.check(sp, stt, sn, rel, ot, on); yes += a
                if a != z: bad.append(('check', (sp, stt, sn, rel, ot, on), a, z))
            o = Oracle(schema, [OracleTuple(*x) for x in rows]) if oracle else None; c = [q for q in Q if '*' not in (q[0][2], q[1][2])]
            for (sp, stt, sn), (rel, ot, on) in r.sample(c, min(oracle, len(c))):
                a = o.check(sp, stt, sn, rel, ot, on); st['oracle'] += 1; st['oracle_yes'] += a
                if a != w2.check(sp, stt, sn, rel, ot, on): bad.append(('oracle', (sp, stt, sn, rel, ot, on), a))
            fam = sorted({(t, p) for p, t, _ in O})
            big = len(rows) >= 100; few = 25 if not big else 10; S_ = S        # on a site, a userset's lookup asks every object: few of them
            if big: S = [x for x in S if x[0] == '...']
            for x in r.sample(S, min(few, len(S))):
                if keys_of(w1, w1.lookup(*x)) != keys_of(w2, w2.lookup(*x)): bad.append(('lookup', x))
                for t, p in (r.sample(fam, min(3, len(fam))) if x[0] != '...' and x[2] != '*' else fam):   # a userset goes through lookup each time
                    a, z = w1._forward_names(*x, t, p), w2._forward_names(*x, t, p); st['forward'] += 1
                    if a != z: bad.append(('forward', x, t, p, a, z))
            for x in r.sample(O, min(few, len(O))):
                if keys_of(w1, w1.lookup_reverse(*x)) != keys_of(w2, w2.lookup_reverse(*x)): bad.append(('reverse', x))
                for t, p in (lambda L: r.sample(L, min(4, len(L))))(sorted({(a[1], a[0]) for a in S_})) * (not big) + [('user', '...')]:
                    a, z = w1._reverse_names(*x, t, p), w2._reverse_names(*x, t, p); st['reverse'] += 1
                    if a != z: bad.append(('reverse names', x, t, p, a, z))
        st['checks'] += len(Q); st['yes'] += yes; st['pairs'] += len(e); st['dense'] += sk.first is not None; st['runs cut'] += sk.st['small_run_split']; st['stores over one row'] += sk.st['out_rows'] > 0 and (sk.next or sk.small_last + 1) - 1 >> C.OUT != sk.lo >> C.OUT
        return bad
    finally: e1.dispose(); e2.dispose()


# ---- writes ---------------------------------------------------------------------------------------------------------
LITE = ['create table proto_log(s integer, o integer, d integer, p integer)', 'create table proto_nodes(id integer, type text, predicate text, wildcard text, up integer)'] + [
    f'create trigger proto_{k} after {ev} on zanzibar_edge begin insert into proto_log values({v}); end' for k, ev, v in (
        ('i', 'insert', 'new.subject_id,new.object_id,new.direct_edge_count,new.indirect_edge_count'), ('d', 'delete', 'old.subject_id,old.object_id,-old.direct_edge_count,-old.indirect_edge_count'),
        ('u', 'update', 'new.subject_id,new.object_id,new.direct_edge_count-old.direct_edge_count,new.indirect_edge_count-old.indirect_edge_count'))] + [
    f'create trigger proto_n{k} after {ev} on zanzibar_node begin insert into proto_nodes values({v}); end' for k, ev, v in (('i', 'insert', "new.id,new.type,new.predicate,new.wildcard,1"), ('d', 'delete', "old.id,old.type,old.predicate,old.wildcard,-1"))]
PGT = LITE[:2] + ["""create or replace function proto_e() returns trigger language plpgsql as $$ begin
 if tg_op='INSERT' then insert into proto_log values(new.subject_id,new.object_id,new.direct_edge_count,new.indirect_edge_count);
 elsif tg_op='DELETE' then insert into proto_log values(old.subject_id,old.object_id,-old.direct_edge_count,-old.indirect_edge_count);
 else insert into proto_log values(new.subject_id,new.object_id,new.direct_edge_count-old.direct_edge_count,new.indirect_edge_count-old.indirect_edge_count); end if; return null; end $$""",
"""create or replace function proto_n() returns trigger language plpgsql as $$ begin
 if tg_op='INSERT' then insert into proto_nodes values(new.id,new.type,new.predicate,new.wildcard,1);
 else insert into proto_nodes values(old.id,old.type,old.predicate,old.wildcard,-1); end if; return null; end $$""",
 'create trigger proto_e after insert or update or delete on zanzibar_edge for each row execute function proto_e()', 'create trigger proto_n after insert or delete on zanzibar_node for each row execute function proto_n()']


def net_change(r):
    """What this transaction did to the pairs and nodes, net; empties the log."""
    ch = {(s, o): (int(d), int(p)) for s, o, d, p in r.q('select s,o,sum(d),sum(p) from proto_log group by s,o having sum(d)<>0 or sum(p)<>0')}
    nd = r.q("select id,type,predicate,sum(up) from proto_nodes where wildcard='' group by id,type,predicate having sum(up)<>0")
    r.q2('delete from proto_log', ()); r.q2('delete from proto_nodes', ())
    return ch, [(i, t, p) for i, t, p, u in nd if u > 0], [(i, t, p) for i, t, p, u in nd if u < 0]


def mirror(session, store, box, leaf):
    """Apply the net change of every transaction to the sets, inside it."""
    @event.listens_for(session, 'before_commit')
    def go(s):
        s.flush(); r = C.Reach(s.connection(), store, leaf); ch, born, died = net_change(r); r.st.clear()
        if ch or born or died: r.lock(); r.apply(ch, born, died)
        box.append((len(ch), dict(r.st), ch, born, died))


def both_forms(en, schema, owc, raws, paranoia=None):
    """A Store on ``raws``: built once by the streaming builder in both forms, the shipped code none the wiser."""
    real = B._materialise
    def mine(session, source, index, widx, ruleset, *, bulk, replaces):
        con = session.connection(); cur = con.connection.cursor(); pg = con.dialect.name == 'postgresql'
        rows = [tuple(x) for x in session.execute(text('select subject_predicate,subject_type,subject_name,relation,object_type,object_name from zanzibar_tuple where store_id=:s order by id'.replace('zanzibar_tuple', B.RelationTuple.__tablename__)), {'s': source})]
        widx.idx._lock_store(); B.restart_id_map(widx.idx); session.flush(); C.create(cur, pg); C.build(cur, pg, index, ruleset, rows, True); B.write_snapshot_marker(session, index); return 'bulk'
    B._materialise = mine
    try:
        with Session(en) as s:
            T._seed_source(s, 'src', schema, owc, raws); build_index(s, 'src')
            con = s.connection().connection.cursor()
            for t in (LITE if en.dialect.name == 'sqlite' else PGT): con.execute(t)
            s.commit()
    finally: B._materialise = real


def compare(s, leaf, sid='src'):
    sets, bad = content(s, sid, leaf); want = {k: v[:2] for k, v in T._edges_proj(s, sid).items()}
    if sets != want: bad.append(('pairs', sorted(set(sets.items()) ^ set(want.items()), key=repr)[:4]))
    return bad


def writes(name, schema, owc, raws, pool, url=None, n=60, r=random.Random(1), st=collections.Counter()):
    en = engine(url, 'a')
    try:
        bump(en, r); both_forms(en, schema, owc, raws); box = []; bad = []; leaf = parse(schema, owc).schema_info.leaf_families
        with Session(en) as s:
            have = {(x.subject_predicate, x.subject_type, x.subject_name, x.relation, x.object_type, x.object_name) for x in s.exec(select(B.RelationTuple).where(B.RelationTuple.store_id == 'src')).all()}
            store = Store(s, 'src'); bad = compare(s, leaf); mirror(s, 'src', box, leaf); s.commit()
            for k in range(n):
                t = r.choice(sorted(have)) if have and r.random() < .5 else r.choice(pool); op = store.remove_tuple if t in have else store.add_tuple
                try: op(*t); have ^= {t}; st['writes'] += 1
                except C.Corrupt: raise
                except Exception as x: st['refused'] += 1; s.rollback(); st[type(x).__name__] += 1
                if k % 7 == 3:                                      # the caller changes its mind: both forms must go back
                    r2 = C.Reach(s.connection(), 'src', leaf); i = r2.q('select min(id),max(id) from zanzibar_node'); r2.lock()
                    if i[0][0] is not None and not r2.get(i[0][0], i[0][1])[1]: r2.apply({(i[0][0], i[0][1]): (1, 3)}); st['rolled_back'] += 1
                    s.rollback()
                b = compare(s, leaf); s.commit()
                if b: bad.append((k, t, b)); break
            st['changed'] += sum(x[0] for x in box); st['object chunks'] = max(st['object chunks'], s.execute(text('select count(distinct chunk) from zanzibar_reach_out')).scalar()); st['subject chunks'] = max(st['subject chunks'], s.execute(text('select count(distinct chunk) from zanzibar_reach_in')).scalar()); s.commit(); w = C.open_sets(s, 'src', parse(schema, owc))
            for (sp, stt, sn), (rel, ot, on) in grid(w and parse(schema, owc), sorted(have) or list(raws), r, 400)[2]:
                a, z = store.widx.check(sp, stt, sn, rel, ot, on), w.check(sp, stt, sn, rel, ot, on); st['checks'] += 1; st['yes'] += a
                if a != z: bad.append(('check after writes', (sp, stt, sn, rel, ot, on), a, z))
        # and a fresh build of what is left has the same pairs
        e2 = create_engine('sqlite://'); SQLModel.metadata.create_all(e2); build_sets(e2, schema, owc, sorted(have))
        with Session(en) as s1, Session(e2) as s2:
            if content(s1, 'src', leaf)[0] != content(s2, 'i', leaf)[0]: bad.append(('differs from a fresh build',))
        e2.dispose(); return bad
    finally: en.dispose()


# ---- worlds ---------------------------------------------------------------------------------------------------------
def worlds(fam, a, b):
    import test_hypothesis as H, atlassian_scale_gen as G
    from zanzibar.schema import unparse_schema_ast
    if fam == 'corpora':
        for n, s, o, t, g in T._CORPORA: yield n, s, o, list(t), list(t)
        return
    if fam == 'atlassian':
        for w, f, nu, pr in (('jira', .00002, 40, 'open'), ('jira', .00002, 40, 'scoped'), ('confluence', .00005, 40, 'open')):
            rows = list(dict.fromkeys(G.generate(G.make_world(w, f, n_users=nu, profile=pr)))); yield w + pr, G.schema_text(w), frozenset(), rows, rows
        return
    for seed in range(a, b):
        r = random.Random(seed); ch = H._RandomChoices(r); owc = frozenset()
        if fam == 'rand': ast = H._schema_ast(ch, self_ref_motif=None); tx = unparse_schema_ast(ast); pool = H._op_pool(ast)
        elif fam == 'bsb': q = H._bool_star_bridge_draw(ch); tx, owc, pool = q.schema, q.owc, q.pool
        elif fam == 'sb':
            tt = r.choice(H._SB_TYPES); A = r.choice(H._SB_RELS); B_ = r.choice(H._SB_RELS); owc = frozenset(x for x in ((tt, 'parent'), (tt, A), (tt, B_)) if r.random() < .4)
            tx = H._star_bridge_schema(tt, A, B_); pool = H._star_bridge_pool(tt, A, B_, owc)
        else: q = H._rec_schema(r.choice(('and', 'inner')), *(r.random() < .5 for _ in range(5))); tx, pool = q[0], q[2]
        pool = list(pool); yield seed, tx, owc, r.sample(pool, min(len(pool), r.choice((6, 12, 25, 60)))), pool


def campaign(what, fam, a=0, b=1, url=None, stop=False, quiet=False, real=False):
    c, st = collections.Counter(), collections.Counter()
    for name, tx, owc, rows, pool in worlds(fam, a, b):
        r = random.Random(repr(name)); half = r.choice((1, 2, 16)); closure_stream.CHUNK_BITS = half; shake(r, real)    # small: numbers objects as in a large store
        try: bad = reads(name, tx, owc, rows, url, r=r, st=st) if what == 'reads' else writes(name, tx, owc, rows, pool, url, r=r, st=st)
        except C.Corrupt as e: bad = [('refused', str(e)[:150])]
        except Exception as e:                                      # a schema the compiler refuses; anything else is an error
            k = type(e).__name__; ref = k == 'Unsupported' or type(e).__module__ == 'zanzibar.schema.errors'; c[('refused schema ' if ref else 'ERROR ') + k] += 1
            if not ref and not quiet: import traceback; traceback.print_exc()
            continue
        c['DIFFERENT' if bad else 'equal'] += 1
        if bad and not quiet: print('DIFFERENT', name, half, (C.OUT, C.IN, C.WHERE), str(bad[:3])[:900], flush=True)
        if bad and stop: return c, st, bad
    return c, st, None


def numbers(url=None, quiet=False):
    """Node ids are given once in a database: a second store beside the first, a rebuild, a build that is rolled back; and on PostgreSQL
    two builders and a writer of a fourth store at the same time. Every store is compared with a build of its own alone."""
    import threading
    C.row_sizes(); C.Ids.draw = REAL_DRAW; closure_stream.CHUNK_BITS = 2; bad = []; en = engine(url, 'a'); pg = en.dialect.name == 'postgresql'
    tx = 'model\n  schema 1.1\ntype user\ntype team\n  relations\n    define m: [user]\ntype doc\n  relations\n    define o: [user, team#m]\n    define b: [user]\n    define v: o but not b\n'
    rs = parse(tx, frozenset()); leaf = rs.schema_info.leaf_families
    def world(k, n): r = random.Random(k); return [('...', 'user', f'{k}u{i}', 'm', 'team', f'{k}t{i % 3}') for i in range(n)] + [('m', 'team', f'{k}t{r.randrange(3)}', 'o', 'doc', f'{k}d{i}') for i in range(n)] + [('...', 'user', f'{k}u{r.randrange(n)}', r.choice('ob'), 'doc', f'{k}d{i}') for i in range(n)]
    def one(store, rows, commit=True):
        with Session(en) as s:
            if not s.get(IndexStore, store): s.add(IndexStore(id=store, description='')); s.commit()
        con = en.raw_connection()
        try:
            C.build(con.cursor(), pg, store, rs, rows); con.commit() if commit else con.rollback()
        except Exception as e: con.rollback(); bad.append((store, type(e).__name__, str(e)[:120]))
        finally: con.close()
    def right(store, rows):
        e2 = create_engine('sqlite://'); SQLModel.metadata.create_all(e2); build_sets(e2, tx, frozenset(), rows)
        with Session(en) as s, Session(e2) as z:
            a, x = content(s, store, leaf); b, y = content(z, 'i', leaf)
            if a != b or x or y: bad.append((store, 'differs from its build alone', x))
        e2.dispose()
    names = lambda: dict(map(tuple, Session(en).execute(text("select id,store_id||' '||type||':'||name||'#'||predicate||wildcard from zanzibar_node")).all()))
    con = en.raw_connection(); C.create(con.cursor(), pg); con.commit(); con.close()
    A, B, B2 = world('a', 40), world('b', 30), world('z', 40); one('one', A); one('two', B); right('one', A); right('two', B); seen = names()
    one('gone', world('g', 20), commit=False)                       # rolled back: nobody saw those ids
    with Session(en) as s: held = C.open_sets(s, 'one', rs).lookup('...', 'user', 'au1'); old = {seen[i] for i in held.node_ids}
    with Session(en) as s:                                          # rebuild store one from other facts
        x = C.Reach(s.connection(), 'one', leaf); x.lock(); x.clear()
        for t in ('residue_ref', 'residue', 'index_entity', 'node'): x.q2(f"delete from zanzibar_{t} where store_id=?", ('one',))
        s.commit()
    one('one', B2); right('one', B2); right('two', B); now = names(); again = {i for i in seen.keys() & now.keys() if seen[i] != now[i]}
    if again: bad.append(('ids given to a second name', len(again), 'of', len(seen)))
    with Session(en) as s:
        w = C.open_sets(s, 'one', rs); late = {(n.type, n.name) for n in w.idx._load_nodes(held.node_ids).values()}
        if late: bad.append(('a result held over the rebuild now names', sorted(late)[:3]))
    par = 0
    if pg:                                                          # everybody draws from one sequence at once
        W = {f'p{k}': world(f'p{k}', 1500) for k in range(2)}; stop = threading.Event(); n = [0]
        def writer():
            with Session(en) as s: s.add(IndexStore(id='w', description='')); s.commit()
            c = en.raw_connection(); cur = c.cursor()
            while not stop.is_set(): cur.execute("insert into zanzibar_node(store_id,predicate,type,name,wildcard,implicit,reference_count) values('w','...','user',%s,'',true,0)", (f'w{n[0]}',)); c.commit(); n[0] += 1
            c.close()
        th = threading.Thread(target=writer); th.start(); T_ = [threading.Thread(target=one, args=(k, v)) for k, v in W.items()]; [t.start() for t in T_]; [t.join() for t in T_]; stop.set(); th.join(); par = n[0]
        for k, v in W.items(): right(k, v)
        with Session(en) as s: par = (par, [s.execute(text(f"select max(id)-min(id)+1-count(*) from zanzibar_node where store_id='{k}'")).scalar() for k in W])
    with Session(en) as s: st = C.Reach(s.connection(), 'one', leaf).strays()
    if st: bad.append(('rows of no node', st))
    en.dispose(); return {'on': 'pg' if pg else 'sqlite', 'ids': len(now), 'written meanwhile, gaps left in each build': par, 'wrong': bad}


def race(url, rounds=40, locked=True, quiet=False):
    """Two connections write the same rows at once. With the store lock every change survives; the model is the sum of both."""
    import threading
    en = engine(url, 'a')
    with Session(en) as s: s.add(IndexStore(id='i', description='')); s.commit()
    con = en.raw_connection(); C.create(con.cursor(), True); con.commit(); con.close(); model = {}; errors = []; gate = threading.Barrier(2)
    def work(me):
        r = random.Random(me)
        try:
            for k in range(rounds):
                ch = {(1 + r.randrange(6), 5000 + 2 * r.randrange(40) + me): (0, 1) for _ in range(8)}; gate.wait(20)
                with Session(en) as s:
                    x = C.Reach(s.connection(), 'i', ())
                    if locked: x.lock()
                    x.apply(ch); s.commit()
                for p in ch: model[p] = model.get(p, 0) + 1
        except Exception as e: errors.append(type(e).__name__); gate.abort()
    T_ = [threading.Thread(target=work, args=(m,)) for m in (0, 1)]; [t.start() for t in T_]; [t.join() for t in T_]
    try:
        with Session(en) as s: a, b, _, _ = C.Reach(s.connection(), 'i', ()).everything(True)
        lost = sum(a.get(k, (0, 0))[1] != v for k, v in model.items()) + len(set(a) ^ b)
    except C.Corrupt as e: lost = str(e)
    en.dispose(); return {'locked': locked, 'transactions': 2 * rounds, 'pairs': len(model), 'wrong': lost, 'errors': errors}


OLD_CODE = """
import sys, json, zanzibar, zanzibar.store
from sqlmodel import SQLModel, Session, create_engine
from zanzibar.store import Store, save_schema, build_index
url, what, tx, facts = json.load(sys.stdin); e = create_engine(url)
if what == 'make': SQLModel.metadata.create_all(e)
with Session(e) as s:
    for sid in ('moves', 'stays') if what == 'make' else ('stays',):
        if what == 'make': save_schema(s, sid, tx); s.commit(); build_index(s, sid); s.commit()
        st = Store(s, sid)
        for x in facts: st.add_tuple(*x)
        s.commit()
print(json.dumps([getattr(zanzibar, '__version__', '?'), zanzibar.__file__]))
"""


def upgrade(old=None, url=None):
    """Plan section 7 on a database the published library made: create_all, the four tables, the index by its own statement, one store
    rebuilt in the sets. Refused before the statement, after a statement broken off, with a wrong index of that name, and once it is dropped."""
    import json, shutil, subprocess, tempfile, time
    from sqlalchemy import Index, inspect
    from zanzibar.graphindex.models import Residue
    C.row_sizes(); C.Ids.draw = REAL_DRAW; bad = []; out = {}; tmp = tempfile.mkdtemp(); pg = bool(url); r = random.Random(5)
    tx = ('model\n  schema 1.1\ntype user\ntype team\n  relations\n    define m: [user]\ntype doc\n  relations\n    define o: [user, user:*, team#m]\n    define b: [user, team#m]\n    define v: o but not b\n')
    facts = [('...', 'user', f'u{i}', 'm', 'team', f't{i % 3}') for i in range(12)]
    for i in range(40): facts += [('...', 'user', '*', 'o', 'doc', f'd{i}')] if i % 4 == 0 else [('m', 'team', f't{i % 3}', 'o', 'doc', f'd{i}')] if i % 4 == 1 else [('...', 'user', f'u{i % 12}', 'o', 'doc', f'd{i}')]; facts += [('...', 'user', f'u{r.randrange(12)}', 'b', 'doc', f'd{i}')] if i % 3 else []
    ix = dict(sqlite_where=text("stars <> '[]'"), postgresql_where=text("stars <> '[]'"))
    def base(tag):
        if not pg: return create_engine(f'sqlite:///{tmp}/{tag}.db')
        en = create_engine(url + tag)
        with en.begin() as c:
            for t in C.TABLES + ('proto_log', 'proto_nodes'): c.execute(text(f'drop table if exists {t} cascade'))
        SQLModel.metadata.drop_all(en); return en
    en = base('a'); target = url + 'a' if pg else str(en.url)
    def old_library(what, facts):
        q = subprocess.run([sys.executable, '-c', OLD_CODE], input=json.dumps([target, what, tx, facts]), capture_output=True, text=True, cwd=tmp, env={**os.environ, 'PYTHONPATH': os.path.abspath(old) if old else ROOT + '/src'})
        if q.returncode: raise RuntimeError(q.stderr[-1500:])
        v, f = json.loads(q.stdout.splitlines()[-1])
        if old and not os.path.abspath(f).startswith(os.path.abspath(old) + os.sep): raise RuntimeError(f'not the published library: {f}')
        return v
    def run(q):                                                     # a step as an operator runs it: by itself, no transaction around it
        with en.connect().execution_options(isolation_level='AUTOCOMMIT') as c: c.exec_driver_sql(q)
    def cur_(fn):
        con = en.raw_connection()
        try: return fn(con.cursor())
        finally: con.rollback(); con.close()
    rows_of = lambda: cur_(lambda c: tuple((c.execute(f'select count(*) from {t}'), c.fetchone()[0])[1] for t in ('zanzibar_node', 'zanzibar_edge', 'zanzibar_residue') + C.TABLES))
    rs = parse(tx, frozenset())
    def move():
        real = B._materialise
        def mine(session, source, index, widx, ruleset, *, bulk, replaces):
            con = session.connection(); cur = con.connection.cursor(); rows = [tuple(x) for x in session.execute(text(f'select subject_predicate,subject_type,subject_name,relation,object_type,object_name from {B.RelationTuple.__tablename__} where store_id=:s order by id'), {'s': source})]
            x = C.Reach(con, index, rs.schema_info.leaf_families); widx.idx._lock_store(); x.clear(); B.restart_id_map(widx.idx); session.flush(); C.build(cur, pg, index, ruleset, rows); B.write_snapshot_marker(session, index); return 'bulk'
        B._materialise = mine
        try:
            with Session(en) as s: B.rebuild_index(s, 'moves'); s.commit()
        finally: B._materialise = real
    def refused(when):
        was = rows_of()
        for what, fn in (('build', move), ('open', lambda: C.open_sets(Session(en), 'moves', rs))):
            try: fn(); bad.append((when, what, 'was not refused'))
            except C.IndexNotCreated as e:
                if C.STAR_INDEX_SQL['postgresql' if pg else 'sqlite'] not in str(e): bad.append((when, what, 'the refusal does not give the statement'))
        if rows_of() != was: bad.append((when, 'a refused build changed something', was, rows_of()))
    def answers(sid, facts, w):
        """Every check and both lookups of one store against the oracle."""
        O = Oracle(tx, [OracleTuple(*x) for x in facts]); U = [f'u{i}' for i in range(12)] + ['ghost']; D = [f'd{i}' for i in range(40)] + ['new']; n = yes = 0
        for u in U:
            want = {d for d in D if O.check('...', 'user', u, 'v', 'doc', d)}; got = {d for d in D if w.check('...', 'user', u, 'v', 'doc', d)}; n += len(D); yes += len(want)
            if got != want: bad.append((sid, 'check', u, sorted(got ^ want)))
            if hasattr(w, '_forward_names') and w._forward_names('...', 'user', u, 'doc', 'v')[0] != want: bad.append((sid, 'what can X see', u))
        if hasattr(w, '_reverse_names'):
            for d in D:
                got, everyone, exc = w._reverse_names('v', 'doc', d, 'user', '...')
                if any((u in got or everyone and u not in exc) != O.check('...', 'user', u, 'v', 'doc', d) for u in U): bad.append((sid, 'who can see Y', d))
        return n, yes
    try:
        out['tables made by'] = old_library('make', facts); out['on'] = 'pg' if pg else 'sqlite'
        # step 1: create_all of a library that declares the index and has the new tables
        declared = Index(C.STAR_INDEX, Residue.__table__.c.store_id, Residue.__table__.c.relation, Residue.__table__.c.object_node_id, **ix)
        try:
            SQLModel.metadata.create_all(en); has = lambda e: sorted(x['name'] for x in inspect(e).get_indexes('zanzibar_residue')); out['the index after create_all'] = C.STAR_INDEX in has(en)
            fresh = base('b'); SQLModel.metadata.create_all(fresh); con = fresh.raw_connection()
            if C.star_index_fault(con.cursor(), pg): bad.append(('a database made afresh by create_all is refused', C.star_index_fault(con.cursor(), pg)))
            C.create(con.cursor(), pg, index=False); con.commit(); con.close()
        finally: Residue.__table__.indexes.discard(declared)
        con = en.raw_connection(); C.create(con.cursor(), pg, index=False); con.commit(); con.close()
        if not out['the index after create_all']: refused('after create_all alone')
        run(f'drop index if exists {C.STAR_INDEX}'); run(f'create index {C.STAR_INDEX} on zanzibar_residue (store_id, relation, object_node_id)'); refused('an index of that name on every residue'); run(f'drop index {C.STAR_INDEX}')
        run(f"create index {C.STAR_INDEX} on zanzibar_residue (relation, store_id, object_node_id) where stars <> '[]'"); refused('its columns in another order'); run(f'drop index {C.STAR_INDEX}')
        if pg:                                                      # a writer holds the table, the statement gives up: PostgreSQL keeps a broken index
            hold = en.connect(); hold.exec_driver_sql("update zanzibar_residue set version=version where id=(select min(id) from zanzibar_residue)"); con = en.raw_connection(); con.driver_connection.autocommit = True; cur = con.cursor()
            try: cur.execute("set statement_timeout='1500ms'"); cur.execute(C.STAR_INDEX_SQL['postgresql']); bad.append('the statement did not break off')
            except Exception as e: out['broken off'] = type(e).__name__
            finally: cur.execute('reset statement_timeout'); con.driver_connection.autocommit = False; con.close(); hold.rollback(); hold.close()
            refused('a statement broken off'); run(C.STAR_INDEX_SQL['postgresql']); refused('and run again, which skips it'); run(f'drop index concurrently {C.STAR_INDEX}')
        # step 2, the statement, twice
        q = C.STAR_INDEX_SQL['postgresql' if pg else 'sqlite']; t = time.time(); run(q); run(q)
        def shape(e):
            i = inspect(e); d = {}
            for t in sorted(i.get_table_names()):
                if t.startswith('zanzibar_'): d[t] = ([(c['name'], str(c['type']), c['nullable']) for c in i.get_columns(t)], sorted((x['name'], tuple(x['column_names']), bool(x['unique'])) for x in i.get_indexes(t)), i.get_pk_constraint(t)['constrained_columns'],
                                                  sorted((x['name'] or '', tuple(x['column_names'])) for x in i.get_unique_constraints(t)), sorted((tuple(x['constrained_columns']), x['referred_table']) for x in i.get_foreign_keys(t)))
            return d
        a, b = shape(en), shape(fresh); out['tables compared with a fresh database'] = len(b); diff = [t for t in a.keys() | b.keys() if a.get(t) != b.get(t)]
        if diff: bad.append(('the upgraded database differs from a fresh one', [(t, a.get(t), b.get(t)) for t in diff][:2]))
        # step 3, the move; the other store stays in today's rows
        move()
        with Session(en) as s:
            w = C.open_sets(s, 'moves', rs); out['checks, yes'] = answers('moves', facts, w); left = w.idx.reach().q('select count(*) from zanzibar_edge where store_id=?', ('moves',))[0][0]
            if left: bad.append(('edge rows left', left))
            got, wrong = content(s, 'moves', rs.schema_info.leaf_families); alone = create_engine('sqlite://'); SQLModel.metadata.create_all(alone); build_sets(alone, tx, frozenset(), facts)
            with Session(alone) as z:
                if got != content(z, 'i', rs.schema_info.leaf_families)[0] or wrong: bad.append(('moves', 'differs from its build alone', wrong))
            con = s.connection()                                    # and the lookup's own condition can use the index
            if pg: con.exec_driver_sql('set local enable_seqscan=off')
            plan = ' '.join(str(x) for x in con.exec_driver_sql(('explain ' if pg else 'explain query plan ') + "select x.neg from zanzibar_residue x where x.store_id='moves' and x.relation='v' and x.stars<>'[]'").all())
            if C.STAR_INDEX not in plan: bad.append(('not used', plan))
        more = [('...', 'user', 'u3', 'o', 'doc', 'new'), ('...', 'user', '*', 'o', 'doc', 'd2')]; more = [x for x in more if x not in facts]; old_library('add', more)       # the old library still writes the store that stayed
        with Session(en) as s: out['the store that stayed, written by the old library'] = answers('stays', facts + more, Store(s, 'stays'))
        run(f'drop index {C.STAR_INDEX}'); refused('the index dropped later')
        with Session(en) as s: answers('stays', facts + more, Store(s, 'stays'))      # today's rows need no index
        fresh.dispose()
    finally: en.dispose(); shutil.rmtree(tmp)
    out['wrong'] = bad; return out


NUMBER = "c.execute(\"select seq from sqlite_sequence where name='zanzibar_node'\"); last = c.fetchone()[0]"
def _swap(name, old, new):
    """Break one rule in closure_sets by its source text."""
    import inspect
    src = inspect.getsource(C)
    if src.count(old) != 1: raise SystemExit(f'{name}: the text to break occurs {src.count(old)} times')
    exec(compile(src.replace(old, new), C.__file__, 'exec'), C.__dict__)
    global REAL_DRAW; REAL_DRAW = C.Ids.draw                        # or the campaigns would put the unbroken one back


BREAKS = [   # name, text, replacement, how it is looked for
    ('path count lost when a row is packed again', "enc_in(r.S, r.D, r.P, r.Q)", "enc_in(r.S, r.D, [], r.Q)", 'writes'),
    ('direct count lost when a row is packed again', "enc_in(r.S, r.D, r.P, r.Q)", "enc_in(r.S, r.D, r.P, [])", 'writes'),
    ('removals reach only one of the two tables', "(add if v > 0 else cut)[(s, o >> OUT)]", "(add if v > 0 else defaultdict(int))[(s, o >> OUT)]", 'writes'),
    ('a check looks in the neighbouring chunk at a boundary', "(b := got.get((s, o >> OUT)))", "(b := got.get((s, o + 1 >> OUT)))", 'edge'),
    ('an empty row is kept', "if r.S: rows.append", "if True: rows.append", 'writes'),
    ('a removed node stays in its family', "for L, F in ((born, fa), (died, fc))", "for L, F in ((born, fa), ((), fc))", 'writes'),
    ('the builder numbers a node twice', "i = self.map[x - self.small_end] = self._new()", "i = self._new()", 'reads'),
    ('the builder numbers from 1, whatever was given out before', NUMBER, "last = self.drawn", 'numbers'),
    ('a write does not tell reach_where of a new chunk', "for f in L: D[(k[0]", "for f in L if D is down else (): D[(k[0]", 'writes'),
    ('a chunk that lost its last answer stays in reach_where', "for f in L: D[(k[0]", "for f in L if D is up else (): D[(k[0]", 'writes'),
    ('the builder leaves a relation out of reach_where', "if e[3]: W[s][e[3]] |= here", "if e[3]: W[s][e[3][:1]] |= here", 'reads'),
    ('who can see Y forgets the star of the relation', "T.update([i for i, in r.q(\"select id from zanzibar_node where", "T.update([0 for i, in r.q(\"select id from zanzibar_node where", 'wide'),
    ('build and open do not ask for the residue index', "    if fault:\n", "    if False:\n", 'upgrade'),
    ('the refusal looks at the name of the index only', "else 'has another definition'\n    cur.execute", "else None\n    cur.execute", 'upgrade-pg'),
    ('the same on SQLite', "+ want else 'has another definition'", "+ want else None", 'upgrade'),
    ('an index that was not finished is accepted', "if not x[0]: return", "if False: return", 'upgrade-pg'),
    ('the builder forgets small audience differences', "for s in S ^ c.base[j][0]: c.xor[s] ^= bit", "pass", 'reads'),
    ('the builder drops the bridge count above 1', "if len(pl) > 1: ", "if False: ", 'reads'),
    ('a lookup ignores who is excluded', "if sub is None or sub not in json.loads(neg) or sub in json.loads(upos): names.add(name)", "names.add(name)", 'reads'),
]


def edge():
    """Ids on both sides of every boundary of a row, through apply and back."""
    en = create_engine('sqlite://'); SQLModel.metadata.create_all(en); bad = []
    with en.begin() as c:
        C.create(c.connection.cursor(), False); x = C.Reach(c, 'i', ()); ids = [1, 4095, 4096, 4097, 8191, 8192, 65535, 65536, 65537, 131071, 131072]
        for s in ids: x.apply({(s, o): (0, 1 + (s + o) % 3) for o in ids if (s ^ o) & 1})
        for s in ids:
            for o in ids:
                w = (s ^ o) & 1
                if x.has([(s, o)]) != bool(w) or x.get(s, o)[1] != (1 + (s + o) % 3 if w else 0): bad.append((s, o))
            if x.out(s) != [o for o in ids if (s ^ o) & 1] or sorted(x.into(s)) != [o for o in ids if (s ^ o) & 1]: bad.append(('side', s))
        for s in ids: x.apply({(s, o): (0, -1 - (s + o) % 3) for o in ids if (s ^ o) & 1})
        if x.everything(True)[0] or x.q('select count(*) from zanzibar_reach_out')[0][0]: bad.append('not empty')
    return bad


def wide():
    """An object that more than 900 subjects reach, of several relations and with a star: who can see it, for each relation."""
    C.row_sizes(); C.Ids.draw = REAL_DRAW; tx = 'model\n  schema 1.1\ntype user\ntype team\n  relations\n    define m: [user]\ntype doc\n  relations\n    define o: [user, user:*, team#m]\n    define v: o\n'; bad = []
    rows = [('...', 'user', f'u{i}', 'o', 'doc', 'd') for i in range(3000)] + [('m', 'team', f't{i}', 'o', 'doc', 'd') for i in range(700)] + [('...', 'user', '*', 'o', 'doc', 'd'), ('m', 'team', 't1', 'o', 'doc', 'e')]
    en = create_engine('sqlite://'); SQLModel.metadata.create_all(en); rs, _, _ = build_sets(en, tx, frozenset(), rows)
    with Session(en) as s:
        w = C.open_sets(s, 'i', rs); w._reflexive_reads = False
        for o in 'de':
            for t, p in (('user', '...'), ('team', 'm')):
                want = {x[2] for x in rows if (x[1], x[0], x[5]) == (t, p, o) and x[2] != '*'}; star = o == 'd' and t == 'user'; got = w._reverse_names('v', 'doc', o, t, p)
                if got[0] != want or bool(got[1]) != star: bad.append((o, t, len(got[0]), len(want), got[1]))
    return {'wrong': bad}


def sabotage(url=None):
    import subprocess
    here = lambda *a: subprocess.run([sys.executable, '-m', 'benchmarks.closure_sets_check', *a], capture_output=True, text=True, cwd=ROOT)
    for k in [-1, *range(len(BREAKS))]:
        r = here('broken', str(k), *[url] * bool(url)); print((['nothing broken'] + [b[0] for b in BREAKS])[k + 1], '->', (r.stdout.strip().splitlines() or [r.stderr[-300:]])[-1][:330], flush=True)
    if url:
        for lk in (True, False): print('two writers, store lock', 'held' if lk else 'REMOVED', '->', race(url, locked=lk), flush=True)


def broken(k, url=None):
    how = None
    if k >= 0: n, a, b, how = BREAKS[k]; _swap(n, a, b)
    out = []
    if how == 'upgrade-pg' and not url: return print('needs a PostgreSQL server')
    for g, fn in (('numbers', numbers), ('wide', wide), ('upgrade', upgrade), ('upgrade-pg', lambda: upgrade(None, url) if url else {'wrong': []})):
        if how in (None, g): x = fn()['wrong']; out.append((g, 'RED ' + str(x[:3])[:300] if x else 'green'))
    if how in ('numbers', 'wide', 'upgrade', 'upgrade-pg'): return print(out)
    if how in (None, 'edge'): x = edge(); out.append(('boundaries', 'RED ' + str(x[:4]) if x else 'green'))
    if how != 'edge':
        for what in ('reads', 'writes') if how is None else (how,):
            red = None; tot = 0
            for fam, a, b in (('corpora', 0, 1), ('rand', 0, 25), ('bsb', 0, 25), ('rec', 0, 15)) if how else (('rand', 0, 6), ('bsb', 0, 6)):
                c, st, bad = campaign(what, fam, a, b, stop=True, quiet=True); tot += c['equal'] + c['DIFFERENT']
                if bad or any('ERROR' in x for x in c): red = str(bad or dict(c))[:220]; break
            out.append((what, f'RED on world {tot}: {red}' if red else f'green on {tot} worlds'))
    print(out)


if __name__ == '__main__':
    REAL = '--sizes' in sys.argv; sys.argv = [x for x in sys.argv if x != '--sizes']
    if sys.argv[1] in ('reads', 'writes'):
        a, b = (int(sys.argv[3]), int(sys.argv[4])) if len(sys.argv) > 4 else (0, 1)
        c, st, _ = campaign(sys.argv[1], sys.argv[2], a, b, sys.argv[5] if len(sys.argv) > 5 else None, real=REAL); print(sys.argv[1:5], dict(c), dict(st), flush=True)
    elif sys.argv[1] == 'numbers': print(numbers(*sys.argv[2:]))
    elif sys.argv[1] == 'upgrade': print(upgrade(None if sys.argv[2] == '-' else sys.argv[2], *sys.argv[3:]))
    elif sys.argv[1] == 'wide': print(wide())
    elif sys.argv[1] == 'race': print(race(sys.argv[2])); print(race(sys.argv[2], locked=False))
    elif sys.argv[1] == 'sabotage': sabotage(*sys.argv[2:])
    elif sys.argv[1] == 'broken': broken(int(sys.argv[2]), *sys.argv[3:])
    elif sys.argv[1] == 'edge': print(edge() or 'boundaries equal')
