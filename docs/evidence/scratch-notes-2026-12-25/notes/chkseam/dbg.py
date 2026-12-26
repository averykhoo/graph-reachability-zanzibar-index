from zanzibar.graphindex import core,overlay
o=core.ReachabilityIndex._closure_region_counts
def f(self,a,b):
    m=overlay.opened(self.session,self.store_id); r=o(self,a,b); print('counts',r,'full',m and a in m.full_o,'changed',m and len(m.changed),'repl',m and len(m.replaced),m.sends); return r
core.ReachabilityIndex._closure_region_counts=f
import runpy; runpy.run_path('../notes/chkseam/dirA.py')
