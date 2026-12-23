"""TK-343: the PostgreSQL leg of the gate (`formal/verify.sh pg`, gate.yml's `postgres` job).

Four properties, none of which needs a server to check:

1. DERIVATION. The phase runs every tests/ module that can reach the server, by itself
   (`scripts/pg_leg.py::server_modules`); one it cannot classify is an error, not a silent gap.
2. NO SERVER, NO PASS. Without a DSN, or with one that is not PostgreSQL, the phase is red.
3. NO SILENT SQLITE. The same modules pass on SQLite, so a pass alone proves nothing: the phase
   is red unless the connections were made by a PostgreSQL driver.
4. WIRING. The CI job calls the phase and nothing else, and `gate_status.py` reports COVERED
   without `pg` but says under the verdict that it did not run.

The end-to-end tests run the real verify.sh with a ZANZIBAR_PY wrapper that answers for the
server and for pytest, and passes everything else (pg_leg.py's derivation and evidence check
included) to the real interpreter.

SABOTAGE 2026-12-23 (each restored and compared byte for byte), literal output. On a real
PostgreSQL 16.16, `verify.sh pg`:

  * `shared_engine` ignoring the DSN (`dsn = None`): `11 failed, 316 passed, 4 skipped`, the
    failures all in test_postgres_ha.py: the other nine modules pass on SQLite unnoticed.
  * only tests/test_tk157_store_adopt.py on SQLite: `327 passed, 4 skipped`, exactly the green
    run's counts, then `pg_leg: 1 of 10 module(s) never held a PostgreSQL connection, so they
    passed on SQLite or not on a database at all: ['tests/test_tk157_store_adopt.py']`, rc=1.

This module (29 passed unmutated):

  * derivation: helpers followed one step only -> 1 failed, `Right contains 2 more items, first
    extra item: 'tests/test_via_helper.py'`; the undecidable-module error or the
    stale-exclusion error dropped -> 1 failed each, `DID NOT RAISE PgLegError`;
    test_postgres_ha.py left out by hand -> 2 failed, `Extra items in the left set`.
  * no DSN made a quiet pass -> 1 failed [no-dsn], `'pg', 'PASSED' ... assert (0 != 0)`. (With
    only its `exit 1` removed all stay green: the probe refuses the empty DSN next.)
  * probe without its PostgreSQL check -> 1 failed, `no usable server at sqlite:///x.db`.
  * every connection counted as the server's -> 2 failed, `{'tests/test_...rrency.py': 2} == {}`.
  * a failed evidence check not failing the phase -> 4 failed [all-sqlite, no-plugin,
    stale-evidence, part-sqlite], `assert (0 != 0)`; the old evidence file not deleted ->
    1 failed [stale-evidence]; the on-server floor ignored -> 2 failed, [part-sqlite] among
    them; the plugin not loaded -> 9 failed.
  * MAX_TESTS_SKIPPED_ON_RDBMS=400 -> 1 failed [skipped]; MIN_PG_ALL ignored -> 1 failed [shrunk].
  * the CI job running pytest itself, or one unpinned action -> 1 failed each, the job test.
  * `pg` made required for COVERED -> 3 failed; the report silent about `pg` -> 4 failed.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import gate_status, pg_leg

REPO = Path(__file__).resolve().parent.parent
VERIFY_SH = REPO / "formal" / "verify.sh"
GATE_YML = REPO / ".github" / "workflows" / "gate.yml"
BASH = shutil.which("bash")


# --------------------------------------------------------------------------- #
# 1. Which modules
# --------------------------------------------------------------------------- #
def _tree(tmp_path: Path, files: dict[str, str]) -> Path:
    (tmp_path / "tests" / "sub").mkdir(parents=True)
    for name, text in {"dbengine.py": "", **files}.items():
        (tmp_path / "tests" / name).write_text(text, encoding="utf-8")
    return tmp_path


def test_a_module_joins_by_importing_the_seam_however_it_is_spelled(tmp_path):
    repo = _tree(tmp_path, {
        "test_from.py": "from tests.dbengine import shared_engine\n",
        "test_pkg.py": "from tests import dbengine\n",
        "test_plain.py": "import tests.dbengine as db\n",
        "test_rel.py": "from .dbengine import shared_engine\n",
        "test_late.py": "def test_x():\n    from tests.dbengine import shared_engine\n",
        "helpers.py": "from tests.dbengine import shared_engine\n",
        "test_via_helper.py": "from tests.helpers import engine\n",
        "test_via_test.py": "from tests.test_from import engine\n",
        "sub/test_deep.py": "from ..dbengine import shared_engine\n",
        "test_prose.py": '"""Set ZANZIBAR_TEST_DSN; see tests.dbengine."""\n# from tests.dbengine\n',
        "test_none.py": "import os\n",
    })
    assert pg_leg.server_modules(repo, {}) == [f"tests/{m}.py" for m in (
        "sub/test_deep", "test_from", "test_late", "test_pkg", "test_plain", "test_rel",
        "test_via_helper", "test_via_test")]


def test_a_module_that_names_the_dsn_in_code_must_be_classified(tmp_path):
    repo = _tree(tmp_path, {
        "test_ok.py": "import tests.dbengine\n",
        "test_own.py": "import os\nDSN = os.environ.get('ZANZIBAR_TEST_DSN')\n"})
    with pytest.raises(pg_leg.PgLegError, match=r"test_own\.py.*NOT_SERVER_BACKED"):
        pg_leg.server_modules(repo, {})
    assert pg_leg.server_modules(repo, {"tests/test_own.py": "why"}) == ["tests/test_ok.py"]


def test_a_stale_exclusion_and_an_empty_derivation_are_errors(tmp_path):
    repo = _tree(tmp_path, {"test_ok.py": "import tests.dbengine\n", "test_none.py": ""})
    with pytest.raises(pg_leg.PgLegError, match="no rule catches any more"):
        pg_leg.server_modules(repo, {"tests/test_none.py": "why"})
    with pytest.raises(pg_leg.PgLegError, match="no server-backed module at all"):
        pg_leg.server_modules(repo, {"tests/test_ok.py": "why"})


def test_the_live_tree_derives_every_module_that_imports_the_seam():
    """Against a plain text search, so the `ast` walk is not its own referee."""
    live = pg_leg.server_modules()
    textual = {p.relative_to(REPO).as_posix() for p in (REPO / "tests").rglob("test_*.py")
               if re.search(r"^\s*from tests\.dbengine import", p.read_text(encoding="utf-8"), re.M)}
    assert "tests/test_postgres_ha.py" in textual and len(textual) >= 10, textual
    assert textual - set(pg_leg.NOT_SERVER_BACKED) <= set(live)


# --------------------------------------------------------------------------- #
# 2 and 3. The server is real, and was used
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("dsn,why", [
    (None, "ZANZIBAR_TEST_DSN is not set"),
    ("sqlite:///x.db", "names a sqlite database"),
    ("not a url", "is not a database URL"),
    ("postgresql+psycopg2://u:hunter2@127.0.0.1:1/x", "no usable server at"),
])
def test_the_probe_refuses_anything_but_a_postgresql_server(dsn, why):
    with pytest.raises(pg_leg.PgLegError, match=why) as got:
        pg_leg.probe(dsn)
    assert "hunter2" not in str(got.value)


def test_a_sqlite_run_of_a_server_backed_module_leaves_no_evidence(tmp_path):
    """The fallback itself: no DSN, the module passes on SQLite, and the check is red."""
    evidence = tmp_path / "ev.json"
    env = {k: v for k, v in os.environ.items() if not k.startswith("ZANZIBAR_")}
    env[pg_leg.EVIDENCE_ENV_VAR] = str(evidence)
    module = "tests/test_concurrency.py"
    out = subprocess.run(
        [sys.executable, "-m", "pytest", "-c", "pytest.ini", "-p", "no:cacheprovider",
         "-p", "scripts.pg_leg", module, "-q"],
        cwd=REPO, env=env, capture_output=True, text=True, timeout=300)
    assert out.returncode == 0 and " passed" in out.stdout, out.stdout + out.stderr
    assert json.loads(evidence.read_text(encoding="utf-8")) == {}
    with pytest.raises(pg_leg.PgLegError, match="1 of 1 module.*never held a PostgreSQL"):
        pg_leg.check_evidence(evidence, [module], 1)


def test_the_recorder_counts_tests_that_held_a_server_connection():
    """The control for the test above: a PostgreSQL driver's connection IS evidence."""
    server = type("connection", (), {"__module__": "psycopg2.extensions"})()
    rec = pg_leg._Recorder()
    rec.checkout(server, None, None)                       # outside any test: not evidence
    rec.current = "tests/test_a.py::test_1"
    rec.checkout(object(), None, None)
    assert rec.on_server == {}
    rec.checkout(server, None, None)
    rec.checkout(server, None, None)
    assert rec.on_server == {"tests/test_a.py": {"tests/test_a.py::test_1"}}


