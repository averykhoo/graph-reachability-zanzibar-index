"""TK-324 (DEC-36): ``scripts/handoff_lint.py::check_task_citations`` and the engine-ledger
``asked:`` receipt.

The citation check is the fast twin of
``tests/test_tasktool.py::test_shipped_config_is_measured_not_an_example`` (kept as the
backstop). Every token below is BUILT from parts, never spelled: this file is a ``.py``
inside the scan, and a spelled unresolvable token would redden the live-tree pin forever
(the 2026-12-05c close and DEC-36 both did exactly that).

Sabotage, observed 2026-12-08 before this was believed (instrument = the live-tree check
in a copy of the repo; subject = one tracked ``.md`` under ``docs/`` holding a run-together
token, the prefix plus five digits that no record owns)::

    handoff_lint: 1 violation(s)
      FAIL: task citations: <the token> (first seen in docs/zz-sabotage.md) resolves to
      no task. Write the id as TK-<n> and make it a record ...        rc=1

and with the file deleted: ``handoff_lint: clean (15 checks)``, rc=0. Second sabotage, on the check's own body (observed by the round-1 verifier, not the
builder): ``check_task_citations`` reduced to ``return`` failed 4 tests
(``run_together``, ``run_together_form_of_hyphenated``, ``unknown_hyphenated``,
``blind_scan``) and left the live pin green, which is why the planted-token tests carry
the weight and the live pin is only the control that the real tree is clean.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
from scripts import handoff_lint  # noqa: E402

PREFIX = handoff_lint.CITATION_PREFIX

REC = "---\ntype: Task\nid: {id}\ntitle: t\npri: LATER\nstate: open\naliases: [{aliases}]\n---\n\nbody\n"


def _run(check) -> list[str]:
    out: list[str] = []
    check(out.append)
    return out


def _tree(root: Path, **records: str) -> None:
    d = root / "tasks"
    d.mkdir(parents=True, exist_ok=True)
    for tid, aliases in records.items():
        (d / f"{tid}-x.md").write_text(REC.format(id=tid.replace("_", "-"), aliases=aliases),
                                       encoding="utf-8")


@pytest.fixture
def tree(tmp_path, monkeypatch):
    monkeypatch.setattr(handoff_lint, "REPO", str(tmp_path))
    monkeypatch.setattr(handoff_lint, "MIN_CITATION_FILES", 1)
    _tree(tmp_path, **{f"{PREFIX}_7": f"{PREFIX}3"})
    return tmp_path


def _doc(root: Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def test_the_live_tree_is_clean():
    """Control: the real tree (and so the check's own source and these tests) cites nothing
    unresolvable."""
    assert _run(handoff_lint.check_task_citations) == []


def test_resolving_ids_and_aliases_are_clean(tree):
    _doc(tree, "docs/a.md", f"see {PREFIX}-7, and the old form {PREFIX}3, then {PREFIX}-n.")
    assert _run(handoff_lint.check_task_citations) == []


def test_an_unknown_run_together_token_is_red(tree):
    bad = PREFIX + str(12345)
    _doc(tree, "docs/a.md", f"cites {bad} here")
    out = _run(handoff_lint.check_task_citations)
    assert len(out) == 1 and bad in out[0] and "docs/a.md" in out[0], out


def test_a_run_together_form_of_a_hyphenated_id_is_red(tree):
    """`TK-7` exists but its run-together twin is not its alias: the slip the 2026-12-05c
    close made (a post-cutover id has no old form)."""
    bad = PREFIX + "7"
    _doc(tree, "docs/a.md", f"cites {bad}")
    out = _run(handoff_lint.check_task_citations)
    assert len(out) == 1 and bad in out[0], out


def test_an_unknown_hyphenated_token_is_red(tree):
    bad = PREFIX + "-" + str(4242)
    _doc(tree, "formal/x.lean", f"-- {bad}")
    out = _run(handoff_lint.check_task_citations)
    assert len(out) == 1 and bad in out[0] and "formal/x.lean" in out[0], out


def test_a_token_with_a_hyphenated_suffix_is_red(tree):
    """Round-1 fix: a hyphen next to the token must not hide it (`<tok>-plan`, `<tok>-x`).

    Sabotage, observed 2026-12-08: `_CITATION` put back to the lookaround form made exactly this
    test fail (`1 failed, 11 passed`, AssertionError at the length assert); restored, 12 passed.
    """
    a = PREFIX + "-" + str(4243)
    b = PREFIX + str(54321)
    _doc(tree, "docs/a.md", f"see {a}-plan and {b}-x")
    out = _run(handoff_lint.check_task_citations)
    assert len(out) == 2 and a in out[0] + out[1] and b in out[0] + out[1], out


def test_citation_exts_are_pinned():
    assert handoff_lint.CITATION_EXTS == ('.py', '.md', '.lean', '.txt')


@pytest.mark.parametrize("hyphen", [False, True], ids=["run-together", "hyphenated"])
@pytest.mark.parametrize("ext", [".py", ".md", ".lean", ".txt"])
def test_a_planted_token_is_seen_in_every_scanned_extension(tree, ext, hyphen):
    """Verifier fix, round 2: dropping an extension from CITATION_EXTS must go red.

    Sabotage: CITATION_EXTS set to ('.md', '.lean', '.txt') (no '.py'); observed output in
    docs/tk324-citation-lint-2026-12-08.md.
    """
    bad = PREFIX + ("-" if hyphen else "") + "98765"
    _doc(tree, "docs/planted" + ext, f"cites {bad}")
    out = _run(handoff_lint.check_task_citations)
    assert len(out) == 1 and bad in out[0] and "docs/planted" + ext in out[0], out


def test_tasks_dir_and_other_extensions_are_not_scanned(tree):
    bad = PREFIX + str(12345)
    _doc(tree, "tasks/free-text.md", bad)
    _doc(tree, "docs/data.jsonl", bad)
    _doc(tree, "docs/ok.md", "clean")  # keeps the scan non-blind
    assert _run(handoff_lint.check_task_citations) == []


def test_a_blind_scan_is_red(tree, monkeypatch):
    monkeypatch.setattr(handoff_lint, "MIN_CITATION_FILES", 5)
    _doc(tree, "docs/a.md", "nothing")
    out = _run(handoff_lint.check_task_citations)
    assert len(out) == 1 and "went blind" in out[0], out


def test_no_tree_is_not_a_violation(tmp_path, monkeypatch):
    monkeypatch.setattr(handoff_lint, "REPO", str(tmp_path))
    assert _run(handoff_lint.check_task_citations) == []


# --- the `asked:` receipt reads the ENGINE ledger (TK-324) -------------------------------

ASK = "---\ntype: Question\nid: ASK-3\ntitle: q\npri: NEXT\nstate: open\n---\n\nbody\n"
FROZEN = ("## 2026-09-06c newest\n\ntask lint: clean (13 checks, 227 task file(s) parsed)\n"
          "read: board only\nasked: ASK-3\n")


def _ask_tree(root: Path) -> None:
    _tree(root)
    (root / "tasks" / "ASK-3-q.md").write_text(ASK, encoding="utf-8")
    _doc(root, "docs/history/session-log.md", FROZEN)


def test_asked_receipt_is_not_read_from_the_frozen_ledger(tmp_path, monkeypatch):
    """The frozen ledger names ASK-3 and still cannot satisfy the receipt; with no engine
    ledger at all the check says so. Sabotage: pointing `ENGINE_LEDGER` back at
    `ROOT_LEDGER` turned this red-expectation into `[]` (observed 2026-12-08)."""
    monkeypatch.setattr(handoff_lint, "REPO", str(tmp_path))
    _ask_tree(tmp_path)
    out = _run(handoff_lint.check_session_receipt)
    assert len(out) == 1 and "docs/ledger/session-log.md" in out[0] and "MISSING" in out[0], out


def test_asked_receipt_is_read_from_the_engine_ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(handoff_lint, "REPO", str(tmp_path))
    _ask_tree(tmp_path)
    _doc(tmp_path, "docs/ledger/session-log.md",
         "# Session ledger\n\n---\n\n## 2026-09-06c \u00b7 kind: open\n\n- opened: x\n")
    out = _run(handoff_lint.check_session_receipt)
    assert len(out) == 1 and "it has no `asked:` line" in out[0], out
    _doc(tmp_path, "docs/ledger/session-log.md",
         "# Session ledger\n\n---\n\n## 2026-09-06c \u00b7 kind: close\n\n"
         "- **receipts:**\n  - asked: ASK-3 raised in chat\n")
    assert _run(handoff_lint.check_session_receipt) == []


def test_the_open_stub_bullet_ask_raised_writes_is_read(tmp_path, monkeypatch):
    """`ask raised` writes `- **asked:** ASK-3` under a `## <key> - kind: open` heading."""
    monkeypatch.setattr(handoff_lint, "REPO", str(tmp_path))
    _ask_tree(tmp_path)
    _doc(tmp_path, "docs/ledger/session-log.md",
         "# Session ledger\n\n---\n\n## 2026-09-06c \u00b7 kind: open\n\n- **asked:** ASK-3\n")
    assert _run(handoff_lint.check_session_receipt) == []
