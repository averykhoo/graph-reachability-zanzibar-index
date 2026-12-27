"""TK-372 S5 census: force every graph index store into the set form, from outside.
Loaded by being on PYTHONPATH (so child interpreters get it too). FS_MODE=on|off (off: count only),
FS_OUT: file the events are appended to (one line each, deduped per process)."""
import functools, importlib.abc, importlib.machinery, os, re, sys

_MODE = os.environ.get('FS_MODE')
_OUT = os.environ.get('FS_OUT')
_seen = set()


def _ev(kind, store='-'):
    test = os.environ.get('PYTEST_CURRENT_TEST', '-').rsplit(' (', 1)[0]
    line = f'{kind}\t{test}\t{store}\n'
    if line not in _seen:
        _seen.add(line)
        with open(_OUT, 'a') as f:
            f.write(line)


_ON = _MODE == 'on'


def _models(m):
    from sqlalchemy import event
    from sqlalchemy.engine import Engine
    pat = re.compile(r'^\s*insert(?:\s+or\s+\w+)?\s+into\s+"?(zanzibar_edge|zanzibar_residue_ref|zanzibar_reach_out)"?\b', re.I)
    unmark = re.compile(r'^\s*update\s+"?zanzibar_store"?\s+set\s+description', re.I)

    @event.listens_for(Engine, 'before_cursor_execute')
    def _count(conn, cursor, statement, parameters, context, executemany):
        hit = pat.match(statement)
        if hit:
            _ev('ins_' + hit.group(1).lower())
        elif unmark.match(statement):
            p = parameters[0] if executemany else parameters
            vals = list(p.values()) if isinstance(p, dict) else list(p)
            if vals and vals[0] == '':
                _ev('unmarked', str(vals[-1]))

    if _ON:
        @event.listens_for(m.IndexStore, 'before_insert')
        def _born(mapper, connection, target):
            from zanzibar.graphindex.pairform import SETS_FORM
            target.description = SETS_FORM
            _ev('forced_born', target.id)


def _ensure_row(session, store_id):
    from sqlalchemy import insert, select
    from zanzibar.graphindex.models import IndexStore
    from zanzibar.graphindex.pairform import SETS_FORM
    t = IndexStore.__table__
    if session.connection().execute(select(t.c.id).where(t.c.id == store_id)).first() is None:
        session.connection().execute(insert(t).values(id=store_id, description=SETS_FORM))
        _ev('forced_norow', store_id)


def _core(m):
    real = m.ReachabilityIndex._lock_and_read_form

    @functools.wraps(real)
    def _lock_and_read_form(self):
        got = real(self)
        if _ON and not got:
            from sqlalchemy import select
            from zanzibar.graphindex.models import IndexStore
            from zanzibar.graphindex import pairform
            t = IndexStore.__table__
            have = self.session.connection().execute(
                select(t.c.id).where(t.c.id == self.store_id)).first()
            if have is None:
                _ensure_row(self.session, self.store_id)
            else:       # a row made by something the ORM listener did not see
                pairform.set_form(self.session, self.store_id, sets=True)
                _ev('forced_late', self.store_id)
            got = True
        _ev('lock_sets' if got else 'lock_rows', self.store_id)
        return got

    m.ReachabilityIndex._lock_and_read_form = _lock_and_read_form


class _Proxy:
    def __init__(self, real, **over):
        self._real = real
        self.__dict__.update(over)

    def __getattr__(self, name):
        return getattr(self._real, name)


def _bulk(m):
    if not _ON:
        return
    fn = m.bulk_build
    while fn is not None:
        if fn.__kwdefaults__ and 'pair_sets' in fn.__kwdefaults__:
            fn.__kwdefaults__['pair_sets'] = True
            break
        fn = getattr(fn, '__wrapped__', None)
    else:
        raise RuntimeError('bulk_build has no pair_sets default to change')
    real = m.pairform

    def set_form(session, store_id, *, sets):
        if sets:
            _ensure_row(session, store_id)
            _ev('forced_bulk', store_id)
        real.set_form(session, store_id, sets=sets)

    m.pairform = _Proxy(real, set_form=set_form)


def _build(m):
    if not _ON:
        return
    real = m.pairform

    def set_form(session, store_id, *, sets):
        if not sets:            # rebuild_index unmarks before an incremental re-build
            _ev('kept_marked_on_rebuild', store_id)
            return
        real.set_form(session, store_id, sets=sets)

    m.pairform = _Proxy(real, set_form=set_form)


_PATCH = {'zanzibar.graphindex.models': _models, 'zanzibar.graphindex.core': _core,
          'zanzibar.graphindex.bulk_build': _bulk, 'zanzibar.store.build': _build}


class _Finder(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path, target=None):
        if name not in _PATCH:
            return None
        spec = importlib.machinery.PathFinder.find_spec(name, path)
        if spec is None:
            return None
        loader = spec.loader
        run = loader.exec_module

        def exec_module(module):
            run(module)
            _PATCH[name](module)
            _ev('patched', name)

        loader.exec_module = exec_module
        return spec


if _MODE and _OUT:
    sys.meta_path.insert(0, _Finder())
