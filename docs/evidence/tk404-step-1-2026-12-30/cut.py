"""Cut at every line of graphindex/unheard.py (KeyboardInterrupt), inside a savepoint; roll the savepoint back; go on; commit."""
import sys
sys.argv=['x']; exec(open(__file__.rsplit('/', 1)[0] + '/probe.py').read().split('@probe')[0])
def cut(n, fn, exc):
    left=[n]; at=[None]
    def tr(fr, ev, arg):
        if not fr.f_code.co_filename.endswith('unheard.py'): return tr if 'zanzibar' in fr.f_code.co_filename else None
        if ev=='line':
            left[0]-=1
            if left[0]==0: at[0]=f'{fr.f_code.co_name}:{fr.f_lineno}'; sys.settrace(None); raise exc('cut')
        return tr
    sys.settrace(tr)
    try: fn()
    except BaseException as x: pass
    finally: sys.settrace(None)
    return at[0]
for exc in (KeyboardInterrupt, RuntimeError):
  for case in ('cascade', 'write', 'write2'):
    n=0; res={}
    while True:
        n+=1; e=eng(); s,w,p=base(e); put(w,'b','g'); p.run_cascade(); s.commit()
        if case=='cascade':
            put(w,'a','no'); sp=s.begin_nested(); at=cut(n, p.run_cascade, exc)
        else:
            sp=s.begin_nested(); at=cut(n, lambda: put(w,'b','g','q') if case=='write' else put(w,'b','no'), exc)
        if at is None: break
        sp.rollback()
        if case=='write': put(w,'a','no')
        if case=='write2':
            put(w,'a','no'); put(w,'b','no')
        try: p.run_cascade(); s.commit(); r='STALE ALLOW' if view(e) or (case=='write2' and view(e,'b')) else 'right'
        except Exception as x: r='raised '+type(x).__name__; s.rollback()
        s.close(); res.setdefault(r,[]).append(at)
    print(exc.__name__, case, 'cuts', n-1, {k:(len(v), sorted(set(v)) if k!='right' else '') for k,v in res.items()})