def test_the_evidence_check_needs_every_module_and_the_floor(tmp_path):
    f = tmp_path / "ev.json"
    with pytest.raises(pg_leg.PgLegError, match="no evidence"):
        pg_leg.check_evidence(f, ["a"], 1)
    f.write_text('{"a": 5}', encoding="utf-8")
    with pytest.raises(pg_leg.PgLegError, match=r"1 of 2 module.*\['b'\]"):
        pg_leg.check_evidence(f, ["a", "b"], 1)
    with pytest.raises(pg_leg.PgLegError, match="only 5 test.*floor of 6"):
        pg_leg.check_evidence(f, ["a"], 6)
    assert pg_leg.check_evidence(f, ["a"], 5).startswith("5 test(s) in 1 module(s)")


def _verify_pg(tmp_path: Path, *, dsn: str | None = "postgresql://fake", passed: str = "{n} passed",
               evidence: dict | None = None, stale: dict | None = None, short: int = 0):
    """Run the real `verify.sh pg`; the wrapper is the server and pytest."""
    assert BASH, "bash is required: verify.sh is a bash script (Git Bash on Windows)"
    floor = int(re.search(r"^MIN_PG_ALL=(\d+)$", VERIFY_SH.read_text(encoding="utf-8"), re.M)[1])
    n = floor - short
    runs = tmp_path / "runs"
    runs.mkdir()
    if stale is not None:
        (runs / "pg-evidence.json").write_text(json.dumps(stale), encoding="utf-8")
    write = tmp_path / "write.json"
    if evidence is not None:
        write.write_text(json.dumps(evidence), encoding="utf-8")
    fake = tmp_path / "fakepy.sh"
    fake.write_bytes((
        "#!/bin/bash\n"
        'case "$*" in\n'
        '  *"pg_leg.py --probe"*) [ "$ZANZIBAR_TEST_DSN" = postgresql://fake ] '
        '&& { echo "16.0 (fake)"; exit 0; } ;;\n'
        f'  *--collect-only*) for ((i = 0; i < {n}; i++)); do echo "tests/test_x.py::t$i"; done; exit 0 ;;\n'
        f'  *"-p scripts.pg_leg"*) [ "$ZANZIBAR_PG_REQUIRED" = 1 ] || exit 9\n'
        f'    [ ! -f "{write.as_posix()}" ] || cp "{write.as_posix()}" "$ZANZIBAR_PG_EVIDENCE"\n'
        f'    echo "{passed.format(n=n, less=n - 9)} in 1.00s"; exit 0 ;;\n'
        "esac\n"
        f'exec "{Path(sys.executable).as_posix()}" "$@"\n').encode())
    fake.chmod(0o755)
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("ZANZIBAR_") and k != "PYTEST_ADDOPTS"}
    env.update(ZANZIBAR_GATE_RUNS_DIR=runs.as_posix(), ZANZIBAR_PY=fake.as_posix())
    if dsn is not None:
        env["ZANZIBAR_TEST_DSN"] = dsn
    out = subprocess.run([BASH, str(VERIFY_SH), "pg"], cwd=REPO, env=env, capture_output=True,
                         text=True, encoding="utf-8", errors="replace", timeout=300)
    row = (runs / "ledger.tsv").read_text(encoding="utf-8").splitlines()[-1].split("\t")
    assert row[2] == "pg", row
    return out.returncode, out.stdout + out.stderr, row


