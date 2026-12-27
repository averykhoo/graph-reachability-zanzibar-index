"""The stars-only filter (no new table) gives the library's names, in full, for bare subjects."""
import sys
from common import *
from zanzibar.graphindex import pairreads

real = pairreads._run
with Session(engine()) as s:
    widx, _ = open_graph_index(s, STORE)
    widx.idx.sets_form = True
    for who in (*people(s), 'nobody'):
        for rel in ('can_view', 'browse', 'level_blocked'):
            pairreads._run = real
            want = widx._forward_names('...', 'user', who, TICKET, rel)
            pairreads._run = lambda session, store, sql, **kw: real(session, store, sql.replace(
                "(r.stars != '[]' or r.upos != '[]')", "r.stars != '[]'"), **kw)
            got = widx._forward_names('...', 'user', who, TICKET, rel)
            print(who, rel, len(want[0]), 'same' if got == want else 'DIFFERENT', flush=True)
            if got != want:
                sys.exit(1)
