"""TK-343: the PostgreSQL leg of the gate (`formal/verify.sh pg`; in CI `pg-tile:I/K` and
`pg-merge:K`, gate.yml's `postgres-tile` and `postgres` jobs).

Five properties, none of which needs a server to check:

1. DERIVATION. The phase runs every tests/ module that can reach the server, by itself
   (`scripts/pg_leg.py::server_modules`); one it cannot classify is an error, not a silent gap.
2. NO SERVER, NO PASS. Without a DSN, or with one that is not PostgreSQL, the phase is red.
3. NO SILENT SQLITE. The same modules pass on SQLite, so a pass alone proves nothing: the phase
   is red unless the connections were made by a PostgreSQL driver.
4. WIRING. The CI jobs call the phases and nothing else, and `gate_status.py` reports COVERED
   without `pg` but says under the verdict that it did not run.
5. TILES. A tile writes what it saw only when green; `pg-merge:K` makes the whole-leg check of
   3 on the sum, and is red for a tile that is missing, doubled or from another commit or tree.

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

SABOTAGE 2026-12-26, the tiles (one mutation at a time, restored and compared byte for byte).
`scripts/pg_leg.py::merge_tiles`, each check switched off:

  * stale (commit and tree) -> 3 failed [stale-commit], [stale-tree], two_tiles, `DID NOT RAISE
    PgLegError`; comparing the tree only -> 2 failed [stale-commit], two_tiles.
  * the `unknown` tree -> 1 failed [no-tree], `DID NOT RAISE` (with only one side unknown, as
    first written, it stayed red on the stale check, so the case now has the tiles unknown too).
  * missing tile -> 2 failed, `'the tiles are no partition: 8 test(s) selected, 4 of 12 in no
    tile'`; duplicate -> 1 failed [duplicate]; tile out of range -> 2 failed; differing
    collections, `min_all`, module set -> 1 failed each; partition -> 2 failed [gap], [overlap].
  * the summed skip and xfail budgets -> 3 failed [skips-add-up], [xfail], skip_budget.
  * a module's count overwritten instead of summed -> 3 failed, `only 3 test(s) held a
    PostgreSQL connection, below the floor of 7`; the module rule run per tile -> 2 failed,
    `['tests/test_b.py']`; no leg check at all -> 3 failed [silent-module], [floor], the control.
  * `write_tile` without its early floor -> 1 failed [all-sqlite].

`formal/verify.sh`: the tile's old file not removed -> 4 failed (`a_red_tile` all four, `exists()`);
`--skipped 0` written, or `--max-skipped 999` in the merge -> 1 failed each, skip_budget; the
collect exit code ignored -> 1 failed [collection-error]; `pg-tile:*|pg-merge:*` out of the tests
lock class -> 4 failed in test_gate_lock.py. `scripts/gate_status.py`: a tile counted as a `pg`
verdict, the merge not counted, the new phases not code-scoped -> 1, 1, 2 failed. gate.yml:
no `if: always()` (`a skipped job is not red`), the fail step only on `failure`, a three-tile
matrix, `pg-merge:3`, no `include-hidden-files`, an `if: always()` upload -> red, each.

SABOTAGE 2026-12-26, later, for what an independent check left unseen (restored likewise):

  * the merge given `--min-all 1 --min-tests 1`, `--min-tests 1` or `--min-all 1` -> 1 failed
    each, real_floors.
  * a tile's `run_conf "$tilen"` made `run_conf 1` -> 1 failed, fewer_tests; the old `.evidence`
    not removed -> 1 failed, earlier_runs; `NEED=1` -> 1 failed, early_floor; a constant for the
    tile's commit -> 1 failed, two_tiles; collections compared by length -> 1 failed
    [same-length-collection], `DID NOT RAISE`.
  * gate.yml: an `if:` on the tile step (`no tile step but the log upload is conditional`) or on
    the merge step, a matrix `exclude:`, a log name without `run_attempt`, a log upload without
    `continue-on-error` or without the hidden files, `continue-on-error` on the evidence upload
    or on a verify step (`a verdict step may not`, `assert 5 == 4`), evidence kept 3 days -> red.
  * `gate_status.py` ignoring a FAILED merge -> 1 failed [pg-merge:4-FAILED].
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


def _gate_yml() -> str:
    return GATE_YML.read_text(encoding="utf-8").replace("\r\n", "\n")


def _pinned(job: str, n: int) -> None:
    uses = re.findall(r"uses: (\S+)", job)
    assert len(uses) == n and all(re.fullmatch(r"[\w/-]+@[0-9a-f]{40}", u) for u in uses), uses


def test_each_ci_tile_starts_its_own_server_and_uploads_its_evidence():
    job = _job(_gate_yml(), "postgres-tile")
    assert re.search(r"^        image: postgres:16$", job, re.M), job
    assert "--health-cmd" in job and "- 127.0.0.1:5432:5432" in job
    assert re.search(r"^          ZANZIBAR_TEST_DSN: postgresql\+psycopg2://\S+@127\.0\.0\.1:5432/", job, re.M)
    tiles = [int(i) for i in re.search(r"^        tile: \[([\d, ]+)\]$", job, re.M)[1].split(",")]
    k = len(tiles)
    assert tiles == list(range(1, k + 1)) and k > 1, tiles
    assert re.search(rf"^        run: bash formal/verify\.sh pg-tile:\$\{{\{{ matrix\.tile \}}\}}/{k}$", job, re.M), job
    assert "fail-fast: false" in job
    upload = job.split("- name: Upload the tile's evidence")[1].split("- name:")[0]
    assert "name: pg-evidence-${{ matrix.tile }}" in upload, upload
    assert "path: .gate-runs/pg-tile-*.json" in upload and "include-hidden-files: true" in upload
    assert "if-no-files-found: error" in upload and "overwrite: true" in upload
    assert not re.search(r"^        if:", upload, re.M), "only a green tile uploads evidence"
    assert "pytest" not in job, "the phase decides, not the job"
    assert "retention-days: 14" in upload, upload
    assert _ifs(job) == ["        if: always()"], "no tile step but the log upload is conditional"
    assert "exclude:" not in job and "include:" not in job, "the matrix is the tile list"
    _pinned(job, 4)


def test_the_ci_merge_job_is_red_unless_every_tile_was_green():
    text = _gate_yml()
    job = _job(text, "postgres")
    k = len(re.search(r"^        tile: \[([\d, ]+)\]$", _job(text, "postgres-tile"), re.M)[1].split(","))
    assert "\n    needs: postgres-tile\n" in "\n" + job
    assert "\n    if: always()\n" in "\n" + job, "a skipped job is not red"
    first = job.split("    steps:\n")[1].split("\n\n")[0]
    assert "if: needs.postgres-tile.result != 'success'" in first and "exit 1" in first, first
    assert "pattern: pg-evidence-*" in job and "path: .gate-runs\n" in job and "merge-multiple: true" in job
    assert re.search(rf"^        run: bash formal/verify\.sh pg-merge:{k}$", job, re.M), job
    assert "pytest" not in job
    assert _ifs(job) == ["    if: always()", "        if: needs.postgres-tile.result != 'success'"]
    _pinned(job, 3)


def _ifs(job: str) -> list[str]:
    return [ln for ln in job.splitlines() if re.match(r"\s*(- )?if:", ln)]


def test_only_log_uploads_may_fail_quietly_and_they_upload_the_hidden_directory():
    text = _gate_yml()
    steps = re.split(r"\n(?=      - )", text)
    logs = [s for s in steps if "- name: Upload gate logs" in s]
    assert len(logs) == 4, len(logs)
    for step in logs:
        assert "continue-on-error: true" in step and "include-hidden-files: true" in step, step
        assert re.search(r"^          name: gate-runs-\S.*-\$\{\{ github\.run_attempt \}\}$", step, re.M), step
    assert len(re.findall(r"^\s*continue-on-error:", text, re.M)) == len(logs), "a verdict step may not"


# --------------------------------------------------------------------------- #
# 5. Tiles: each writes what it saw, the merge judges the leg
# --------------------------------------------------------------------------- #
def _records(tmp_path: Path, k: int = 3, **change) -> dict:
    """Three tiles over modules a and b, green as they stand. Module b used the server in
    tile 2 only: its tests in the other tiles are rightly serverless."""
    collected = [f"tests/test_{m}.py::t{n}" for m in "ab" for n in range(6)]
    for i in range(1, k + 1):
        sel = collected[i - 1::k]
        seen = {"tests/test_a.py": 2, **({"tests/test_b.py": 1} if i == 2 else {})}
        rec = {"tile": i, "tiles": k, "commit": "c1", "tree": "t1", "collected": collected,
               "selected": sel, "on_server": seen, "skipped": 0, "xfailed": 0}
        rec.update(change.get(f"tile{i}", {}))
        (tmp_path / f"pg-tile-{i}of{k}.json").write_text(json.dumps(rec), encoding="utf-8")
    return {"tiles": k, "commit": "c1", "tree": "t1", "min_all": 12, "min_tests": 7,
            "max_skipped": 1, "max_xfailed": 0}


_MODS = ["tests/test_a.py", "tests/test_b.py"]
_ALL = [f"tests/test_{m}.py::t{n}" for m in "ab" for n in range(6)]


def test_the_merge_judges_the_sum_of_the_tiles(tmp_path):
    """The control for the reds below. A tile with no server test of a module is no fault."""
    kw = _records(tmp_path, tile1={"skipped": 1})
    assert pg_leg.merge_tiles(tmp_path, _MODS, **kw).startswith("7 test(s) in 2 module(s)")


@pytest.mark.parametrize("change,args,why", [
    ({"tile2": {"on_server": {"tests/test_a.py": 3}}}, {}, r"1 of 2 module.*test_b"),
    ({}, {"min_tests": 8}, "only 7 test.*floor of 8"),
    ({"tile1": {"commit": "c0"}}, {}, "tile 1/3 is stale"),
    ({"tile3": {"tree": "t0"}}, {}, "tile 3/3 is stale"),
    ({f"tile{i}": {"tree": "unknown"} for i in (1, 2, 3)}, {"tree": "unknown"}, "has no id"),
    ({"tile3": {"tile": 2}}, {}, "tile 2/3 is there twice"),
    ({"tile3": {"tile": 4}}, {}, "is not a tile of 3"),
    ({"tile3": {"tiles": 2}}, {}, "is not a tile of 3"),
    ({"tile2": {"collected": _ALL[:-1]}}, {}, "did not collect the same"),
    ({"tile2": {"collected": [*_ALL[:-1], "tests/test_b.py::other"]}}, {}, "did not collect the same"),
    ({}, {"min_all": 13}, "collected only 12"),
    ({"tile1": {"selected": []}}, {}, "no partition.*4 of 12 in no tile"),
    ({"tile1": {"selected": _ALL}}, {}, "no partition: 20 test"),
    ({"tile1": {"skipped": 1}, "tile2": {"skipped": 1}}, {}, r"skipped 2 test.*budget 1"),
    ({"tile2": {"xfailed": 1}}, {}, r"xfailed 1 test.*budget 0"),
], ids=["silent-module", "floor", "stale-commit", "stale-tree", "no-tree", "duplicate",
        "tile-out-of-range", "other-k", "other-collection", "same-length-collection", "shrunk", "gap", "overlap",
        "skips-add-up", "xfail"])
def test_the_merge_is_red(tmp_path, change, args, why):
    kw = _records(tmp_path, **change)
    with pytest.raises(pg_leg.PgLegError, match=why):
        pg_leg.merge_tiles(tmp_path, _MODS, **{**kw, **args})


def test_the_merge_needs_every_tile_and_every_module(tmp_path):
    kw = _records(tmp_path)
    with pytest.raises(pg_leg.PgLegError, match="not the server-backed modules"):
        pg_leg.merge_tiles(tmp_path, [*_MODS, "tests/test_new.py"], **kw)
    (tmp_path / "pg-tile-2of3.json").unlink()
    with pytest.raises(pg_leg.PgLegError, match=r"no evidence from tile\(s\) \[2\] of 3"):
        pg_leg.merge_tiles(tmp_path, _MODS, **kw)


def _verify(runs: Path, tmp_path: Path, phase: str, *, evidence: int | None = None,
            rc: int = 0, dsn: bool = True, skips: int = 0, collect_rc: int = 0, lost: int = 0, writes: bool = True):
    """Run the real verify.sh tile or merge. The wrapper collects MIN_PG_ALL ids spread over
    the derived modules, "runs" a tile's argument file, and reports `evidence` server tests
    per module (None: a third of the floor's share, enough for every check)."""
    assert BASH, "bash is required: verify.sh is a bash script (Git Bash on Windows)"
    src = VERIFY_SH.read_text(encoding="utf-8")
    floor, on = (int(re.search(rf"^{n}=(\d+)$", src, re.M)[1])
                 for n in ("MIN_PG_ALL", "MIN_PG_ON_SERVER"))
    mods = pg_leg.server_modules()
    per = on // (2 * len(mods)) + 1 if evidence is None else evidence
    (tmp_path / "nodes.txt").write_text("".join(
        f"{mods[n % len(mods)]}::t[{n} of it]\n" for n in range(floor)), encoding="utf-8")
    (tmp_path / "write.json").write_text(json.dumps({m: per for m in mods if per}), encoding="utf-8")
    fake = tmp_path / "fakepy.sh"
    fake.write_bytes((
        "#!/bin/bash\n"
        'case "$*" in\n'
        '  *"pg_leg.py --probe"*) echo "16.0 (fake)"; exit 0 ;;\n'
        f'  *--collect-only*) cat "{(tmp_path / "nodes.txt").as_posix()}"; exit {collect_rc} ;;\n'
        '  *"-p scripts.pg_leg"*) for a in "$@"; do case "$a" in @*) f="${a#@}" ;; esac; done\n'
        f'    {"cp" if writes else ": no plugin"} "{(tmp_path / "write.json").as_posix()}" "$ZANZIBAR_PG_EVIDENCE"\n'
        f'    echo "$(($(grep -c :: "$f") - {skips} - {lost})) passed, {skips} skipped in 1.00s"; exit {rc} ;;\n'
        "esac\n"
        f'exec "{Path(sys.executable).as_posix()}" "$@"\n').encode())
    fake.chmod(0o755)
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("ZANZIBAR_") and k != "PYTEST_ADDOPTS"}
    env.update(ZANZIBAR_GATE_RUNS_DIR=runs.as_posix(), ZANZIBAR_PY=fake.as_posix())
    if dsn:
        env["ZANZIBAR_TEST_DSN"] = "postgresql://fake"
    out = subprocess.run([BASH, str(VERIFY_SH), phase], cwd=REPO, env=env, capture_output=True,
                         text=True, encoding="utf-8", errors="replace", timeout=300)
    row = (runs / "ledger.tsv").read_text(encoding="utf-8").splitlines()[-1].split("\t")
    assert row[2] == phase, row
    return out.returncode, out.stdout + out.stderr, row


