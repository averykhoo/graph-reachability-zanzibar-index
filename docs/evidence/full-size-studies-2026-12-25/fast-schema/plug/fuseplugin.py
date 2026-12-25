import os, sys
sys.path.insert(0, '/tmp/claude-0/s/625499367457/scratchpad/notes/fast-schema')
import step3; step3.install(os.environ.get('STEP3', 'RpMAG'))
if os.environ.get('MAPB'): import mapbatch; mapbatch.install()
if os.environ.get('FUSE'):
    import fuse; fuse.install()
if os.environ.get('SAB'):          # sabotage: a change of a referenced ordinary relation does not reach its reader on the same object / through from
    from zanzibar.graphindex import processor as P
    _i = P.DeltaProcessor.__init__; via = os.environ['SAB']
    def __init__(self, w, c):
        for k, v in c.target_feeders.items(): v[:] = [e for e in v if e.via != via]
        _i(self, w, c)
    P.DeltaProcessor.__init__ = __init__
