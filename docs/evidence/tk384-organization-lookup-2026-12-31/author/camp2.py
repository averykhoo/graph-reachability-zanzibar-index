import sys, runpy, random
import tests.test_tk356_group_reads as g
import tests.test_tk384_self_sets as t
g._graph_worlds = t._worlds
sys.argv = [sys.argv[0], *sys.argv[1:]]
runpy.run_path('/tmp/claude-0/s/568974596689/scratchpad/tk384/camp.py', run_name='__main__')
