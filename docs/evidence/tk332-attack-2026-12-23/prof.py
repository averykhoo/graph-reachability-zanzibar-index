import sys,time,cProfile,pstats
sys.argv=['x','1','1','admit']; sys.path.insert(0,'.')
import fz
p=cProfile.Profile(); t0=time.time()
for s in range(1,40):
    t=time.time(); c=fz.C['facts']
    p.enable(); r=fz.run_case(s,'admit'); p.disable()
    print(s, round(time.time()-t,2), fz.C['facts']-c, bool(r), flush=True)
    if time.time()-t0>60: break
pstats.Stats(p).sort_stats('tottime').print_stats(22)
