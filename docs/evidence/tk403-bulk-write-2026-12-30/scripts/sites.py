"""sites.py <db> <kind>: statements of insert and delete by (verb table, the zanzibar callers)."""
import collections, os, runpy, sys, traceback, re
from sqlalchemy import event
from sqlalchemy.engine import Engine
C = collections.Counter()
half = ['setup']
def af(c, cur, stmt, *x):
    f = sys._getframe(1); chain = []
    while f is not None and len(chain) < 4:
        fn = f.f_code.co_filename
        if '/src/zanzibar/' in fn and f.f_code.co_name not in ('rows_by_id', 'rows_by_key', '_whole', '_by_keys', '_in_rows', '_run_sql', '_streamed', 'one', 'insert_rows', 'upsert_rows', 'ours', '_by_id', 'update_rows','delete_by_key'):
            chain.append(f.f_code.co_name)
        f = f.f_back
    s = ' '.join(stmt.split()); m = re.search(r'(?:from|into|update|join)\s+(zanzibar_\w+)', s, re.I)
    C[half[0], s.split()[0] + ' ' + (m.group(1)[9:] if m else s[:20]), '<'.join(chain)] += 1
event.listen(Engine, 'after_cursor_execute', af)
import zanzibar
orig_add, orig_rm = zanzibar.Store.add_tuple, zanzibar.Store.remove_tuple
def add(self, *a): half[0] = 'insert'; r = orig_add(self, *a); half[0] = 'x'; return r
def rm(self, *a): half[0] = 'delete'; r = orig_rm(self, *a); half[0] = 'x'; return r
zanzibar.Store.add_tuple, zanzibar.Store.remove_tuple = add, rm
here = os.path.dirname(os.path.abspath(__file__))
sys.argv = [here + '/run.py', sys.argv[1], sys.argv[2]]
runpy.run_path(here + '/run.py', run_name='__main__')
for h in ('insert', 'delete'):
    tot = sum(v for k, v in C.items() if k[0] == h)
    print('==', h, tot)
    for (hh, t, ch), v in sorted(C.items(), key=lambda kv: -kv[1]):
        if hh == h and v > tot * float(os.environ.get("CUT", "0.005")): print(f'  {v:7d} {t:32s} {ch}')
