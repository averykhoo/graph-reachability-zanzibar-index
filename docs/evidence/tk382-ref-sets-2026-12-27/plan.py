"""SQLite's plan of the statements of one filtered lookup (TK-382): ``python plan.py COPY.sets``."""
import sys
import warnings

from sqlalchemy import create_engine, event
from sqlmodel import Session

from zanzibar.store.schema_io import open_graph_index

warnings.simplefilter('ignore')
engine = create_engine(f'sqlite:///{sys.argv[1]}')
with Session(engine) as s:
    widx, _ = open_graph_index(s, 's')
    widx.idx.sets_form = True
    said = []
    event.listen(engine, 'before_cursor_execute', lambda c, cur, q, p, ctx, m: said.append((q, p)))
    s.connection()

    class Stop(Exception):
        pass
    from zanzibar.graphindex import pairreads
    real = pairreads._run

    def only_plan(session, store, sql, *, expanding=(), **values):
        import sqlalchemy
        query = sqlalchemy.text('explain query plan ' + sql)
        query = query.bindparams(*(sqlalchemy.bindparam(n, expanding=True) for n in expanding))
        for row in session.execute(query, dict(values, store=store, form=pairreads.SETS_FORM)):
            print(row[-1])
        raise Stop
    pairreads._run = only_plan
    try:
        widx._lookup_filtered('member', 'group', 'g19', 'ticket', None)
    except Stop:
        pass
