import sys, runpy, resource
from zanzibar.graphindex import bulkproto
_f = bulkproto._flush
def f(m, p):
    n = sum(len(w) for v in p.rows.values() for w, _, _ in v)
    a = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
    _f(m, p)
    b = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
    if b - a > 10:
        print(f'flush of {n} pairs raised the peak by {b - a} MB to {b}', flush=True)
bulkproto._flush = f
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name='__main__')
