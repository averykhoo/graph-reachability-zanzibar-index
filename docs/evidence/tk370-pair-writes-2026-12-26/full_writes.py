"""Time, statements, bytes and peak memory of single-tuple writes into a built pair-set index
(TK-370). The write is the production apply step (``store.apply.advance_index``: graph index and
cascade) on one log row, then the commit; no set engine is loaded. The fan-out cap is suspended,
and the script reports what it would have refused.

    python full_writes.py COPY.sets KIND [--keep]

Give it a COPY of the database (``jira.sets`` of TK-367): it writes, and it gives the copy the
statistics a build leaves. KIND is one of ``KINDS``. A run that is killed leaves an unapplied
log row: start the next one on a fresh copy.
"""
import logging
import os
import sys
import time
import warnings
from pathlib import Path

from sqlalchemy import event, text
from sqlmodel import Session, create_engine, select

from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.store.apply import advance_index
from zanzibar.store.models import IndexCursor, TupleLog
from zanzibar.store.schema_io import open_graph_index

S = 's'


def q(session, sql, **kw):
    return session.execute(text(sql), dict(kw, s=S)).all()


def one_of(session, sql, **kw):
    return q(session, sql, **kw)[0][0]


def rss(key):
    for line in Path('/proc/self/status').read_text().splitlines():
        if line.startswith(key + ':'):
            return int(line.split()[1]) / 1024


def io():
    return {k: int(v) for k, v in (l.split(': ') for l in
                                   Path('/proc/self/io').read_text().splitlines())}


def tuples(session, kind):
    """The tuple of one kind: ``(subject_predicate, type, name, relation, type, name)``."""
    t = 'zanzibar_relation_tuple'
    project = one_of(session, f"select subject_name from {t} where store_id=:s and "
                     "relation='project' and object_type='ticket' and object_name="
                     f"(select object_name from {t} where store_id=:s and relation='assignee' "
                     'order by object_name limit 1)')
    ticket = one_of(session, f"select object_name from {t} where store_id=:s and "
                    "relation='assignee' order by object_name limit 1")
    groups = q(session, f"select object_name, count(*) n from {t} where store_id=:s and "
               "object_type='group' and relation='member' group by 1 order by n, 1")
    held = {n for n, in q(session, f"select subject_name from {t} where store_id=:s and "
                          f"object_type='group' and object_name=:g", g=groups[-1][0])}
    person = next(n for n, in q(session, f"select subject_name from {t} where store_id=:s and "
                                "subject_type='user' and relation='member' and "
                                "object_type='organization' order by 1") if n not in held)
    have = {(a, b) for a, b in q(session, f"select subject_name, relation from {t} where "
                                 "store_id=:s and object_type='project' and object_name=:p",
                                 p=project)}
    group = next(g for g, _ in groups[len(groups) // 2:] if (g, 'role_developers') not in have)
    other = next(n for n, in q(session, f"select subject_name from {t} where store_id=:s and "
                               "relation='member' and object_type='organization' order by 1 "
                               'desc'))
    if kind == 'person-on-issue':
        return [('...', 'user', other, 'reporter', 'ticket', 'g7-none')], (
            ('...', 'user', person, 'assignee', 'ticket', ticket),)
    if kind == 'person-into-big-group':
        print('big group', groups[-1])
        return [], (('...', 'user', person, 'member', 'group', groups[-1][0]),)
    if kind == 'person-into-small-group':
        print('small group', groups[len(groups) // 2])
        return [], (('...', 'user', person, 'member', 'group', groups[len(groups) // 2][0]),)
    if kind == 'group-on-project':
        print('group', group, dict(groups)[group], 'members; project', project)
        return [], (('member', 'group', group, 'role_developers', 'project', project),)
    if kind == 'new-issue':
        return [], (('...', 'project', project, 'project', 'ticket', 'g7-new'),
                    ('...', 'user', person, 'reporter', 'ticket', 'g7-new'),
                    ('...', 'user', other, 'assignee', 'ticket', 'g7-new'))
    raise SystemExit(f'unknown kind {kind}')


KINDS = ('person-on-issue', 'person-into-small-group', 'person-into-big-group',
         'group-on-project', 'new-issue')


class Capped(logging.Handler):
    def emit(self, record):
        if 'fan-out cap' in record.getMessage():
            print('  over the sync cap:', record.getMessage()[:200])


def main():
    path, kind = sys.argv[1], sys.argv[2]
    warnings.simplefilter('ignore')
    logging.getLogger('zanzibar').addHandler(Capped())
    engine = create_engine(f'sqlite:///{path}')
    with Session(engine) as s:
        s.execute(text("update zanzibar_store set description='zanzibar:pairs=sets' "
                       'where id=:s'), {'s': S})
        s.commit()
        if not q(s, "select name from sqlite_master where name='sqlite_stat1'") or not q(
                s, "select 1 from sqlite_stat1 where tbl='zanzibar_residue_ref'"):
            s.execute(text('pragma analysis_limit=1000'))     # as a build does (TK-378)
            for table in ('node', 'edge', 'residue', 'residue_ref', 'index_entity',
                          'reach_family', 'reach_in', 'reach_out', 'reach_where'):
                s.execute(text(f'analyze zanzibar_{table}'))
            s.commit()
        widx, ruleset = open_graph_index(s, S)
        proc = DeltaProcessor(widx, ruleset.compiled)
        _, writes = tuples(s, kind)
        s.rollback()
        seen = []
        event.listen(engine, 'before_cursor_execute',
                     lambda c, cur, stmt, p, ctx, many: seen.append(stmt))
        ops = [('ADD', t) for t in writes] + [('REMOVE', t) for t in reversed(writes)]
        for op, (sp, st, sn, rel, ot, on) in ops:
            s.add(TupleLog(store_id=S, op=op, subject_predicate=sp, subject_type=st,
                           subject_name=sn, relation=rel, object_type=ot, object_name=on))
            s.commit()
            cursor = s.exec(select(IndexCursor).where(IndexCursor.index_store_id == S)).one()
            pages = os.path.getsize(path)
            Path('/proc/self/clear_refs').write_text('5')
            before, b, seen[:] = rss('VmRSS'), io(), []
            t0, c0 = time.perf_counter(), time.process_time()
            with widx.idx.fanout_cap_suspended():
                advance_index(s, cursor, widx, ruleset, proc)
            s.commit()
            took, cpu = time.perf_counter() - t0, time.process_time() - c0
            a = io()
            kinds = {}
            for stmt in seen:
                words = stmt.split()
                table = next((w.strip('(),') for w in words if w.startswith('zanzibar_')), '?')
                key = f'{words[0].lower()} {table[9:]}'
                kinds[key] = kinds.get(key, 0) + 1
            outbox = one_of(s, 'select max(id) from zanzibar_delta_outbox where store_id=:s')
            print(f'{kind} {op} {st}:{sn} {rel} {ot}:{on}: {took:.3f} s (cpu {cpu:.3f}), '
                  f'{len(seen)} statements, wrote {(a["wchar"] - b["wchar"]) / 1e6:.2f} MB '
                  f'(to disk {(a["write_bytes"] - b["write_bytes"]) / 1e6:.2f}), read '
                  f'{(a["rchar"] - b["rchar"]) / 1e6:.1f} MB, peak +{rss("VmHWM") - before:.0f} '
                  f'MB, file +{(os.path.getsize(path) - pages) / 1e6:.2f} MB, outbox max id {outbox}')
            top = sorted(kinds.items(), key=lambda x: -x[1])[:6]
            print('   ', top, flush=True)
            s.rollback()


if __name__ == '__main__':
    main()
