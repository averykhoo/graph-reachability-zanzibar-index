"""callers.py CODE WORLD KIND: statements of one write by the innermost package function that sent them."""
import sys, os, traceback
code, w, kind = sys.argv[1:4]; sys.argv = ['run.py', code, w, 'sqlite', '1']; os.environ['TAG'] = 'callers' + code
exec(open('/tmp/claude-0/s/625499367457/scratchpad/notes/glue3-compare/run.py').read().replace("if __name__ == '__main__':", 'if False:'))
by = Counter(); cp = Counter()
SKIP = {'exec', 'wrapper', 'call', 'run_marked', '_db_node', '_load_nodes'}
@event.listens_for(eng, 'before_cursor_execute')
def _w(conn, cur, sql, params, ctx, many):
    f = sys._getframe(1); names = []
    while f and len(names) < 2:
        if ('zanzibar/' in f.f_code.co_filename or 'step3' in f.f_code.co_filename or f.f_code.co_filename == '<string>') and f.f_code.co_name not in SKIP: names.append(f.f_code.co_name)
        f = f.f_back
    v = sql.split(None, 1)[0].upper(); m = re.search(r'(?:from|into|update)\s+"?(?:zanzibar_)?(\w+)', sql, re.I); by[' < '.join(names), v + ' ' + (m.group(1) if m else '')] += 1
for k, ops in plan():
    if k == kind:
        t = time.process_time(); write(ops); print(code, w, kind, round(time.process_time() - t, 2), sum(by.values()))
        for (a, b), n in by.most_common(99): print(f'{n:7d} {b:22s} {a}')
work.unlink()
