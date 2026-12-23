"""Existing backend only: SetEngine after a rollback, and with autoflush off."""
import warnings; warnings.simplefilter('ignore')
from sqlmodel import Session, SQLModel, create_engine
from zanzibar.setengine import SetEngine
S = 'type user\ntype doc\n  relations\n    define v: [user]\n    define b: [user]\n    define ok: v but not b\n'
V, B = ('...', 'user', 'a', 'v', 'doc', 'd'), ('...', 'user', 'a', 'b', 'doc', 'd')
OK = ('...', 'user', 'a', 'ok', 'doc', 'd')
def ses(**k):
    e = create_engine('sqlite://'); SQLModel.metadata.create_all(e); return Session(e, **k)
s = ses(); e = SetEngine(s, 'x', S); e.add_tuple(*V); s.commit(); e.add_tuple(*B); s.rollback()
print('retried block ->', e.add_tuple(*B)); s.commit()
print('live ok ->', e.check(*OK), '| reopened ok ->', SetEngine(s, 'x', S).check(*OK))
s = ses(autoflush=False); e = SetEngine(s, 'x', S); e.add_tuple(*V)
try: e.remove_tuple(*V); print('autoflush off, add then remove: ok')
except Exception as x: print('autoflush off, add then remove:', type(x).__name__, str(x)[:120])
