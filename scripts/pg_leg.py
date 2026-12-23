#!/usr/bin/env python3
"""The PostgreSQL leg of the gate: which modules it runs, and proof that they used the server.

`formal/verify.sh pg` (TK-343, 2026-12-23) calls this file; the floors live there, not here.

    python scripts/pg_leg.py --modules                # the server-backed test modules
    python scripts/pg_leg.py --probe                  # ZANZIBAR_TEST_DSN answers, as PostgreSQL
    python scripts/pg_leg.py --check-evidence F --min-tests N
    pytest -p scripts.pg_leg ...                      # the plugin that writes F

WHICH MODULES (`server_modules`). Derived, never listed: a `tests/**/test_*.py` module is
server-backed when it imports `tests/dbengine.py` (the one seam that turns
`ZANZIBAR_TEST_DSN` into an engine), directly or through another module under `tests/`. So a
new server-backed module joins by itself. Imports are read with `ast`, so a comment or a
docstring that mentions the seam does not count.

A module that names the DSN variable in CODE without importing the seam is undecidable from
here (it may open its own connection, or only scrub the environment), so it is an ERROR until
`NOT_SERVER_BACKED` says why it stays out. A stale entry there is an error too.

PROOF THAT THE SERVER WAS USED. `tests/dbengine.py::shared_engine` falls back to SQLite when
it sees no DSN, and those modules pass on SQLite, so "N passed" says nothing about PostgreSQL.
The plugin listens to every SQLAlchemy connection-pool checkout and records, per module, how
many tests held a connection made by a PostgreSQL driver. `--check-evidence` is red when the
file is missing, when a derived module has no such test, or when fewer than N tests had one.
Pinned, with the sabotage outputs, by tests/test_tk343_pg_phase.py.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SEAM = "tests.dbengine"
DSN_ENV_VAR = "ZANZIBAR_TEST_DSN"
EVIDENCE_ENV_VAR = "ZANZIBAR_PG_EVIDENCE"

#: Modules the rules above would catch that do NOT belong in the leg, with the reason.
NOT_SERVER_BACKED = {
    "tests/test_tk99_floor_ratchet.py": "sets the variable only to prove doc_counts scrubs it",
    "tests/test_tk325_team_profile.py": "only deletes the variable, to test the refusal without it",
    "tests/test_tk343_pg_phase.py": "tests this leg's own tooling; needs no server",
}


class PgLegError(RuntimeError):
    """The leg cannot say what to run, or cannot prove what ran."""


# --------------------------------------------------------------------------- #
# derivation
# --------------------------------------------------------------------------- #
def _imported_modules(tree: ast.AST, package: str) -> set[str]:
    """Every dotted name an import statement could mean; `package` resolves relative ones."""
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parts = package.split(".")
                parts = parts[:len(parts) - node.level + 1]
                base = ".".join(parts + ([base] if base else []))
            out.add(base)
            out |= {f"{base}.{a.name}" for a in node.names}
    return out


def _names_the_dsn_in_code(tree: ast.AST) -> bool:
    prose = {id(n.value) for n in ast.walk(tree)
             if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)}
    return any(isinstance(n, ast.Constant) and isinstance(n.value, str)
               and DSN_ENV_VAR in n.value and id(n) not in prose for n in ast.walk(tree))


def server_modules(repo: Path = REPO_ROOT, excluded: dict[str, str] | None = None) -> list[str]:
    """The repo-relative test modules the `pg` phase runs, sorted. Raises when undecidable."""
    excluded = NOT_SERVER_BACKED if excluded is None else excluded
    imports: dict[str, set[str]] = {}
    paths: dict[str, str] = {}
    names_dsn: set[str] = set()
    for path in sorted((repo / "tests").rglob("*.py")):
        rel = path.relative_to(repo).as_posix()
        dotted = rel[:-3].replace("/", ".")
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
        paths[dotted] = rel
        imports[dotted] = _imported_modules(tree, dotted.rpartition(".")[0])
        if _names_the_dsn_in_code(tree):
            names_dsn.add(dotted)
    if SEAM not in paths:
        raise PgLegError(f"{SEAM} is gone: nothing can be derived from it")
    backed = {SEAM}
    while True:
        more = {m for m, names in imports.items() if m not in backed and names & backed}
        if not more:
            break
        backed |= more
    is_test = {m: r for m, r in paths.items() if r.rpartition("/")[2].startswith("test_")}
    found = {is_test[m] for m in backed if m in is_test}
    unclear = {is_test[m] for m in names_dsn if m in is_test} - found
    stale = sorted(set(excluded) - found - unclear)
    if stale:
        raise PgLegError(f"NOT_SERVER_BACKED names {stale}, which no rule catches any more: "
                         f"remove the entry")
    unclear -= set(excluded)
    if unclear:
        raise PgLegError(
            f"{sorted(unclear)} name {DSN_ENV_VAR} in code but do not import {SEAM}: use the "
            f"seam to reach the server, or add the module to "
            f"scripts/pg_leg.py::NOT_SERVER_BACKED with the reason it needs none")
    modules = sorted(found - set(excluded))
    if not modules:
        raise PgLegError("derived no server-backed module at all")
    return modules


# --------------------------------------------------------------------------- #
# the server is there, and is PostgreSQL
# --------------------------------------------------------------------------- #
def probe(dsn: str | None) -> str:
    """The server's version string. Never puts the password in a message."""
    if not dsn:
        raise PgLegError(f"{DSN_ENV_VAR} is not set")
    import sqlalchemy as sa
    try:
        url = sa.engine.make_url(dsn)
    except sa.exc.ArgumentError:
        raise PgLegError(f"{DSN_ENV_VAR} is not a database URL") from None
    if url.get_backend_name() != "postgresql":
        raise PgLegError(f"{DSN_ENV_VAR} names a {url.get_backend_name()} database, "
                         f"not a PostgreSQL server")
    engine = sa.create_engine(url)
    try:
        with engine.connect() as conn:
            return str(conn.exec_driver_sql("SHOW server_version").scalar())
    except sa.exc.SQLAlchemyError as exc:
        raise PgLegError(f"no usable server at {url.render_as_string(hide_password=True)}: "
                         f"{exc}") from None
    finally:
        engine.dispose()


