"""gen.py's comparison with the bound and the chunk size made tiny. small.py KEPT CHUNK s0 s1 out"""
import sys, os; sys.path.insert(0, os.path.dirname(__file__)); os.environ['STARRY']='1'
import gen
if os.environ.get('SCH') == '2': import gen2
from zanzibar.graphindex import wildcard, core
wildcard.ROWS_KEPT = int(sys.argv[1]); core.IDS_PER_STATEMENT = int(sys.argv[2]); sys.argv[1:3] = []
gen.main()
