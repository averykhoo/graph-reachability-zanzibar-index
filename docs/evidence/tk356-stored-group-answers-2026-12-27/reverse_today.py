"""Product code only (no prototype): "who can see Y" on a page 9 and 99 levels down.
``python reverse_today.py DB`` on a site built by ``measure.py build ... deep=120``."""
import sys

from sqlalchemy import create_engine
from sqlmodel import Session

from zanzibar.store.schema_io import open_graph_index

session = Session(create_engine('sqlite:///' + sys.argv[1]))
widx, _ = open_graph_index(session, 's')
for page in ('DEEP9', 'DEEP99'):
    try:
        print(page, 'answers', len(widx.lookup_reverse('can_view', 'page', page).node_ids))
    except RecursionError:
        print(page, 'RecursionError')
        session.rollback()
