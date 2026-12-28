"""Time and peak extra memory of checks and lookups on a built pair-set store, one question to
a process, each answer sampled against the reference oracle.

    python -m benchmarks.pair_reads --db COPY.db [--only CASE ...]

``--db`` is a SQLite file that ``benchmarks.pair_build`` seeded, built as sets and checked. It
is marked as being in the set form if it is not yet, so give it a COPY. Row TK-369.
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
import subprocess
import sys
import time
import warnings
from pathlib import Path

from sqlalchemy import event, text
from sqlmodel import Session

from benchmarks import atlassian_scale_gen as gen
from benchmarks.pair_build import STORE, engine_of, status_mb
from zanzibar.graphindex.pairform import SETS_FORM
from zanzibar.store.schema_io import open_graph_index

USER, TICKET, VIEW = ('...', 'user'), 'ticket', 'can_view'
LOOKUPS = tuple(f'{what}:{who}' for what, who in (
    ('see-names', 'typical'), ('see-names', 'heavy'), ('see-bitmap', 'typical'),
    ('see-bitmap', 'heavy'), ('see-lookup', 'typical'), ('see-lookup', 'heavy'),
    ('who-names', 'typical'), ('who-names', 'heavy'), ('who-bitmap', 'typical'),
    ('who-bitmap', 'heavy'), ('who-lookup', 'typical'), ('who-lookup', 'heavy')))


def rows(session, sql: str, **values) -> list:
    return session.execute(text(sql), dict(values, s=STORE)).all()


def oracle_says(session, schema: str, user: str, ticket: str) -> bool:
    """The oracle over the tuples walked back from the ticket. Another user's own tuples cannot
    change what this one has, so they are left out."""
    from tests.oracle import Oracle, OracleTuple
    todo, met, facts = [(TICKET, ticket)], {(TICKET, ticket)}, []
    while todo:
        type_, name = todo.pop()
        for sp, st, sn, rel in rows(
                session, 'select subject_predicate, subject_type, subject_name, relation from '
                'zanzibar_relation_tuple where store_id = :s and object_type = :t and '
                "object_name = :n and (subject_type <> 'user' or subject_name in (:u, '*'))",
                t=type_, n=name, u=user):
            facts.append(OracleTuple(sp, st, sn, rel, type_, name))
            if st != 'user' and (st, sn) not in met:
                met.add((st, sn))
                todo.append((st, sn))
    return Oracle(schema, facts).check('...', 'user', user, VIEW, TICKET, ticket)


def choose(session, widx) -> dict:
    """A typical and a heavy person (by the number of groups), and a typical and a heavy ticket
    (by the number of viewers among a sample)."""
    by_groups = rows(
        session, 'select subject_name, count(*) as n from zanzibar_relation_tuple where '
        "store_id = :s and subject_type = 'user' and subject_name <> '*' and "
        "object_type = 'group' group by subject_name order by n, subject_name")
    r = random.Random(5)
    tickets = sorted(n for n, in rows(
        session, "select name from zanzibar_node_v2 where store_id = :s and type = 'ticket' and "
        "predicate = :p and wildcard = ''", p=VIEW))
    sampled = []
    for t in r.sample(tickets, 40):
        names, everyone, excluded = widx._reverse_names(VIEW, TICKET, t, 'user', '...')
        sampled.append((len(names), t, everyone))
    sampled.sort()
    return {'people': {'typical': by_groups[len(by_groups) // 2][0], 'heavy': by_groups[-1][0]},
            'groups': {'typical': by_groups[len(by_groups) // 2][1], 'heavy': by_groups[-1][1]},
            'tickets': {'typical': sampled[len(sampled) // 2][1], 'heavy': sampled[-1][1]},
            'viewers in the sample': [sampled[0][0], sampled[len(sampled) // 2][0],
                                      sampled[-1][0]],
            'everyone in the sample': sum(e for _, _, e in sampled),
            'tickets with a viewer relation': len(tickets)}


def sample_check(session, schema, wants: dict[tuple[str, str], bool]) -> dict:
    """``{(user, ticket): answer}`` against the oracle."""
    wrong = [(u, t, got) for (u, t), got in wants.items()
             if oracle_says(session, schema, u, t) is not got]
    return {'sampled': len(wants), 'allow': sum(wants.values()), 'wrong': len(wrong),
            'first wrong': wrong[:5]}


def bitmap_size(got) -> int:
    return len(got.bitmap())


def measured(work, repeats: int) -> tuple[object, dict]:
    """``work()``'s first result, its times in ms, and the peak of memory over what the process
    held before the first call."""
    Path('/proc/self/clear_refs').write_text('5')
    before = status_mb('self', 'VmRSS')
    times, result = [], None
    for i in range(repeats):
        t = time.perf_counter()
        got = work()
        times.append((time.perf_counter() - t) * 1000)
        if i == 0:
            result, extra = got, status_mb('self', 'VmHWM') - before
    return result, {'ms': [round(t, 1) for t in times], 'extra_mb': round(extra, 1)}


def one(session, widx, schema: str, case: str, picked: dict) -> dict:
    what, who = case.split(':')
    user, ticket = picked['people'][who], picked['tickets'][who]
    seen = [0]

    def heard(*_args):
        seen[0] += 1

    widx.check(*USER, 'nobody', VIEW, TICKET, ticket)     # plan, imports, connection
    event.listen(session.get_bind(), 'before_cursor_execute', heard)
    out: dict = {'case': case}

    def timed(work, repeats: int):
        result, cost = measured(work, repeats)
        cost['statements_per_call'] = seen[0] / repeats     # before the sampling queries
        return result, cost

    if what.startswith('see'):
        if what == 'see-names':
            (names, everything), cost = timed(
                lambda: widx._forward_names('...', 'user', user, TICKET, VIEW), 3)
            size, listed = len(names), names
            out['everything'] = everything
        elif what == 'see-bitmap':
            got, cost = timed(lambda: widx.lookup_bitmap(
                *USER, user, object_type=TICKET, relation=VIEW), 3)
            size, listed = bitmap_size(got), None
            out['bytes'] = len(got.ids)
            out['unmapped'] = len(got.unmapped)
        else:
            got, cost = timed(lambda: widx.lookup(*USER, user), 1)
            size, listed = len(got.node_ids), None
            out['markers'] = len(got.markers)
        if listed is not None:
            r = random.Random(7)
            all_names = [n for n, in rows(
                session, "select name from zanzibar_node_v2 where store_id = :s and type = "
                "'ticket' and predicate = :p and wildcard = '' and id % 97 = 0", p=VIEW)]
            inside = r.sample(sorted(listed), min(25, len(listed)))
            outside = [n for n in r.sample(all_names, min(400, len(all_names)))
                       if n not in listed][:25]
            out['oracle'] = sample_check(session, schema, {
                (user, t): t in listed or everything for t in inside + outside})
    else:
        if what == 'who-names':
            (names, everyone, excluded), cost = timed(
                lambda: widx._reverse_names(VIEW, TICKET, ticket, 'user', '...'), 3)
            size = len(names)
            out['everyone'], out['excluded'] = everyone, len(excluded)
            r = random.Random(7)
            people = [n for n, in rows(
                session, "select name from zanzibar_node_v2 where store_id = :s and type = 'user' "
                "and predicate = '...' and wildcard = ''")]
            inside = r.sample(sorted(names), min(25, len(names)))
            inside += r.sample(sorted(excluded), min(10, len(excluded)))
            outside = [n for n in r.sample(people, min(400, len(people)))
                       if n not in names][:25]
            out['oracle'] = sample_check(session, schema, {
                (u, ticket): u in names or (everyone and u not in excluded)
                for u in inside + outside})
        elif what == 'who-bitmap':
            got, cost = timed(lambda: widx.lookup_reverse_bitmap(
                VIEW, TICKET, ticket, subject_type='user'), 3)
            size = bitmap_size(got)
            out['bytes'] = len(got.ids)
            out['unmapped'] = len(got.unmapped)
        else:
            got, cost = timed(lambda: widx.lookup_reverse(VIEW, TICKET, ticket), 1)
            size = len(got.node_ids)
            out['markers'], out['excluded'] = len(got.markers), len(got.excluded_node_ids)
    return dict(out, size=size, **cost)


def checks(session, widx, schema: str) -> dict:
    """200 checks: half between a ticket and one of its viewers, half between random ones."""
    r = random.Random(11)
    tickets = [n for n, in rows(
        session, 'select object_name from zanzibar_relation_tuple where store_id = :s and '
        "object_type = 'ticket' and relation = 'project'")]
    leveled = [n for n, in rows(
        session, 'select object_name from zanzibar_relation_tuple where store_id = :s and '
        "object_type = 'ticket' and relation = 'security_level'")]
    people = [n for n, in rows(
        session, "select name from zanzibar_node_v2 where store_id = :s and type = 'user' and "
        "predicate = '...' and wildcard = ''")]
    asked = []
    # half of them tickets with a security level, where refusals are
    for t in [*r.sample(tickets, min(50, len(tickets))),
              *r.sample(leveled, min(50, len(leveled)))]:
        names, _, _ = widx._reverse_names(VIEW, TICKET, t, 'user', '...')
        if names:
            asked.append((r.choice(sorted(names)), t))
        asked.append((r.choice(people), t))
    seen = [0]

    def heard(conn, cursor, statement, *_args):
        seen[0] += 1

    event.listen(session.get_bind(), 'before_cursor_execute', heard)
    times: dict[bool, list[float]] = {True: [], False: []}
    answers = {}

    def all_of_them():
        for user, ticket in asked:
            t = time.perf_counter()
            got = widx.check(*USER, user, VIEW, TICKET, ticket)
            times[got].append((time.perf_counter() - t) * 1000)
            answers[user, ticket] = got

    _, cost = measured(all_of_them, 1)
    statements = seen[0] / len(asked)
    out = {'case': 'check', 'questions': len(asked), 'statements_per_check': statements,
           'extra_mb': cost['extra_mb']}
    for answer, name in ((True, 'allow'), (False, 'deny')):
        got = sorted(times[answer])
        if not got:
            out[name] = {'n': 0}
            continue
        out[name] = {'n': len(got), 'median_ms': round(statistics.median(got), 2),
                     'p99_ms': round(got[int(len(got) * 0.99)], 2), 'max_ms': round(got[-1], 2)}
    out['oracle'] = sample_check(session, schema,
                                 dict(r.sample(sorted(answers.items()), min(60, len(answers)))))
    return out


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog='python -m benchmarks.pair_reads')
    p.add_argument('--db', required=True)
    p.add_argument('--only', nargs='*', default=['check', *LOOKUPS])
    p.add_argument('--picked', help='(one case in this process) the chosen people and tickets')
    a = p.parse_args(argv)
    warnings.simplefilter('ignore')
    eng = engine_of('sqlite', a.db)
    with eng.begin() as c:
        c.execute(text('update zanzibar_store_v2 set description = :form where id = :s '
                       'and description <> :form'), {'form': SETS_FORM, 's': STORE})
    schema = gen.schema_text('jira')
    with Session(eng) as s:
        widx, _ = open_graph_index(s, STORE)
        assert widx.idx.sets_form
        if a.picked:
            case = a.only[0]
            picked = json.loads(a.picked)
            got = checks(s, widx, schema) if case == 'check' \
                else one(s, widx, schema, case, picked)
            print(json.dumps(got), flush=True)
            return
        picked = choose(s, widx)
        print(json.dumps(dict(picked, case='chosen')), flush=True)
    eng.dispose()
    for case in a.only:
        got = subprocess.run(
            [sys.executable, '-m', 'benchmarks.pair_reads', '--db', a.db, '--only', case,
             '--picked', json.dumps(picked)], capture_output=True, text=True, timeout=3600)
        print(got.stdout.strip() or json.dumps(
            {'case': case, 'exit': got.returncode, 'error': got.stderr[-1500:]}), flush=True)


if __name__ == '__main__':
    main()
