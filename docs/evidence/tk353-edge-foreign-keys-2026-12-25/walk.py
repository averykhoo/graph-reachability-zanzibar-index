"""walk.py URL create|reuse|bare START: Store writes with whatever zanzibar is on PYTHONPATH; prints answers."""
import sys, warnings; warnings.simplefilter('ignore')
from sqlmodel import SQLModel, Session, create_engine, text
import zanzibar; from zanzibar.store import Store
url, mode, k = sys.argv[1:]; k=int(k)
SC='model\n  schema 1.1\ntype user\ntype group\n  relations\n    define member: [user, group#member]\ntype doc\n  relations\n    define blocked: [user]\n    define viewer: [user, user:*, group#member] but not blocked\n'
e=create_engine(url)
if mode!='bare': SQLModel.metadata.create_all(e)
with Session(e) as s:
    st=Store(s,'g',schema=SC if mode=='create' else None)
    for i in range(k,k+4):
        st.add_tuple(f'user:u{i}','member',f'group:g{i%2}'); st.add_tuple(f'group:g{i%2}#member','viewer',f'doc:d{i}')
    st.add_tuple(f'user:u{k}','blocked',f'doc:d{k}'); st.add_tuple('user:*','viewer',f'doc:d{k+1}'); st.add_tuple(f'user:u{k}','blocked',f'doc:d{k+1}')
    st.remove_tuple(f'user:u{k+2}','member',f'group:g{(k+2)%2}'); st.remove_tuple(f'user:u{k}','blocked',f'doc:d{k+1}')
    a=[(u,d) for u in range(k+4) for d in range(k+4) if st.check(f'user:u{u}','viewer',f'doc:d{d}')]
    print(zanzibar.__version__, 'src' if 'wtglue4' in zanzibar.__file__ else 'wheel', len(a), hash(tuple(a)), {t: s.exec(text(f'select count(*) from zanzibar_{t}')).one()[0] for t in ('node','edge','residue')})
