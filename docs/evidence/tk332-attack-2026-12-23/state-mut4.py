"""The full TK-332 trap: but-not per userset route, computed operands re-evaluated per route."""
import os

_s = open(os.path.dirname(os.path.abspath(__file__)) + '/mut.py', encoding='utf8').read()
exec(_s.rsplit('\nmain()', 1)[0])
name, path, edits = MUT[0]
edits = edits + [(
    '            return self.F[(t, expr.relation)]\n',
    '            if getattr(self, "_only", None) is not None:\n'
    '                return self._eval(self.plan.ast[(t, expr.relation)], t, expr.relation)\n'
    '            return self.F[(t, expr.relation)]\n')]
orig = open(path, 'rb').read()
src = orig.decode('utf8').replace('\r\n', '\n')
for o, w in edits:
    assert src.count(o) == 1, o
    src = src.replace(o, w)
try:
    open(path, 'wb').write(src.encode('utf8'))
    for f, k in (('tests/test_bitmap_engine_parity.py', 'exclusion_is_applied'),
                 ('tests/test_bitmap_evaluator.py', 'generated_schemas')):
        print('1x', '|', k, '|', *pytest_run([f, '-k', k]), flush=True)
finally:
    open(path, 'wb').write(orig)
