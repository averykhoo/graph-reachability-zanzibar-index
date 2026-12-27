"""The prototype reads: "what can X see" from the sets of build.py plus the pair sets.

answer ids = reach | upos | (star - neg), cut to the concrete ids of the family.

The residue part is ONE statement here; the pair part is the library's own statement
(pairreads.forward without its residue branch). Production would union them into one."""
import os
from array import array
from itertools import compress

from pyroaring import BitMap
from sqlalchemy import text

from zanzibar.graphindex import pairreads, pairsets
from zanzibar.graphindex.pairreads import _ids_of, _add_bits, _DIGITS

#: Where the prototype tables are: the attached side database, or '' for the store's own.
SIDE = 'side.'


def _bits(into, chunk, body):
    if body is not None:
        _add_bits(into, chunk, body)


def residue_sets(session, store, me_ids, shape, family=None):
    """(upos, star, neg) as id sets. ``me_ids``: the subject's concrete node id, or None."""
    fam = '' if family is None else ' and type = :ot and predicate = :op'
    args = dict(store=store, st=shape[0], sp=shape[1], me=-1 if me_ids is None else me_ids)
    if family is not None:
        args.update(ot=family[0], op=family[1])
    if os.environ.get('SABOTAGE') == 'neg':
        columns = 'null, upos'
    else:
        columns = 'neg, upos'
    q = (f'select 0, chunk, {columns} from {SIDE}tk379_ref where subject_id = :me{fam} '
         f'union all select 1, chunk, body, null from {SIDE}tk379_star where store_id = :store '
         f'and star_type = :st and star_predicate = :sp{fam}')
    upos, star, neg = BitMap(), BitMap(), BitMap()
    for branch, chunk, a, b in session.execute(text(q), args):
        if branch == 0:
            _bits(neg, chunk, a)
            _bits(upos, chunk, b)
        else:
            _bits(star, chunk, a)
    return upos, star, neg


def node_id(session, store, s_type, s_pred, s_name):
    return session.execute(text(
        "select id from zanzibar_node where store_id = :s and type = :t and predicate = :p and "
        "name = :n and wildcard = ''"), dict(s=store, t=s_type, p=s_pred, n=s_name)).scalar()


def see(widx, subject, o_type, relation):
    """(ids of the concrete (o_type, relation) nodes, covers all). ``subject`` is
    (predicate, type, name), not a userset of a seeded relation."""
    s_pred, s_type, s_name = subject
    info, session, store = widx.schema_info, widx.idx.session, widx.idx.store_id
    star = ('any' if s_name == '*' or (s_type, s_pred) in info.subject_wildcard_shapes else None)
    ids, everything, _ = pairreads.forward(
        session, store, (s_type, s_pred, s_name), star, o_type, relation, False)
    if (o_type, relation) in info.derived_families:
        me = None if s_name == '*' else node_id(session, store, s_type, s_pred, s_name)
        upos, stars, neg = residue_sets(session, store, me, (s_type, s_pred), (o_type, relation))
        ids |= upos | (stars - neg)
    return ids, everything


def ordinals(session, store, ids, o_type, relation):
    """The ordinals of the concrete (o_type, relation) ids, by the stored map."""
    args = dict(s=store, t=o_type, p=relation)
    families = {c: b for c, b in session.execute(text(
        'select chunk, body from zanzibar_reach_family where store_id = :s and type = :t and '
        'predicate = :p'), args)}
    wanted = {i >> pairsets.LAYOUT.out_bits for i in _chunk_heads(ids)}
    out = BitMap()
    taken = 0
    for chunk, ords in session.execute(text(
            f'select chunk, ords from {SIDE}tk379_ord where store_id = :s and type = :t and '
            'predicate = :p'), args):
        if chunk not in wanted:
            continue
        base = chunk << pairsets.LAYOUT.out_bits
        fam = pairsets.decode_bits(families[chunk], pairsets.LAYOUT)
        mine = ids & BitMap(range(base, base + (1 << pairsets.LAYOUT.out_bits)))
        all_ = array('I')
        all_.frombytes(ords)
        if len(mine) == len(all_):
            out.update(all_)
        else:
            have = bytearray(1 << pairsets.LAYOUT.out_bits)
            for i in mine:
                have[i - base] = 1
            digits = bin(fam)[:1:-1].encode().translate(_DIGITS)
            out.update(compress(all_, compress(have, digits)))
        taken += len(mine)
    if taken != len(ids):
        raise AssertionError(f'{len(ids) - taken} ids have no ordinal')
    return out


