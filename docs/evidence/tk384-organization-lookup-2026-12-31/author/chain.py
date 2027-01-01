import sys, time, warnings, tempfile
from pathlib import Path
from sqlmodel import Session
warnings.filterwarnings('ignore')
import tests.test_tk356_group_reads as g
from tests.dbengine import shared_engine
from zanzibar.store import Store
T=g.T
text = g._text(g._type('org', member='[user]', can_use='member'),
    g._type('folder', parent='[folder]', banned='[user]', admin='[org#can_use]',
            view='(admin or view from parent) but not banned'))
tmp=Path(tempfile.mkdtemp())
for d in (50, 200, 600):
    e=shared_engine(tmp, f'c{d}.db')
    with Session(e) as s:
        store=Store(s,'c', schema=text)
        store.add_tuple(*T('can_use','org','1','admin','folder','f0'))
        for i in range(1,d): store.add_tuple(*T('...','folder',f'f{i-1}','parent','folder',f'f{i}'))
        store.add_tuple(*T('...','user','u','member','org','1')); s.commit()
        t=time.perf_counter(); r=store.widx.lookup('member','org','1')
        print(d, round(time.perf_counter()-t,3), len(r.node_ids)+len(r.implicit_keys), flush=True)
