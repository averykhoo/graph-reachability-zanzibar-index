import cProfile, pstats, sys, warnings
from pathlib import Path
from sqlmodel import Session
from benchmarks import atlassian_scale_bench as base
from zanzibar.store.schema_io import open_graph_index
warnings.filterwarnings('ignore')
s = Session(base.make_engine(Path(sys.argv[1]), False))
w, rs = open_graph_index(s, 'bm')
pr = cProfile.Profile(); pr.enable()
w.lookup('member', 'organization', 'org1')
pr.disable()
pstats.Stats(pr).sort_stats('cumulative').print_stats(25)