# --------------------------------------------------------------------------- #
# evidence: a pytest plugin, and its reader
# --------------------------------------------------------------------------- #
def is_server_connection(dbapi_connection: object) -> bool:
    """Was this DBAPI connection made by a PostgreSQL driver (psycopg2 or psycopg)?"""
    return type(dbapi_connection).__module__.split(".")[0] in ("psycopg2", "psycopg")


class _Recorder:
    def __init__(self) -> None:
        self.current: str | None = None
        self.on_server: dict[str, set[str]] = {}

    def checkout(self, dbapi_connection, _record, _proxy) -> None:
        # Worker threads of the running test land here too, which is why the test is kept
        # on the recorder and not in a thread-local.
        if self.current is not None and is_server_connection(dbapi_connection):
            self.on_server.setdefault(self.current.split("::", 1)[0], set()).add(self.current)

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_protocol(self, item):
        self.current = item.nodeid
        try:
            return (yield)
        finally:
            self.current = None

    def pytest_sessionfinish(self) -> None:
        Path(os.environ[EVIDENCE_ENV_VAR]).write_text(
            json.dumps({m: len(t) for m, t in sorted(self.on_server.items())}), encoding="utf-8")


def pytest_configure(config) -> None:
    if os.environ.get(EVIDENCE_ENV_VAR):
        from sqlalchemy import event
        from sqlalchemy.pool import Pool
        recorder = _Recorder()
        event.listen(Pool, "checkout", recorder.checkout)
        config.pluginmanager.register(recorder, "zanzibar-pg-evidence")


def check_evidence(path: Path, modules: list[str], min_tests: int) -> str:
    try:
        seen = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PgLegError(f"no evidence that any test reached the server ({exc})") from None
    silent = [m for m in modules if not seen.get(m)]
    if silent:
        raise PgLegError(
            f"{len(silent)} of {len(modules)} module(s) never held a PostgreSQL connection, so "
            f"they passed on SQLite or not on a database at all: {silent}")
    total = sum(seen[m] for m in modules)
    if total < min_tests:
        raise PgLegError(f"only {total} test(s) held a PostgreSQL connection, below the floor "
                         f"of {min_tests}: part of the leg fell back to SQLite, or went away")
    return f"{total} test(s) in {len(modules)} module(s) held a PostgreSQL connection"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    what = ap.add_mutually_exclusive_group(required=True)
    what.add_argument("--modules", action="store_true", help="print the server-backed modules")
    what.add_argument("--probe", action="store_true", help="print the server's version")
    what.add_argument("--check-evidence", type=Path, metavar="FILE")
    ap.add_argument("--min-tests", type=int, default=1)
    args = ap.parse_args(argv)
    try:
        if args.modules:
            print("\n".join(server_modules()))
        elif args.probe:
            print(probe(os.environ.get(DSN_ENV_VAR)))
        else:
            print(check_evidence(args.check_evidence, server_modules(), args.min_tests))
    except PgLegError as exc:
        print(f"pg_leg: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
