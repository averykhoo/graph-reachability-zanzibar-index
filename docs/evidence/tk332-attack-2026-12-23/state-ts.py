import warnings
warnings.simplefilter('ignore')
from sqlmodel import Session, SQLModel, create_engine
import zanzibar
print(zanzibar.__file__)
from zanzibar.bitmapengine import BitmapEngine
from zanzibar.setengine import SetEngine
from zanzibar.store import Store
from zanzibar.schema import parse_openfga_schema
S = '''
type user
type doc
  relations
    define viewer: [user]
'''
V = ('...', 'user', 'a', 'viewer', 'doc', 'd')
e = create_engine('sqlite://')
import inspect
print(inspect.signature(Store.__init__))
SQLModel.metadata.create_all(e)
s = Session(e)
st = Store(s, 'x', schema=S)
src = st.source
src.add(*V); s.commit()
b = BitmapEngine(s, 'x', S); s.commit()
print('bitmap', b.check(*V))
try:
    b.add('...', 'user', 'b', 'viewer', 'doc', 'd')
except Exception as ex:
    print('direct write refused:', type(ex).__name__)
src.remove(*V); s.commit()
print('after TupleSource.remove: bitmap reopened', BitmapEngine(s, 'x', S).check(*V), 'set engine', SetEngine(s, 'x', S).check(*V))
