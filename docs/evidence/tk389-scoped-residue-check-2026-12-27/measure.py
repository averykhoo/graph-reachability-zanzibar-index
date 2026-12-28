"""What the ``residue`` paranoia tier costs one write into a built index (TK-389): statements and
time of its check at commit, inside the production apply step of ``full_writes.py`` (TK-370).

    python measure.py COPY.sets KIND...

Give it a COPY that ``docs/evidence/tk382-ref-sets-2026-12-27/convert.py`` has converted: it
writes. KIND is one of ``full_writes.KINDS``."""
import sys
import time
import warnings
from pathlib import Path

from sqlalchemy import event
from sqlmodel import Session, create_engine, select

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tk370-pair-writes-2026-12-26'))
from full_writes import S, tuples

from zanzibar.graphindex import residuecheck
from zanzibar.graphindex.invariants import install_paranoia
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.store.apply import advance_index
from zanzibar.store.models import IndexCursor, TupleLog
from zanzibar.store.schema_io import open_graph_index


def main():
    path, kinds = sys.argv[1], sys.argv[2:]
    warnings.simplefilter('ignore')
    engine = create_engine(f'sqlite:///{path}')
    seen = []
    event.listen(engine, 'before_cursor_execute',
                 lambda c, cur, stmt, p, ctx, many: seen.append(stmt))
    spent = {}

    def timed(name, real):
        def run(*a, **kw):
            n, t0 = len(seen), time.perf_counter()
            try:
                return real(*a, **kw)
            finally:
                spent[name] = (len(seen) - n, time.perf_counter() - t0)
        return run

    residuecheck.check_residue_touched = timed('residue', residuecheck.check_residue_touched)
    with Session(engine) as s:
        widx, ruleset = open_graph_index(s, S)
        proc = DeltaProcessor(widx, ruleset.compiled)
        guard = install_paranoia(s, S, widx.schema_info, level='residue')
        guard.before_commit = timed('tier', guard.before_commit)
        for kind in kinds:
            _, writes = tuples(s, kind)
            s.rollback()
            ops = [('ADD', t) for t in writes] + [('REMOVE', t) for t in reversed(writes)]
            for op, (sp, st, sn, rel, ot, on) in ops:
                s.add(TupleLog(store_id=S, op=op, subject_predicate=sp, subject_type=st,
                               subject_name=sn, relation=rel, object_type=ot, object_name=on))
                s.commit()
                cursor = s.exec(select(IndexCursor).where(IndexCursor.index_store_id == S)).one()
                spent.clear()
                seen[:] = []
                t0 = time.perf_counter()
                with widx.idx.fanout_cap_suspended():
                    advance_index(s, cursor, widx, ruleset, proc)
                s.commit()
                took = time.perf_counter() - t0
                tier, part = spent['tier'], spent.get('residue', (0, 0.0))
                print(f'{kind} {op} {sn} {rel} {ot}:{on}: write {took:.3f} s, {len(seen)} '
                      f'statements; of them the tier at commit {tier[1] * 1000:.1f} ms, '
                      f'{tier[0]} statements (residue part {part[1] * 1000:.1f} ms, '
                      f'{part[0]} statements)', flush=True)
                s.rollback()


if __name__ == '__main__':
    main()
