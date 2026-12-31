"""PLANT=counts|ids plant2.py run.py ...: one planted fault in the changed code, so that the
comparison has something to find."""
import os, runpy, sys
from zanzibar.graphindex import overlay
done, seen = [], []
if os.environ['PLANT'] == 'counts':
    _s = overlay._set_counts
    def _set_counts(node, count, implicit):
        seen.append(1)
        if len(seen) == 100 and not done:
            done.append(1); count += 1
            print('PLANTED: one reference_count one too high', flush=True)
        _s(node, count, implicit)
    overlay._set_counts = _set_counts
else:
    _f = overlay.Overlay.find_ids
    def find_ids(self, keys):
        out = _f(self, keys)
        if out and not done:
            done.append(1); out.pop(next(iter(out)))
            print('PLANTED: one operand id left out', flush=True)
        return out
    overlay.Overlay.find_ids = find_ids
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name='__main__')