def _on_server(k: int = 1000) -> dict:
    return {m: k for m in pg_leg.server_modules()}


def test_the_phase_passes_when_the_server_was_used(tmp_path):
    """The control: every red below differs from this run in one thing."""
    rc, text, row = _verify_pg(tmp_path, evidence=_on_server())
    assert rc == 0 and row[3] == "PASSED", text[-3000:]
    assert "tests/test_postgres_ha.py" in text
    assert row[4].startswith("t2c:"), row
    assert {"pg=16.0", f"pg_modules={len(_on_server())}"} <= set(row[5].split()), row


@pytest.mark.parametrize("kw,needle", [
    ({"dsn": None}, "FAIL: the pg phase needs ZANZIBAR_TEST_DSN"),
    ({"dsn": "sqlite:///x.db"}, "FAIL: ZANZIBAR_TEST_DSN does not reach a PostgreSQL server"),
    ({"evidence": {}}, "FAIL: the pg tests passed, but not on the server"),
    ({"evidence": None}, "FAIL: the pg tests passed, but not on the server"),
    ({"stale": True}, "FAIL: the pg tests passed, but not on the server"),
    ({"evidence": 1}, "below the floor"),
    ({"short": 1}, "FAIL: the server-backed modules collect only"),
    ({"passed": "{less} passed, 9 skipped"}, "FAIL: pg reported 9 skipped"),
    ({"passed": "{n} passed, 1 xpassed"}, "FAIL: pg reported 1 xpassed"),
    ({"passed": "{n} passed, 1 deselected"}, "FAIL: pg reported 1 deselected"),
    ({"passed": "{less} passed"}, "below this phase's floor"),
], ids=["no-dsn", "sqlite-dsn", "all-sqlite", "no-plugin", "stale-evidence", "part-sqlite",
        "shrunk", "skipped", "xpassed", "deselected", "lost-tests"])
