import sys,os,functools,warnings,tempfile,traceback
warnings.simplefilter('ignore'); sys.path[:0]=[os.getcwd(),os.getcwd()+'/src']
import tests.test_tk347_interrupted_write as T
from pathlib import Path
from tests.dbengine import shared_engine
e=shared_engine(Path(tempfile.mkdtemp(dir='/tmp/claude-0/s/625499367457/scratchpad/notes/seam')),'x.db')
w=T.World(e)
for at in range(20,75,3):
    w.open('block')
    def f():
        try: w.write()
        except KeyboardInterrupt as x:
            fs=[f.name for f in traceback.extract_tb(x.__traceback__) if 'zanzibar/' in f.filename]; print(at,'run_cascade' in fs,fs[-6:]); raise
    w.hook.run(f,at); 
    import gc; gc.collect(); w.close(); gc.collect()
