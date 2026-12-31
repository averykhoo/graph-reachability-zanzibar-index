import timeit, warnings, sys
warnings.filterwarnings('ignore')
from sqlmodel import Session, SQLModel, create_engine, select
from zanzibar.graphindex.models import Node
from zanzibar.graphindex import overlay
e = create_engine('sqlite://'); SQLModel.metadata.create_all(e)
s = Session(e, autoflush=False); s.add(Node(store_id='a', predicate='...', type='user', name='u', wildcard='')); s.commit()
n = s.exec(select(Node)).one(); _ = s.connection()
m = overlay.Overlay(s, 'a')
print(sys.argv[1], round(min(timeit.repeat(lambda: m.set_node(n, 1), number=100000, repeat=5)) * 1e4), 'ns per set_node')