def test_the_phase_is_red(tmp_path, kw, needle):
    kw = dict(kw)
    if kw.get("stale"):                     # a good file from an earlier run, none from this one
        kw["stale"] = _on_server()
    elif kw.get("evidence") == 1:           # every module, but one test each
        kw["evidence"] = _on_server(1)
    elif "evidence" not in kw:
        kw["evidence"] = _on_server()
    rc, text, row = _verify_pg(tmp_path, **kw)
    assert needle in text, text[-3000:]
    assert rc != 0 and row[3] == "FAILED", (rc, row)


# --------------------------------------------------------------------------- #
# 4. CI and the status report
# --------------------------------------------------------------------------- #
def _job(text: str, name: str) -> str:
    m = re.search(rf"^  {name}:\n((?:    .*\n|\s*\n)+)", text, re.M)
    assert m, f"gate.yml has no `{name}` job"
    return m[1]


def test_the_ci_job_starts_a_server_and_calls_the_phase():
    text = GATE_YML.read_text(encoding="utf-8").replace("\r\n", "\n")
    job = _job(text, "postgres")
    assert re.search(r"^        image: postgres:16$", job, re.M), job
    assert "--health-cmd" in job and "- 127.0.0.1:5432:5432" in job
    assert re.search(r"^          ZANZIBAR_TEST_DSN: postgresql\+psycopg2://\S+@127\.0\.0\.1:5432/", job, re.M)
    assert re.search(r"^        run: bash formal/verify\.sh pg$", job, re.M), job
    assert "continue-on-error" not in job and "pytest" not in job, "the phase decides, not the job"
    uses = re.findall(r"uses: (\S+)", job)
    assert len(uses) == 3 and all(re.fullmatch(r"[\w/-]+@[0-9a-f]{40}", u) for u in uses), uses


def _report(tmp_path, monkeypatch, capsys, pg: str | None):
    ids = {s: f"t2{t}:feedc0de" for s, t in gate_status.SCOPE_TAGS.items()}
    monkeypatch.setattr(gate_status, "tree_id", lambda repo=None, scope="all": ids[scope])
    monkeypatch.setattr(gate_status, "head_description", lambda repo=None: "test")
    monkeypatch.setenv("ZANZIBAR_GATE_RUNS_DIR", str(tmp_path))
    rows = [(p, ids[gate_status.phase_scope(p)], "PASSED")
            for p in ("lean", "records", "conf-tile:1/1", "tests-tile:1/1")]
    if pg:
        rows.append(("pg", "t2c:elsewhere" if pg == "elsewhere" else ids["code"],
                     "PASSED" if pg == "elsewhere" else pg))
    (tmp_path / gate_status.LEDGER_NAME).write_text("".join(
        f"2026-12-23T00:00:00+0800\t1\t{p}\t{status}\t{tree}\trc=0\t{p}.log\n"
        for p, tree, status in rows), encoding="utf-8")
    return gate_status.report(require_green=True), capsys.readouterr().out


@pytest.mark.parametrize("pg,says", [
    (None, "pg (optional): did NOT run on this tree"),
    ("elsewhere", "pg (optional): did NOT run on this tree"),
    ("FAILED", "pg (optional): FAILED on this tree"),
    ("PASSED", "pg (optional): PASSED on this tree"),
])
def test_the_gate_is_covered_without_pg_and_the_report_says_what_pg_did(
        tmp_path, monkeypatch, capsys, pg, says):
    rc, out = _report(tmp_path, monkeypatch, capsys, pg)
    assert rc == 0 and "is COVERED on this tree" in out, out
    assert says in out.splitlines()[-1], out


def test_pg_never_stands_in_for_a_tile():
    assert gate_status.phase_scope("pg") == gate_status.SCOPE_CODE
    ok, _ = gate_status.coverage({"lean", "records", "conf-tile:1/1", "pg"})
    assert not ok
