"""pytest -p glueplugin: every index of the run writes through the prototype.  GLUE_WHOLE=1: the test worlds send each write as ONE call."""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
import glue, seam
if os.environ.get('SEAM_BACK'): import packed; seam.BACKEND = getattr(packed, os.environ['SEAM_BACK'])
glue.install()
if os.environ.get('GLUE_WHOLE'):
    sys.path.insert(0, os.getcwd()); from tests import cascade_world as W, parity
    shipped0 = W.World.run
    def shipped(self, *ops):
        self.widx.idx._plain = True; return shipped0(self, *ops)
    def run(self, *ops):
        if '_schedule' in self.proc.__dict__ or type(self.proc) is not glue.DP: return shipped(self, *ops)      # the reference world: shipped code from end to end
        now = set(self.stored)
        try:
            glue.write(self.widx, self.proc, self.rs, ops); self.session.commit()
        except BaseException: self.session.rollback(); self.proc._bumped.clear(); raise
        for op, raw in ops: (now.add if op == 'add' else now.discard)(raw)
        self.stored = now
    W.World.run = run
    def apply(self, raw, op):
        try: glue.write(self.widx, self.proc, self.ruleset, [(op, raw)]); self.session.commit(); return True
        except parity.AdmissionRejected: self.session.rollback(); return False
    parity._GraphSide.apply = apply
def pytest_unconfigure(config): print('\nGLUE', dict(seam.STAT))
