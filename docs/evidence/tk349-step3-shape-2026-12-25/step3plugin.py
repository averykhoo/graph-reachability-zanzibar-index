import os, sys
sys.path.insert(0, os.path.dirname(__file__))
import step3
step3.install(os.environ['STEP3'])
def pytest_unconfigure(config): print('STEP3', os.environ['STEP3'], dict(step3.STAT))
