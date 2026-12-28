"""Make ``sqlite.sql`` and ``postgresql.sql``, a database as published zanzibar-index 0.1.3
leaves it, for tests/test_tk372_old_tables_stay.py (TK-372). Run it in a venv of its own:

    python -m venv V && V/bin/pip install zanzibar-index==0.1.3 psycopg2-binary
    V/bin/python make_dumps.py postgresql+psycopg2://postgres@127.0.0.1:PORT/EMPTY_DATABASE

The second database must be empty and ``pg_dump`` on PATH (or named in ``PG_DUMP``). Keep
``SCHEMA`` and ``TUPLES`` equal to the test's.
"""
import os
import sqlite3
import subprocess
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path

from sqlalchemy import create_engine, make_url
from sqlmodel import Session, SQLModel

from zanzibar.graphindex.outbox import outbox_watermark
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.store import Store, TupleSource, save_schema
from zanzibar.store.schema_io import open_graph_index

SCHEMA = '''
model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define banned: [user]
    define viewer: [user, user:*, group#member] but not banned
'''
#: What the stores ``a`` and ``b`` hold at the end.
TUPLES = (('user:alice', 'member', 'group:eng'), ('group:eng#member', 'viewer', 'doc:1'),
          ('user:*', 'viewer', 'doc:2'), ('user:mallory', 'banned', 'doc:2'),
          ('user:bob', 'viewer', 'doc:3'))


def fill(url: str) -> None:
    engine = create_engine(url)
    SQLModel.metadata.create_all(engine)
    for name in ('a', 'b'):                        # two stores with an index each
        with Session(engine) as s:
            store = Store(s, name, schema=SCHEMA)
            for t in TUPLES:
                store.add_tuple(*t)
            store.add_tuple('user:carol', 'viewer', 'doc:3')
            store.remove_tuple('user:carol', 'viewer', 'doc:3')
    with Session(engine) as s:                     # tuples and a log, no index
        save_schema(s, 'src', SCHEMA)
        s.commit()
        source = TupleSource(s, 'src')
        for t in TUPLES:
            source.add(*t)
            s.commit()
    with Session(engine) as s:                     # an index written directly: no cursor
        save_schema(s, 'raw', SCHEMA)
        widx, ruleset = open_graph_index(s, 'raw')
        mark = outbox_watermark(s, 'raw')
        widx.add_tuple('...', 'user', 'dan', 'member', 'group', 'raw')
        DeltaProcessor(widx, ruleset.compiled).run_cascade(mark)
        s.commit()
    engine.dispose()


def main(pg_url: str) -> None:
    assert version('zanzibar-index') == '0.1.3', version('zanzibar-index')
    here = Path(__file__).resolve().parent
    head = '-- made by make_dumps.py with zanzibar-index 0.1.3; do not edit\n'
    with tempfile.TemporaryDirectory() as tmp:
        fill(f'sqlite:///{tmp}/old.db')
        with sqlite3.connect(f'{tmp}/old.db') as db:
            (here / 'sqlite.sql').write_text(head + '\n'.join(db.iterdump()) + '\n', newline='\n')
    fill(pg_url)
    url = make_url(pg_url)
    dump = subprocess.run(
        [os.environ.get('PG_DUMP', 'pg_dump'), '--inserts', '--no-owner', '--no-privileges',
         '-h', url.host, '-p', str(url.port), '-U', url.username, url.database],
        check=True, capture_output=True, text=True).stdout
    # Only the statements: no comments, no session settings, no psql commands.
    kept = [line for line in dump.splitlines()
            if line and not line.startswith(('--', 'SET ', '\\', 'SELECT pg_catalog.set_config'))]
    (here / 'postgresql.sql').write_text(head + '\n'.join(kept) + '\n', newline='\n')


if __name__ == '__main__':
    main(sys.argv[1])
