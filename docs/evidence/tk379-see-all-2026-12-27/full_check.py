"""Full-size answers of the prototype against today's library on the same database, in full.
usage: full_check.py SIDE [SUBJECTS]   (SABOTAGE=neg must turn it red)
"What can X see" of one shape is the library's own _forward_names. Unfiltered, the library's
lookup needs 5.5 GB, so it is taken in two parts: its own code with no derived family for the
pairs, and its residue predicate (_collect_residue_memberships) over the rows a few at a time."""
import dataclasses, functools, random, sys, time
from common import *
from proto import see, see_all, node_id, ordinals
from zanzibar.graphindex import pairreads
from zanzibar.graphindex.wildcard import LookupResult

with Session(engine(sys.argv[1])) as s:
    widx, _ = open_graph_index(s, STORE)
    widx.idx.sets_form = True
    typical, heavy, least = people(s)
    r = random.Random(3)
    everyone = [n for n, in s.execute(text(
        "select name from zanzibar_node where store_id = :s and type = 'user' and "
        "predicate = '...' and wildcard = ''"), {'s': STORE})]
    users = [typical, heavy, least, 'nobody', *r.sample(everyone, 2)]
    subjects = [('...', 'user', u) for u in users] + [('...', 'user', '*'),
                                                     ('...', 'anonymous', 'a1')]
    # someone a security level blocks on a public ticket, so an exclusion is at stake
    row = s.execute(text(
        "select r.neg, r.object_node_id from zanzibar_residue r where r.neg != '[]' limit 1")).one()
    blocked = s.execute(text('select name, type from zanzibar_node where id = :i'),
                        {'i': json.loads(row[0])[0]}).one()
    subjects.append(('...', blocked[1], blocked[0]))
    shapes = [('ticket', 'can_view'), ('ticket', 'browse'), ('ticket', 'level_blocked'),
              ('project', 'viewer')]
    for subject in subjects:
        for ot, rel in shapes:
            t = time.time()
            want, everything = widx._forward_names(*subject, ot, rel)
            ids, got_all = see(widx, subject, ot, rel)
            names, gone = pairreads.names_of(s, STORE, ids, ot, rel)
            ok = names == want and got_all == everything and not gone
            extra = ''
            if ok and subject[2] in (typical, blocked[0]):
                o = set(ordinals(s, STORE, ids, ot, rel))
                lib = widx.lookup_bitmap(*subject, object_type=ot, relation=rel)
                ok, extra = o == set(lib.bitmap()), ' ordinals=bitmap'
            print(subject, ot, rel, len(want), 'same' if ok else
                  f'DIFFERENT +{len(names - want)} -{len(want - names)}', extra,
                  round(time.time() - t, 1), flush=True)
            if not ok:
                sys.exit(1)
            del want, ids, names
        if subject[2] not in (typical, 'nobody', blocked[0]):
            continue
        plain = widx.schema_info
        widx.schema_info = dataclasses.replace(plain, derived_families=frozenset())
        lib = widx._lookup(subject[0], subject[1], subject[2])
        widx.schema_info = plain
        me = None if subject[2] == '*' else node_id(s, STORE, subject[1], subject[0], subject[2])
        want = [subject[1], subject[0]]
        loads = functools.lru_cache(maxsize=4096)(json.loads)
        for oid, stars, neg, upos in s.execute(text(
                'select object_node_id, stars, neg, upos from zanzibar_residue where '
                'store_id = :s'), {'s': STORE}):
            if want in loads(stars):
                if me is not None and me in loads(neg) and me not in loads(upos):
                    continue
                lib.node_ids.add(oid)
            elif me is not None and me in loads(upos):
                lib.node_ids.add(oid)
        found, markers = see_all(widx, subject)
        same = set(found) == lib.node_ids and markers == lib.markers
        print(subject, 'UNFILTERED', len(lib.node_ids), 'same' if same else 'DIFFERENT',
              flush=True)
        if not same:
            sys.exit(1)
        del lib, found
    print('peak MB', status_mb('VmHWM'))
