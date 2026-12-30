import sys, warnings; warnings.filterwarnings('ignore')
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel
import zanzibar.store.models, zanzibar.graphindex.models, zanzibar.setengine.models, zanzibar.bitmapengine.models
from zanzibar.store import Store, open_graph_index
E = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False}); SQLModel.metadata.create_all(E)
a, b = Session(E), Session(E); Store(a, 's', schema='type user\ntype doc\n  relations\n    define viewer: [user]\n')
wa, _ = open_graph_index(a, 's'); wb, _ = open_graph_index(b, 's')
wa.add_tuple('...', 'user', 'x', 'viewer', 'doc', 'd'); p = wb._position()
wa.add_tuple('...', 'user', 'y', 'viewer', 'doc', 'd'); print('second write of one open transaction, seen by a reader on the same connection:', p, wb._position())
