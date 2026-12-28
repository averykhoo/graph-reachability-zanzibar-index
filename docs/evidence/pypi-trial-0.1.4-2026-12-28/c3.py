import warnings; warnings.simplefilter('ignore')
from sqlmodel import SQLModel, Session, create_engine
import zanzibar.store
e = create_engine('sqlite://'); SQLModel.metadata.create_all(e)   # as the message says
import zanzibar.store.bitmap as bm
with Session(e) as s:
    try: bm.BitmapStore(s, 'a', schema="model\n  schema 1.1\ntype user\n")
    except Exception as ex: print(type(ex).__name__, ex)
