"""pytest -p bulk_plugin: the prototype on for every test, with its thresholds at zero. The tests'
recorder of changes (tests/changes.py) listens at ``unheard.add``; the prototype feeds sets past
it, so the same pairs are also given to the recorder here (the real set feed still does the work)."""
import collections, os
os.environ.setdefault('BULK_MIN_BLOCK', '0')
os.environ.setdefault('BULK_MIN_PEOPLE', '0')
from zanzibar.graphindex import bulkproto
TOTAL = collections.Counter()
_feed = bulkproto.feed_sets
def feed_sets(m, groups):
    _feed(m, groups)
    from tests.changes import SEEN, Change
    if SEEN.on:
        named = m._named
        SEEN.extend(Change('ADDED' if sign > 0 else 'REMOVED', s, o, *named(s), *named(o), m.store_id)
                    for (sign, who), objects in groups.items() for o in objects for s in who)
def pytest_configure(config):
    bulkproto.feed_sets = feed_sets
    bulkproto.install()
def pytest_runtest_teardown(item):
    TOTAL.update(bulkproto.STATS); bulkproto.STATS.clear()
def pytest_terminal_summary(terminalreporter):
    terminalreporter.write_line(f'BULK {dict(TOTAL)}')