def test_two_tiles_and_their_merge_pass_and_a_lost_or_stale_file_is_red(tmp_path):
    runs = tmp_path / "runs"
    for i in (1, 2):
        rc, text, row = _verify(runs, tmp_path, f"pg-tile:{i}/2")
        assert rc == 0 and row[3] == "PASSED" and row[4].startswith("t2c:"), text[-3000:]
    rc, text, row = _verify(runs, tmp_path, "pg-merge:2", dsn=False)
    assert rc == 0 and row[3] == "PASSED", text[-3000:]
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True).stdout.strip()
    one = runs / "pg-tile-1of2.json"
    assert json.loads(one.read_text(encoding="utf-8"))["commit"] == head
    good = one.read_text(encoding="utf-8")
    one.write_text(json.dumps({**json.loads(good), "commit": "0" * 40}), encoding="utf-8")
    rc, text, row = _verify(runs, tmp_path, "pg-merge:2", dsn=False)
    assert rc != 0 and row[3] == "FAILED" and "tile 1/2 is stale" in text, text[-3000:]
    one.unlink()
    rc, text, row = _verify(runs, tmp_path, "pg-merge:2", dsn=False)
    assert rc != 0 and row[3] == "FAILED" and "no evidence from tile(s) [1]" in text, text[-3000:]


