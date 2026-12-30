import os, collections
os.environ.setdefault('BULK_MIN_BLOCK', '0')
from zanzibar.graphindex import bulkproto
TOTAL = collections.Counter()
def pytest_configure(config):
    bulkproto.install()
def pytest_runtest_teardown(item):
    TOTAL.update(bulkproto.STATS); bulkproto.STATS.clear()
def pytest_terminal_summary(terminalreporter):
    terminalreporter.write_line(f'BULK {dict(TOTAL)}')
