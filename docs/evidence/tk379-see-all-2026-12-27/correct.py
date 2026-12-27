"""Prototype answers against today's library and tests/oracle.py, on random worlds.
usage: correct.py SEEDS   (SABOTAGE=neg drops the exclusions and must turn it red)"""
import os, sqlite3, sys, tempfile, warnings, time
from collections import Counter
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlmodel import Session, SQLModel

warnings.simplefilter('ignore')
import tests.test_tk369_pair_reads as t369
from tests.test_tk28_streaming_build import FAMILIES, U, world
from zanzibar.graphindex import pairreads, pairsets
import build, proto

proto.SIDE = ''
t369.ASKED = 100_000

#: Stars with exclusions, nested booleans, userset grants and userset exclusions, in one schema.
HAND = '''
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define viewer: [user, user:*, group#member]
    define editor: [user, group#member]
    define banned: [user, group#member]
    define flagged: [user, user:*]
    define muted: flagged but not editor
    define can_view: (viewer or editor) but not banned
    define can_edit: (editor and can_view) but not muted
'''


def hand(seed):
    import random
    r = random.Random(seed)
    facts = []
    users, docs, groups = [f'u{i}' for i in range(5)], [f'd{i}' for i in range(30)], ['g1', 'g2']
    for u in users:
        for g in groups:
            if r.random() < .4:
                facts.append(('...', 'user', u, 'member', 'group', g))
    for d in docs:
        for rel in ('viewer', 'editor', 'banned', 'flagged'):
            if rel in ('viewer', 'flagged') and r.random() < .5:
                facts.append(('...', 'user', '*', rel, 'doc', d))
            if r.random() < .5:
                facts.append(('...', 'user', r.choice(users), rel, 'doc', d))
            if rel != 'flagged' and r.random() < .25:
                facts.append(('member', 'group', r.choice(groups), rel, 'doc', d))
    return HAND, set(), facts


def norm(found, markers):
    return sorted(found), sorted(markers)


def compare(w, seen, reflexive):
    s, widx = w.session, w.sets
    if not reflexive:
        widx._reflexive_reads = False
    for sp, st, sn in w.subjects:
        seeded = widx._reflexive_reads and sp != '...' and sn != '*' and (st, sp) in widx._seed_index
        if seeded:
            continue            # the public path does not read residues for these
        subject = (sp, st, sn)
        if not (st, sp) in widx.schema_info.leaf_families:
            lib = widx.lookup(*subject)
            got_ids, got_markers = proto.see_all(widx, subject)
            assert set(got_ids) == lib.node_ids and got_markers == lib.markers, (
                'all', subject, reflexive, sorted(set(got_ids) ^ lib.node_ids), got_markers, lib.markers)
            assert not lib.implicit_keys
            seen['unfiltered'] += 1
            seen['unfiltered ids'] += len(lib.node_ids)
        for ot, rel in sorted(w.ast):
            want = widx._forward_names(sp, st, sn, ot, rel)
            ids, everything = proto.see(widx, subject, ot, rel)
            names, gone = pairreads.names_of(s, 'sets', ids, ot, rel)
            assert (names, everything) == want and not gone, (
                'one', subject, ot, rel, reflexive, 'extra', sorted(names - want[0]),
                'missing', sorted(want[0] - names))
            seen['filtered'] += 1
            seen['names'] += len(names)
            if (ot, rel) in widx.schema_info.derived_families:
                ords = proto.ordinals(s, 'sets', ids, ot, rel)
                assert set(ords) == {o for n, o in s.execute(text(
                    "select name, ordinal from zanzibar_index_entity where store_id='sets' and "
                    "type=:t"), {'t': ot}) if n in names}
            if reflexive and sn != '*':
                for name in sorted({n for _, t, n in w.objects if t == ot and n != '*'}):
                    assert (everything or name in names) is w.oc(sp, st, sn, rel, ot, name), (
                        'oracle', subject, ot, rel, name)
                    seen['oracle'] += 1


def main(seeds):
    seen = Counter()
    drawn = [(f'hand/{i}', hand(i)) for i in range(seeds)]
    for family in FAMILIES:
        got = (x for x in (world(family, n) for n in range(10 * seeds)) if x is not None)
        drawn += [(f'{family}/{i}', x) for i, x in zip(range(seeds), got)]
    start = time.time()
    for n, (label, d) in enumerate(drawn):
        with tempfile.TemporaryDirectory(dir='/var/tmp/tk379') as tmp, \
                __import__('pytest').MonkeyPatch.context() as patch:
            if n % 3:
                t369._small(patch, tiny=n % 3 == 1)
            path = f'{tmp}/w.db'
            eng = create_engine(f'sqlite:///{path}')
            SQLModel.metadata.create_all(eng)
            with Session(eng) as s:
                w = t369.World(s, d, n)
                s.commit()
                raw = sqlite3.connect(path)
                types = sorted(w.ast)
                build.fill(raw, raw, 'sets', types)
                raw.close()
                for st, ne, up in s.execute(text(
                        "select stars, neg, upos from zanzibar_residue where store_id='sets'")):
                    seen['residues'] += 1
                    seen['with stars'] += st != '[]'
                    seen['with neg'] += ne != '[]'
                    seen['with upos'] += up != '[]'
                try:
                    compare(w, seen, True)
                    compare(w, seen, False)
                except AssertionError as e:
                    print('RED in', label, str(e)[:400])
                    return 1
            eng.dispose()
        seen['worlds'] += 1
    print('GREEN', dict(seen), round(time.time() - start), 's')
    return 0


if __name__ == '__main__':
    sys.exit(main(int(sys.argv[1])))
