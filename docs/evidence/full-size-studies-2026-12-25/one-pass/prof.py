"""prof.py WORLD KIND: where the seam prototype's time goes in one write (cProfile, cumulative, by our own functions)."""
import sys, cProfile, pstats, io
from pathlib import Path
D = Path('/tmp/claude-0/s/625499367457/scratchpad/wtfastglue/docs/evidence/tk349-fastest-glue-2026-12-25'); sys.path.insert(0, str(D))
import bench
bench.H = Path(__file__).resolve().parent
world, kind = sys.argv[1:3]; w = bench.World('fast', world, 'sqlite'); ops = bench.writes(world)[kind]
w.write(ops); w.write(bench.back(ops))        # warm
import time
a = time.process_time(); w.write(ops); b = time.process_time(); w.write(bench.back(ops)); print('plain ms do', round((b - a) * 1e3, 1))
p = cProfile.Profile(); p.enable(); w.write(ops); p.disable(); w.write(bench.back(ops))
s = io.StringIO(); st = pstats.Stats(p, stream=s); st.sort_stats('cumulative').print_stats(70); out = s.getvalue()
keep = [l for l in out.splitlines() if any(x in l for x in ('glue.py', 'seam.py', 'step3.py', 'processor.py', 'wildcard.py', 'core.py', 'function calls', 'execute', 'bench.py', 'boolean', 'outbox'))]
print('\n'.join(l[:170] for l in keep[:60])); w.close()
