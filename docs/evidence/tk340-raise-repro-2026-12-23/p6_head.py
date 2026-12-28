import os,tempfile,warnings; warnings.simplefilter('ignore')
from sqlmodel import Session, SQLModel, create_engine
import zanzibar
from zanzibar.graphindex.invariants import install_paranoia
from zanzibar.store import Store, rebuild_index
B='''
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define banned: [user]
    define viewer: [user] but not banned
'''
print(zanzibar.__file__)
e=create_engine('sqlite:///'+os.path.join(tempfile.mkdtemp(),'x.db')); SQLModel.metadata.create_all(e)
s=Session(e); a=Store(s,'a',schema=B,paranoia='residue')
for i in range(6): a.add_tuple(f'user:u{i}','member',f'group:g{i%3}'); a.add_tuple(f'user:u{i}','viewer','doc:d')
for i in range(3): a.remove_tuple(f'user:u{i}','member',f'group:g{i%3}')
rebuild_index(s,'a'); a.refresh(); s.rollback()
install_paranoia(s,'a',None,level='full')
try: a.add_tuple('user:u7','banned','doc:d'); print('ok')
except Exception as x: print(type(x).__name__,x)
