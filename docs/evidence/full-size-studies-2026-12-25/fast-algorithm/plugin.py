import os, sys
sys.path.insert(0, os.path.dirname(__file__))
import topo
topo.install(); topo.SAB = os.environ.get('TOPO_SAB') or None
def pytest_unconfigure(config): print('TOPO', topo.SAB, dict(topo.STAT))
