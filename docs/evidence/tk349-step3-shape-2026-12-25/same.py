"""The set prototype and c1128f0 hold the same facts after each of the four writes (sqlite, 300 issues)."""
import sys, os
sys.argv = ['run.py', 'shipped', '300i', 'sqlite', '1']; os.environ['TAG'] = 'same'
exec(open('/tmp/claude-0/s/625499367457/scratchpad/notes/glue3-compare/run.py').read().replace("if __name__ == '__main__':", 'if False:'))
ix = probe.Lite(H / 'w/same-set.sqlite', rules); probe.load(ix, base)
for k, ops in plan():
    write(ops); ix.write(ops); print(k, probe.assert_same(ix, work), 'facts equal', flush=True)
for f in (H / 'w').glob('same*'): f.unlink()
