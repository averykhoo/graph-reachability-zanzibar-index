# realistic: _write does everything, then the last commit is a rollback; token returned
import sys, zanzibar.store.bitmap as sb, runpy, os
S=sb.BitmapStore; o=S._write; c=sb.commit_owned
def w(self,*a):
    sb.commit_owned=lambda s: s.rollback()
    try: return o(self,*a)
    finally: sb.commit_owned=c
S._write=w
n=sys.argv[1]; sys.argv=['x','none',*sys.argv[2:]]
runpy.run_path(os.environ['N']+'/sab.py',run_name='__main__')
