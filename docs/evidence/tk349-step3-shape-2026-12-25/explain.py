import sys, os
sys.argv = ['run.py', 'RpCAG', '300i', 'x300i', '1']; os.environ['TAG'] = 'expl'
exec(open('/tmp/claude-0/s/625499367457/scratchpad/notes/glue3-compare/run.py').read().replace("if __name__ == '__main__':", 'if False:'))
seen = []
@event.listens_for(eng, 'before_cursor_execute')
def _b(conn, cur, sql, params, ctx, many):
    if 'a(s,c) AS' in sql and not sql.startswith('EXPLAIN'):
        t = time.perf_counter(); cur.execute('EXPLAIN (ANALYZE, COSTS ON, TIMING OFF) ' + sql, params) if sql.lstrip().startswith('WITH') and 'max(' in sql else cur.execute('select 1')
        if 'max(' in sql and time.perf_counter() - t > .02 and len(seen) < 1: seen.append('\n'.join(r[0] for r in cur.fetchall())); 
for k, ops in plan():
    if k == 'add_ordinary_issue': write(ops); write(probe.back(ops))
print('\n'.join(seen))
