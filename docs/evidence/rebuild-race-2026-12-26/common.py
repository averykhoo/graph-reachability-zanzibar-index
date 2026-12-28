import functools, sys, warnings, random, os
warnings.simplefilter('ignore')
from sqlalchemy import create_engine, event, text
from sqlmodel import Session, SQLModel, select
from tests.test_tk369_pair_reads import _build, World, DOCS, FACTS, docs, ask, _keys
from tests.test_bulk_build import _seed_source
from zanzibar.graphindex import *
from zanzibar.graphindex.pairform import SETS_FORM, set_form
from zanzibar.graphindex import pairreads, pairsets, invariants
from zanzibar.graphindex.models import *
from zanzibar.store import *
import zanzibar.store
# the server and a database that may be wiped: RACE_DSN=postgresql+psycopg2://user@host:port/
PG=os.environ.get('RACE_DSN','postgresql+psycopg2://postgres@127.0.0.1:5571/')
def fresh(url):
    e=create_engine(url)
    if url.startswith('post'):
        with e.begin() as c: c.exec_driver_sql('drop schema public cascade; create schema public')
    SQLModel.metadata.create_all(e)
    return e
