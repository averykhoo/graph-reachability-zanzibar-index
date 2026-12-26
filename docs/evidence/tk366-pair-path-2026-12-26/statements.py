"""A pytest plugin: for each test, how many statements it issued and a hash of their text and
parameters, appended to the file ``ZANZIBAR_STATEMENTS``. Run the same test modules in the old
and the new tree and compare the files:

    ZANZIBAR_STATEMENTS=OUT PYTHONHASHSEED=0 python -m pytest -p statements <modules>
"""
import hashlib
import os
import re

import pytest
from sqlalchemy import event
from sqlalchemy.engine import Engine

from differential_plain import plain

_log: list[str] = []


@event.listens_for(Engine, 'before_cursor_execute')
def _statement(conn, cursor, sql, params, context, many):
    # Paths of temporary files and object addresses differ from run to run.
    _log.append(re.sub(r'0x[0-9a-f]+|/tmp/\S+', 'X', f'{sql} | {plain(params)!r}'))


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item):
    _log.clear()
    try:
        yield
    finally:
        sha = hashlib.sha256('\n'.join(_log).encode()).hexdigest()[:16]
        with open(os.environ['ZANZIBAR_STATEMENTS'], 'a') as out:
            out.write(f'{item.nodeid} {len(_log)} {sha}\n')
