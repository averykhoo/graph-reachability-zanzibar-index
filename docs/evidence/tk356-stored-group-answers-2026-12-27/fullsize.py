"""READ ONLY on full-size Jira in the set form: how many group answers are stored already, and
how long reading them takes today (one row per recorded object; TK-382 replaces that)."""
import json
import sqlite3
import time

c = sqlite3.connect('file:/var/tmp/tk367full/jira.sets?mode=ro&immutable=1', uri=True)
store = c.execute('select id from zanzibar_store').fetchone()[0]
subjects = c.execute("select id, type, name from zanzibar_node where predicate = 'member' "
                     "and type in ('group', 'organization') and wildcard = ''").fetchall()
counts, took = {}, {}
for sid, t, n in subjects:
    s = time.perf_counter()
    counts[t, n] = c.execute('select count(*) from zanzibar_residue_ref where store_id = ? '
                             'and subject_node_id = ?', (store, sid)).fetchone()[0]
    took[t, n] = time.perf_counter() - s
big = max(counts, key=counts.get)
reach = {(t, n): c.execute('select count(*), sum(length(body)) from zanzibar_reach_out where subject_id = ?',
                           (sid,)).fetchone() for sid, t, n in subjects}
sid = next(i for i, t, n in subjects if (t, n) == big)
s = time.perf_counter()
fam = c.execute('select n.type, n.predicate, count(*) from zanzibar_residue_ref r join zanzibar_node n '
                'on n.id = r.object_node_id where r.store_id = ? and r.subject_node_id = ? group by 1, 2',
                (store, sid)).fetchall()
join_s = time.perf_counter() - s
vals = sorted(counts.values())
print(json.dumps(dict(
    group_subjects=len(subjects), residue_refs_total=sum(vals), refs_median=vals[len(vals) // 2],
    refs_max=vals[-1], biggest='%s:%s' % big, biggest_count_ms=round(took[big] * 1000, 1),
    median_count_ms=round(sorted(took.values())[len(took) // 2] * 1000, 1),
    biggest_families=fam, biggest_family_join_s=round(join_s, 2),
    reach_out_rows_max=max(v[0] for v in reach.values()),
    reach_out_bytes_max=max(v[1] or 0 for v in reach.values()))))
