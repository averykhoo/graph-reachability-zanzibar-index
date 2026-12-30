import sys, runpy, resource
from zanzibar.graphindex import bulkproto, blocks
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.graphindex.overlay import Overlay
from zanzibar.graphindex.core import ReachabilityIndex
def rss(): return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
def wrap(owner, name):
    f = getattr(owner, name)
    def g(*a, **k):
        x = rss()
        out = f(*a, **k)
        y = rss()
        if y - x > 15:
            print(f'{name}: +{y - x} MB to {y}', flush=True)
        return out
    setattr(owner, name, g)
bulkproto.install(); bulkproto.install = lambda: None
for o, n in ((bulkproto, '_flush'), (DeltaProcessor, '_keys_heard'), (DeltaProcessor, '_map_deltas_to_keys'), (blocks, '_read'), (blocks, '_write'), (Overlay, 'send'), (Overlay, 'hear'), (ReachabilityIndex, '_add_direct_edge_unsafe'), (DeltaProcessor, '_run_cascade')):
    wrap(o, n)
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name='__main__')
