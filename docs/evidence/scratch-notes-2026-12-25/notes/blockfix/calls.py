"""calls.py KIND WORLD: python function calls of the last do and undo (deterministic)."""
import sys, os, cProfile, pstats
world = sys.argv[1]; sys.path.insert(0, os.environ["D"]); sys.argv=["b"]; import bench
w=bench.World("fast",world,"sqlite")
for kind, ops in bench.writes(world).items():
    for i in range(2): w.write(ops); w.write(bench.back(ops))
    for step,o in (('do',ops),('undo',bench.back(ops))):
        p=cProfile.Profile(); p.enable(); w.write(o); p.disable(); s=pstats.Stats(p); print(os.environ['L'],kind,world,step,'calls',s.total_calls,'statements',w.count)
w.close()
