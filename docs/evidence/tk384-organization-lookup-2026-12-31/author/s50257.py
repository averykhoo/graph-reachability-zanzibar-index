import sys; sys.path.insert(0, "/tmp/claude-0/s/568974596689/scratchpad/v384-kt0Q"); import camp
from zanzibar.graphindex import pairreads
real = pairreads.ids_of_names
last = []
def f(s, st, names, t, rel):
    ids, unmade = real(s, st, names, t, rel)
    if unmade: print('unmade', t, rel, unmade, 'of', names)
    return ids, set()
pairreads.ids_of_names = f
from sqlmodel import SQLModel, create_engine
from sqlalchemy.pool import StaticPool
e = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False}); SQLModel.metadata.create_all(e)
camp.run(50257, False, e)
