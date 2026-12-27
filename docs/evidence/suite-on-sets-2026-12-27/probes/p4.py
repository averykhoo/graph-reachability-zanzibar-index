import runpy, sys
from zanzibar.graphindex import residuesets
residuesets._owned = lambda session, store_id, ids: sorted(ids)
sys.argv=['p3']
runpy.run_path(__file__.replace('p4.py','p3.py'))