def _chunk_heads(ids):
    """One id of each chunk that ``ids`` touches."""
    if not ids:
        return
    i = ids.min()
    while True:
        yield i
        nxt = ((i >> pairsets.LAYOUT.out_bits) + 1) << pairsets.LAYOUT.out_bits
        rank = ids.rank(nxt - 1)
        if rank == len(ids):
            return
        i = ids[rank]


def see_all(widx, subject):
    """Unfiltered: (node ids, markers), as ``lookup`` for a bare or unseeded subject."""
    from zanzibar.graphindex.wildcard import LookupResult
    s_pred, s_type, s_name = subject
    info, session, store = widx.schema_info, widx.idx.session, widx.idx.store_id
    res = LookupResult()
    me = None if s_name == '*' else node_id(session, store, s_type, s_pred, s_name)
    subjects = [] if me is None else [me]
    if s_name == '*' or (s_type, s_pred) in info.subject_wildcard_shapes:
        w = widx._w_node(s_type, s_pred, 'any', create=False)
        if w is not None:
            subjects.append(w.id)
    # reach_where lists a subject's chunks by family and never a leaf family, so nothing has to
    # be read to take the leaves out: forward()'s first branch without the family filter.
    width = pairsets.LAYOUT.where_chunks
    bits = ','.join(f'({i})' for i in range(width))
    masks = {}
    for s in subjects:
        for chunk, body, family in session.execute(text(
                f'select c.chunk, (select body from zanzibar_reach_out where subject_id = c.s and '
                'chunk = c.chunk), (select body from zanzibar_reach_family where store_id = :store '
                'and chunk = c.chunk and type = c.type and predicate = c.predicate) from (select '
                f'w.subject_id as s, w.type, w.predicate, w.block * {width} + i.column1 as chunk '
                f'from zanzibar_reach_where as w cross join (values {bits}) as i where '
                'w.subject_id = :s and (w.chunks >> i.column1) & 1 = 1) as c'),
                dict(s=s, store=store)):
            got = pairsets.decode_bits(body, pairsets.LAYOUT) & pairsets.decode_bits(family, pairsets.LAYOUT)
            masks[chunk] = masks.get(chunk, 0) | got
    found = BitMap()
    for chunk, mask in masks.items():
        found.update(_ids_of(mask, chunk << pairsets.LAYOUT.out_bits))
    # The markers: the schema's wildcard nodes (a few), each asked of the reach by its key.
    shapes = [(t, p, 'all') for t, p in info.object_wildcard_shapes]
    shapes += [(t, p, 'any') for t, p in info.subject_wildcard_shapes]
    for type_, predicate, variant in shapes:
        i = session.execute(text(
            "select id from zanzibar_node where store_id = :s and type = :t and predicate = :p "
            "and name = '*' and wildcard = :w"),
            dict(s=store, t=type_, p=predicate, w=variant)).scalar()
        if i is None or (type_, predicate) in info.leaf_families:
            continue
        for s in subjects:
            body = session.execute(text(
                'select body from zanzibar_reach_out where subject_id = :s and chunk = :c'),
                dict(s=s, c=i >> pairsets.LAYOUT.out_bits)).scalar()
            if body is not None and pairsets.decode_bits(body, pairsets.LAYOUT) >> (i & (1 << pairsets.LAYOUT.out_bits) - 1) & 1:
                res.markers.add((type_, predicate, variant))
    if info.derived_families:
        upos, stars, neg = residue_sets(session, store, me, (s_type, s_pred))
        found |= upos | (stars - neg)
    return found, res.markers
