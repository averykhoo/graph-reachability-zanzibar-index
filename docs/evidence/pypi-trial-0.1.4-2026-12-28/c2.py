import warnings; warnings.simplefilter('ignore')
from sqlmodel import SQLModel, Session, create_engine
from zanzibar import Store
import zanzibar.store.bitmap as bm
S = "model\n  schema 1.1\ntype user\ntype doc\n  relations\n    define viewer: [user:*]\n"
for cls in (Store, bm.BitmapStore):
    e = create_engine('sqlite://'); SQLModel.metadata.create_all(e)
    with Session(e) as s:
        st = cls(s, 'a', schema=S); st.add_tuple('user:*', 'viewer', 'doc:1')
        r = st.lookup_reverse('viewer', 'doc:1')
        print(cls.__name__, r.markers, ('user', '...', 'any') in r.markers)
