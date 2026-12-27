"""Build the prototype tables into a side database from the real (read-only) store.

  tk379_ref   (subject_id, type, predicate, chunk, neg, upos)   objects naming the subject
  tk379_star  (store_id, type, predicate, star_type, star_predicate, chunk, body)
  tk379_ord   (store_id, type, predicate, chunk, ords)          ordinals along the family bits

usage: build.py OUT.db"""
import sqlite3, sys, time, zlib
from array import array
from collections import defaultdict
from pyroaring import BitMap
from common import *
from zanzibar.graphindex import pairsets



def chunks_of(ids):
    """(chunk, mask) of an ascending iterable of ids."""
    bits, low = pairsets.LAYOUT.out_bits, (1 << pairsets.LAYOUT.out_bits) - 1
    cur, mask = None, 0
    for i in ids:
        c = i >> bits
        if c != cur:
            if cur is not None:
                yield cur, mask
            cur, mask = c, 0
        mask |= 1 << (i & low)
    if cur is not None:
        yield cur, mask


FAMILIES_ASKED = (('ticket', 'can_view'), ('ticket', 'browse'), ('ticket', 'level_blocked'),
                  ('project', 'viewer'))


def fill(src, out, STORE=STORE, families=FAMILIES_ASKED):
    out.executescript('''
        create table tk379_ref (subject_id integer, type text, predicate text, chunk integer,
      neg blob, upos blob, primary key (subject_id, type, predicate, chunk)) without rowid;
    create table tk379_star (store_id text, type text, predicate text, star_type text,
      star_predicate text, chunk integer, body blob,
      primary key (store_id, star_type, star_predicate, type, predicate, chunk)) without rowid;
    create table tk379_ord (store_id text, type text, predicate text, chunk integer, ords blob,
      primary key (store_id, type, predicate, chunk)) without rowid;
    ''')
    t0 = time.time()
    neg, upos = defaultdict(lambda: array('I')), defaultdict(lambda: array('I'))
    star = defaultdict(lambda: array('I'))
    rows = 0
    for oid, type_, pred, stars, n, u in src.execute(
            'select r.object_node_id, n.type, n.predicate, r.stars, r.neg, r.upos from '
            'zanzibar_residue r join zanzibar_node n on n.id = r.object_node_id '
            'where r.store_id = ? order by r.object_node_id', (STORE,)):
        rows += 1
        if stars != '[]':
            for st, sp in json.loads(stars):
                star[type_, pred, st, sp].append(oid)
        if n != '[]':
            for s in json.loads(n):
                neg[s, type_, pred].append(oid)
        if u != '[]':
            for s in json.loads(u):
                upos[s, type_, pred].append(oid)
    t1 = time.time()
    print('read', rows, 'residues', round(t1 - t0, 1), 's', flush=True)


    def ref_rows():
        for key in sorted(neg.keys() | upos.keys()):
            both = defaultdict(lambda: [None, None])
            for k, side in enumerate((neg, upos)):
                for chunk, mask in chunks_of(side.get(key, ())):
                    both[chunk][k] = pairsets.encode_bits(mask, pairsets.LAYOUT)
            for chunk, (a, b) in sorted(both.items()):
                yield (*key, chunk, a, b)


    out.executemany('insert into tk379_ref values (?,?,?,?,?,?)', ref_rows())
    out.executemany('insert into tk379_star values (?,?,?,?,?,?,?)', (
        (STORE, *key, chunk, pairsets.encode_bits(mask, pairsets.LAYOUT))
        for key, ids in sorted(star.items()) for chunk, mask in chunks_of(ids)))
    out.commit()
    t2 = time.time()
    print('ref+star written', round(t2 - t1, 1), 's', flush=True)

    # Ordinals along the family bits, for the families asked about here.
    ordinal = {(t, n): o for t, n, o in src.execute(
        'select type, name, ordinal from zanzibar_index_entity where store_id = ?', (STORE,))}
    for type_, pred in families:
        ids = array('I'); ords = array('I')
        for i, name in src.execute(
                "select id, name from zanzibar_node where store_id = ? and predicate = ? and type = ? "
                "and wildcard = '' order by id", (STORE, pred, type_)):
            ids.append(i); ords.append(ordinal[type_, name])
        k = 0
        batch = []
        for chunk, mask in chunks_of(ids):
            n = mask.bit_count()
            batch.append((STORE, type_, pred, chunk, ords[k:k + n].tobytes()))
            k += n
        out.executemany('insert into tk379_ord values (?,?,?,?,?)', batch)
        print('ord', type_, pred, len(ids), len(batch), flush=True)
    out.commit()
    print('ord written', round(time.time() - t2, 1), 's')
    for t in ('tk379_ref', 'tk379_star', 'tk379_ord'):
        n, b = out.execute(f'select count(*), sum(pgsize) from dbstat where name = ?', (t,)).fetchone() \
            if False else (out.execute(f'select count(*) from {t}').fetchone()[0], None)
        try:
            b = out.execute('select sum(pgsize) from dbstat where name = ?', (t,)).fetchone()[0]
        except sqlite3.OperationalError as e:
            b = str(e)
        print(t, n, 'rows', b, 'bytes')
    for t, cols in (('tk379_ref', ('neg', 'upos')), ('tk379_star', ('body',)), ('tk379_ord', ('ords',))):
        for c in cols:
            print(t, c, 'body bytes', out.execute(f'select sum(length({c})) from {t}').fetchone()[0])
    print('peak MB', status_mb('VmHWM'))


if __name__ == '__main__':
    out = sqlite3.connect(sys.argv[1])
    out.execute('pragma journal_mode=off')
    out.execute('pragma synchronous=off')
    fill(connect(), out)
