"""One read on the full-size set store, in a process of its own (TK-382).

    python read.py COPY.sets WHO QUESTION

WHO: ``typical`` (u121), ``heavy`` (u652) or ``group`` (group:g19#member). QUESTION: ``names``
(ticket can_view), ``bitmap``, ``filtered`` (object type ticket), ``whole`` (unfiltered).
Prints seconds, peak extra memory, statements, the size and a digest of the answer. Nothing is
written: the mark of the set form is put on a TEMP table that shadows ``zanzibar_store`` on this
connection, so an unmarked file (``jira.sets`` has no mark) is read as it is, with the mark of
whichever code runs."""
import hashlib
import os
import sys
import time
import warnings
from pathlib import Path

from sqlalchemy import create_engine, event, text
from sqlmodel import Session

from zanzibar.graphindex.pairform import SETS_FORM
from zanzibar.store.schema_io import open_graph_index

WHO = {'typical': ('...', 'user', 'u121'), 'heavy': ('...', 'user', 'u652'),
       'group': ('member', 'group', 'g19')}


def rss(key):
    for line in Path('/proc/self/status').read_text().splitlines():
        if line.startswith(key + ':'):
            return int(line.split()[1]) / 1024


def digest(items):
    h = hashlib.sha1()
    for x in sorted(map(str, items)):
        h.update(x.encode() + b'\n')
    return h.hexdigest()[:12]


def main():
    path, who, question = sys.argv[1:4]
    warnings.simplefilter('ignore')
    engine = create_engine(f'sqlite:///{path}')
    def shadow(connection, record):
        connection.execute('create temp table zanzibar_store as select * from main.zanzibar_store')
        connection.execute('update temp.zanzibar_store set description = ?', (SETS_FORM,))
        connection.commit()
    event.listen(engine, 'connect', shadow)
    with Session(engine) as s:
        widx, _ = open_graph_index(s, 's')
        widx.idx.sets_form = True
        sp, st, sn = WHO[who]
        s.execute(text('select 1 from zanzibar_node limit 1'))
        seen = []
        event.listen(engine, 'before_cursor_execute', lambda *a: seen.append(a[2]))
        for round_ in range(2):
            Path('/proc/self/clear_refs').write_text('5')
            before, seen[:] = rss('VmRSS'), []
            t = time.perf_counter()
            if question == 'names':
                out = widx._forward_names(sp, st, sn, 'ticket', 'can_view')[0]
                size = len(out)
            elif question == 'bitmap':
                got = widx.lookup_bitmap(sp, st, sn, object_type='ticket', relation='can_view')
                out = [got.covers_all, *got.bitmap(), *got.unmapped]
                size = len(out) - 1
            else:
                res = (widx._lookup_filtered(sp, st, sn, 'ticket', None)
                       if question == 'filtered' else widx.lookup(sp, st, sn))
                out = res.node_ids
                size = len(out)
            took = time.perf_counter() - t
            if round_ == 0:
                print(f'{who} {question}: {took:.2f} s', end='')
                peak = rss('VmHWM') - before
                print(f', +{peak:.0f} MB, {len(seen)} statements, {size} answered, digest '
                      f'{digest(out)}', end='')
            else:
                print(f'; again {took:.2f} s; load {os.getloadavg()[0]:.1f}', flush=True)
            del out


main()
