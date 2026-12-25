import sys, sqlite3, io, psycopg2, time
src, dsn = sys.argv[1:3]
s = sqlite3.connect(src); db = psycopg2.connect(dsn); cur = db.cursor()
cur.execute('create table c_in(object int4 primary key, body bytea not null, extra bytea)')
cur.execute('create table c_out(subject int4, chunk int4, body bytea not null, primary key(subject, chunk))')
class Feed:
    def __init__(self, rows, fmt): self.rows = rows; self.fmt = fmt; self.buf = b''
    def read(self, n=-1):
        out = []; size = 0
        for r in self.rows:
            line = self.fmt(r); out.append(line); size += len(line)
            if size >= 1 << 20: break
        return ''.join(out)
h = lambda b: '\\N' if b is None else '\\\\x' + bytes(b).hex()
t = time.process_time()
cur.copy_expert('copy c_in from stdin', Feed(iter(s.execute('select object, body, extra from c_in order by object')), lambda r: f'{r[0]}\t{h(r[1])}\t{h(r[2])}\n'))
cur.copy_expert('copy c_out from stdin', Feed(iter(s.execute('select subject, chunk, body from c_out order by subject, chunk')), lambda r: f'{r[0]}\t{r[1]}\t{h(r[2])}\n'))
db.commit(); db.autocommit = True; cur.execute('vacuum analyze c_in'); cur.execute('vacuum analyze c_out')
for tb in ('c_in', 'c_out'):
    cur.execute(f"select count(*), pg_relation_size('{tb}'), pg_indexes_size('{tb}'), pg_total_relation_size('{tb}') from {tb}"); print(tb, 'rows, heap, indexes, total with toast', cur.fetchone())
print('client cpu', round(time.process_time() - t, 1))
