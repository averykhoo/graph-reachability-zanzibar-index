import tempfile, os
from gen import *
def mk(dsn):
    if dsn: return engine_of(dsn)
    p = tempfile.mktemp(suffix='.db', dir=os.path.dirname(__file__))
    e = create_engine(f'sqlite:///{p}'); SQLModel.metadata.create_all(e); e._p = p; return e
