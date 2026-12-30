import traceback
from zanzibar.graphindex.overlay import Overlay
s = Overlay.send
def send(self):
    if self.waiting and self.changed:
        st = [f'{f.name}:{f.lineno}' for f in traceback.extract_stack() if 'graphindex' in f.filename or '/tests/' in f.filename]
        print('SEND', st[-8:])
    s(self)
Overlay.send = send