def test_the_skip_budget_is_for_the_leg_not_for_each_tile(tmp_path):
    """Each tile is within the budget; their sum, which `pg` would have seen, is not."""
    budget = int(re.search(r"^MAX_TESTS_SKIPPED_ON_RDBMS=(\d+)$",
                           VERIFY_SH.read_text(encoding="utf-8"), re.M)[1])
    runs = tmp_path / "runs"
    for i in (1, 2):
        rc, text, _ = _verify(runs, tmp_path, f"pg-tile:{i}/2", skips=budget)
        assert rc == 0, text[-3000:]
    rc, text, row = _verify(runs, tmp_path, "pg-merge:2", dsn=False)
    assert rc != 0 and row[3] == "FAILED", text[-3000:]
    assert f"skipped {2 * budget} test(s) in all (budget {budget})" in text, text[-3000:]


def _floor(name: str) -> int:
    return int(re.search(rf"^{name}=(\d+)$", VERIFY_SH.read_text(encoding="utf-8"), re.M)[1])


def test_the_merge_is_given_the_real_floors(tmp_path):
    """Two green tiles, then their files lowered by one test against each floor."""
    runs = tmp_path / "runs"
    for i in (1, 2):
        rc, text, _ = _verify(runs, tmp_path, f"pg-tile:{i}/2")
        assert rc == 0, text[-3000:]
    files = [runs / f"pg-tile-{i}of2.json" for i in (1, 2)]
    recs = [json.loads(f.read_text(encoding="utf-8")) for f in files]
    mods = pg_leg.server_modules()

    def merge(total: int, drop: int = 0):
        first = {m: 1 for m in mods}
        first[mods[0]] += total - 2 * len(mods)
        for n, (f, rec) in enumerate(zip(files, recs, strict=True)):
            gone = set(rec["collected"][len(rec["collected"]) - drop:])
            f.write_text(json.dumps({**rec, "on_server": first if n == 0 else {m: 1 for m in mods},
                                     "collected": [c for c in rec["collected"] if c not in gone],
                                     "selected": [c for c in rec["selected"] if c not in gone]}),
                         encoding="utf-8")
        return _verify(runs, tmp_path, "pg-merge:2", dsn=False)

    on, every = _floor("MIN_PG_ON_SERVER"), _floor("MIN_PG_ALL")
    rc, text, _ = merge(on)
    assert rc == 0, text[-3000:]
    rc, text, row = merge(on - 1)
    assert rc != 0 and row[3] == "FAILED" and f"below the floor of {on}" in text, text[-3000:]
    rc, text, row = merge(on, drop=1)
    assert rc != 0 and f"collected only {every - 1} test(s), below the floor of {every}" in text, text[-3000:]


