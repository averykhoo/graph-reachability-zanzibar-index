"""Gains that need no new table, one per process.
usage: cheap.py WHO {names|names-stars|map-join|map-ids|map-cache|bitmap-stars|all-stars}"""
import sys
from array import array
from common import *
from proto import see, see_all, _bits
from zanzibar.graphindex import pairreads

who, what = sys.argv[1], sys.argv[2]
# For a bare subject a residue grants only through a star: upos holds usersets alone.
real = pairreads._run


def stars_only(session, store_id, sql, **kw):
    return real(session, store_id,
                sql.replace("(r.stars != '[]' or r.upos != '[]')", "r.stars != '[]'"), **kw)


JOIN = ('select n.id, e.ordinal from zanzibar_node as n join zanzibar_index_entity as e on '
        'e.store_id = n.store_id and e.type = n.type and e.name = n.name where n.store_id = :s '
        "and n.type = :t and n.predicate = :p and n.wildcard = ''")

with Session(engine()) as s:
    widx, _ = open_graph_index(s, STORE)
    widx.idx.sets_form = True
    typical, heavy, least = people(s)
    name = {'typical': typical, 'heavy': heavy, 'small': least}.get(who, who)
    widx.check('...', 'user', 'nobody', VIEW, TICKET, '1')
    if 'stars' in what:
        pairreads._run = stars_only
    args = dict(s=STORE, t=TICKET, p=VIEW)
    parts = {}

    def timed(label, f):
        t = time.perf_counter()
        v = f()
        parts.setdefault(label, []).append(round(time.perf_counter() - t, 3))
        return v

    if what == 'cheap-bitmap':
        # today's tables end to end: residue rows with a star only, carrying the node id and not
        # the name, and one join from node ids to ordinals. No name is built.
        from pyroaring import BitMap

        def by_id(session, store_id, sql, **kw):
            return stars_only(session, store_id,
                              sql.replace('null, null, n.name,', 'null, null, n.id,'), **kw)
        pairreads._run = by_id

        def work():
            star = ('any' if ('user', '...') in widx.schema_info.subject_wildcard_shapes else None)
            ids, _, residues = pairreads.forward(s, STORE, ('user', '...', name), star, TICKET,
                                                 VIEW, True)
            ids |= BitMap(widx._granted_by_residues('user', '...', residues))
            del residues
            return len(BitMap(o for i, o in s.execute(text(JOIN), args) if i in ids))
        n, cost = measured(work, 3)
        print(json.dumps(dict(who=who, what=what, size=n, **cost)))
        sys.exit()
    if what.startswith('map'):
        # the ids are got beforehand (the prototype's way is not used: today's forward, names)
        star = 'any'
        star = 'any' if ('user', '...') in widx.schema_info.subject_wildcard_shapes else None
        from pyroaring import BitMap
        ids, _, residues = pairreads.forward(s, STORE, ('user', '...', name), star, TICKET, VIEW,
                                             True)
        want = ['user', '...']
        granted = {n for n, st, neg, up, sid in residues
                   if want in json.loads(st) and (sid is None or sid not in json.loads(neg))}
        del residues
        got = s.execute(text(
            "select id from zanzibar_node where store_id = :s and predicate = :p and type = :t "
            "and wildcard = '' and name in (select value from json_each(:n))"),
            dict(args, n=json.dumps(sorted(granted))))
        ids |= BitMap(i for i, in got)
        del granted
        if what == 'map-join':
            def work():
                return len(BitMap(o for i, o in s.execute(text(JOIN), args) if i in ids))
        elif what == 'map-ids':
            def work():
                out, it = BitMap(), list(ids)
                q = JOIN.replace("n.store_id = :s and n.type = :t and n.predicate = :p and "
                                 "n.wildcard = ''", 'n.id in (select value from json_each(:ids))')
                out.update(o for _, o in s.execute(text(q), dict(ids=json.dumps(it))))
                return len(out)
        else:
            cache = {}

            def work():
                from itertools import compress
                if not cache:
                    nodes, ords = BitMap(), array('I')
                    t = time.perf_counter()
                    for i, o in s.execute(text(JOIN + ' order by n.id'), args):
                        nodes.add(i)
                        ords.append(o)
                    parts['cold load'] = round(time.perf_counter() - t, 2)
                    parts['cache MB'] = round((ords.itemsize * len(ords)
                                               + len(nodes.serialize())) / 1e6, 1)
                    cache['v'] = nodes, ords
                nodes, ords = cache['v']
                sel = bytearray(len(nodes))
                for i in nodes - ids:      # few are missing: mark what to leave out
                    sel[nodes.rank(i) - 1] = 1
                return len(BitMap(compress(ords, sel.translate(bytes([1, 0]) + bytes(254)))))
    elif what == 'all-stars':
        from zanzibar.graphindex.wildcard import LookupResult

        def work():
            # today's residue walk, columns only and only the rows that can grant a bare subject
            found = set()
            me = None
            from proto import node_id
            me = node_id(s, STORE, 'user', '...', name)
            loads = __import__('functools').lru_cache(maxsize=1024)(json.loads)
            for oid, st, neg in s.execute(text(
                    "select object_node_id, stars, neg from zanzibar_residue where store_id = :s "
                    "and stars != '[]'"), {'s': STORE}):
                if ['user', '...'] in loads(st) and me not in loads(neg):
                    found.add(oid)
            return len(found)
    elif what == 'all-cheap':
        # the whole unfiltered answer on today's tables, as the set of ids lookup returns
        import dataclasses, functools
        from proto import see_all, node_id

        def work():
            plain = widx.schema_info
            widx.schema_info = dataclasses.replace(plain, derived_families=frozenset())
            found, _ = see_all(widx, ('...', 'user', name))
            widx.schema_info = plain
            ids = set(found)
            me = node_id(s, STORE, 'user', '...', name)
            loads = functools.lru_cache(maxsize=1024)(json.loads)
            for oid, st, neg in s.execute(text(
                    "select object_node_id, stars, neg from zanzibar_residue where store_id = :s "
                    "and stars != '[]'"), {'s': STORE}):
                if ['user', '...'] in loads(st) and me not in loads(neg):
                    ids.add(oid)
            return len(ids)
    elif what == 'bitmap-stars':
        def work():
            return len(widx.lookup_bitmap('...', 'user', name, object_type=TICKET,
                                          relation=VIEW).bitmap())
    else:
        def work():
            return len(widx._forward_names('...', 'user', name, TICKET, VIEW)[0])
    n, cost = measured(work, 3 if what.startswith('map') else 1)
    print(json.dumps(dict(who=who, what=what, size=n, **cost, parts=parts)))
