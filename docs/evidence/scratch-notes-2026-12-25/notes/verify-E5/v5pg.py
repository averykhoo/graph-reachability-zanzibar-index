"""all bitmap sides in ONE server database, each a store of its own"""
import itertools
from sqlmodel import Session, SQLModel, create_engine
import tests.parity as P
E=create_engine('postgresql+psycopg2://postgres@127.0.0.1:55716/postgres',isolation_level='READ COMMITTED')
SQLModel.metadata.drop_all(E); SQLModel.metadata.create_all(E)
n=itertools.count(); reads=[0]
class W:
    def cleanup(self): pass
real=P._BitmapSide.__init__
def init(self,*a,**k):
    self.STORE_ID=f'v{next(n)}'; k['file']=True; real(self,*a,**k)
    assert self.session.get_bind().dialect.name=='postgresql'
P._BitmapSide.__init__=init; P._file_session=lambda:(Session(E),W())
_c=P._BitmapSide.close
def close(self): self.session.close()
P._BitmapSide.close=close
def pytest_terminal_summary(terminalreporter): terminalreporter.write_line(f'sides on the server: {next(n)}')
