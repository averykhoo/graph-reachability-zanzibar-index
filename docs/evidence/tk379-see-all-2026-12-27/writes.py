"""Sizes today and in the new form, and what one residue change must rewrite (from the data).
usage: writes.py SIDE"""
import sys, time
from collections import defaultdict
from common import *

c = connect(sys.argv[1])
names = [n for n, in c.execute("select name from sqlite_master where tbl_name in "
         "('zanzibar_residue','zanzibar_residue_ref')")]
for n in names:
    print(n, round(c.execute('select sum(pgsize) from dbstat where name = ?', (n,)).fetchone()[0] / 1e6, 1), 'MB')
for n in ('tk379_ref', 'tk379_star', 'tk379_ord'):
    print(n, round(c.execute('select sum(pgsize) from side.dbstat where name = ?', (n,)).fetchone()[0] / 1e6, 1) if 0 else '')
# widest: the project with the most tickets whose residue has a star (public -> private)
project = dict(c.execute("select object_name, subject_name from zanzibar_relation_tuple where "
                         "store_id = 's' and object_type = 'ticket' and relation = 'project'"))
per = defaultdict(lambda: defaultdict(list))
for oid, pred, name, stars, neg, upos in c.execute(
        "select r.object_node_id, n.predicate, n.name, r.stars, r.neg, r.upos from zanzibar_residue r "
        "join zanzibar_node n on n.id = r.object_node_id where r.stars != '[]' and n.type = 'ticket'"):
    per[project[name]][pred].append((oid, len(stars) + len(neg) + len(upos),
                                     0 if neg == '[]' else neg.count(',') + 1, upos != '[]'))
p = max(per, key=lambda k: sum(map(len, per[k].values())))
rows = {k: len(v) for k, v in per[p].items()}
print('widest public project', p, 'residues with a star by relation', rows)
total = 0
for pred, v in per[p].items():
    ids = [x[0] for x in v]
    chunks = {i >> 12 for i in ids}
    body = 0
    for (b,) in c.execute("select body from side.tk379_star where store_id='s' and type='ticket' "
                          "and predicate=? and chunk in (%s)" % ','.join(map(str, chunks)), (pred,)):
        body += len(b)
    print(pred, 'objects', len(ids), 'star chunks', len(chunks), 'star rows rewritten', len(chunks) * 2,
          'bytes of those bodies', body, 'residue row text bytes', sum(x[1] for x in v),
          'neg ids', sum(x[2] for x in v), 'with upos', sum(x[3] for x in v))
# a typical change: one subject added to one residue's neg
r = c.execute('select avg(length(neg)), avg(length(upos)), max(length(neg)), max(length(upos)), count(*) from side.tk379_ref').fetchone()
print('ref rows: avg neg/upos bytes, max, count', r)