def test_a_tile_that_passes_fewer_tests_than_it_selected_is_red(tmp_path):
    runs = tmp_path / "runs"
    rc, text, row = _verify(runs, tmp_path, "pg-tile:1/2", lost=1)
    assert rc != 0 and row[3] == "FAILED" and "below this phase's floor" in text, text[-3000:]
    assert not (runs / "pg-tile-1of2.json").exists()


def test_a_tile_below_its_early_floor_is_red(tmp_path):
    """Not only a tile with nothing on the server: one with under half its share."""
    tilen = (_floor("MIN_PG_ALL") - 1) // 2 + 1
    need = tilen * _floor("MIN_PG_ON_SERVER") // _floor("MIN_PG_ALL") // 2
    per = (need - 1) // len(pg_leg.server_modules())
    assert per > 0
    rc, text, _ = _verify(tmp_path / "runs", tmp_path, "pg-tile:1/2", evidence=per)
    assert rc != 0 and f"below its early floor of {need}" in text, text[-3000:]


def test_a_tile_never_reads_an_earlier_runs_evidence(tmp_path):
    runs = tmp_path / "runs"
    runs.mkdir()
    (runs / "pg-tile-1of2.evidence").write_text(
        json.dumps({m: 100 for m in pg_leg.server_modules()}), encoding="utf-8")
    rc, text, _ = _verify(runs, tmp_path, "pg-tile:1/2", writes=False)
    assert rc != 0 and "no evidence that any test reached the server" in text, text[-3000:]


