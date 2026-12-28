import shutil, warnings; warnings.simplefilter('ignore')
from sqlmodel import SQLModel, Session, create_engine
from zanzibar import Store
shutil.copy('store013.db','skip.db')            # written by 0.1.3
e=create_engine('sqlite:///skip.db')
try:
    with Session(e) as s: Store(s,'my-app')
except Exception as ex: print(type(ex).__name__, ex)
SQLModel.metadata.create_all(e)                  # all the error asks for
with Session(e) as s:
    st=Store(s,'my-app'); print('opened without rebuild_index; check ->', st.check('user:u0','can','doc:d0'))
