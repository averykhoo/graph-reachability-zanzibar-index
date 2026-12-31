"""plant.py run.py ...: the prototype with one planted difference (one subject left out of one row
block), so that the comparison has something to find."""
import runpy, sys
from pyroaring import BitMap
from zanzibar.graphindex import bulkproto
_change = bulkproto.change_row
done = []
def change_row(row, who, paths, direct):
    if not done and len(who) > 1 and paths > 0 and not direct:
        done.append(1)
        who = who - BitMap([who.max()])
        print('PLANTED: one subject left out of one row', flush=True)
    return _change(row, who, paths, direct)
bulkproto.change_row = change_row
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name='__main__')