@pytest.mark.parametrize("kw,needle", [
    ({"evidence": 0}, "it fell back to SQLite"),
    ({"rc": 1}, "FAIL: pg (pytest rc=1)"),
    ({"dsn": False}, "FAIL: the pg phase needs ZANZIBAR_TEST_DSN"),
    ({"collect_rc": 2}, "FAIL: pytest --collect-only failed on the server-backed modules"),
], ids=["all-sqlite", "tests-failed", "no-dsn", "collection-error"])
def test_a_red_tile_leaves_no_evidence_behind(tmp_path, kw, needle):
    runs = tmp_path / "runs"
    runs.mkdir()
    stale = runs / "pg-tile-1of2.json"
    stale.write_text("{}", encoding="utf-8")            # an earlier run's file
    rc, text, row = _verify(runs, tmp_path, "pg-tile:1/2", **kw)
    assert needle in text and rc != 0 and row[3] == "FAILED", text[-3000:]
    assert not stale.exists()


def _report(tmp_path, monkeypatch, capsys, pg: str | None, phase: str = "pg"):
    ids = {s: f"t2{t}:feedc0de" for s, t in gate_status.SCOPE_TAGS.items()}
    monkeypatch.setattr(gate_status, "tree_id", lambda repo=None, scope="all": ids[scope])
    monkeypatch.setattr(gate_status, "head_description", lambda repo=None: "test")
    monkeypatch.setenv("ZANZIBAR_GATE_RUNS_DIR", str(tmp_path))
    rows = [(p, ids[gate_status.phase_scope(p)], "PASSED")
            for p in ("lean", "records", "conf-tile:1/1", "tests-tile:1/1")]
    if pg:
        rows.append((phase, "t2c:elsewhere" if pg == "elsewhere" else ids["code"],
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


@pytest.mark.parametrize("phase,status,says", [
    ("pg-merge:4", "PASSED", "pg (optional): PASSED on this tree"),
    ("pg-merge:4", "FAILED", "pg (optional): FAILED on this tree"),
    ("pg-tile:1/4", "PASSED", "pg (optional): did NOT run on this tree"),
])
def test_the_merge_speaks_for_pg_and_a_tile_does_not(tmp_path, monkeypatch, capsys, phase, status,
                                                     says):
    assert gate_status.phase_scope(phase) == gate_status.SCOPE_CODE
    rc, out = _report(tmp_path, monkeypatch, capsys, status, phase=phase)
    assert rc == 0 and says in out.splitlines()[-1], out


def test_pg_never_stands_in_for_a_tile():
    assert gate_status.phase_scope("pg") == gate_status.SCOPE_CODE
    ok, _ = gate_status.coverage({"lean", "records", "conf-tile:1/1", "pg"})
    assert not ok
