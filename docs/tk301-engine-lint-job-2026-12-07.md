# TK-301: engine-lint job in gate.yml (2026-12-07)

Status: ACTIVE-PLAN (docs/README.md §3). Built locally, not pushed. **OWED: the CI half** (job green on
master for the pushed SHA, and red on a corrupted record in CI). The Linux clean-clone proof is DONE (docker, see
the last section, which supersedes the partial WSL section). The row is not fully proven until the CI half is in.

## What changed (READ, first-hand diff)
- `.github/workflows/gate.yml`: header line for `engine-lint`; new job `engine-lint` (ubuntu-latest, 15 min,
  checkout fetch-depth 0, setup-python 3.13, no `needs`). Step 1: `python -m venv "$RUNNER_TEMP/engine-venv"` and
  pip install `context-engine @ git+https://github.com/averykhoo/context-engine@8e253bb06120afb5b8d4afa6890585955ca3fce4`
  (the ref CLAUDE.md names, re-read 2026-12-07). Step 2: `$RUNNER_TEMP/engine-venv/bin/python -m context_engine lint`
  from the repo root, env `CE_ACTOR=ci/github`, `CE_SESSION=ci`. The engine never enters the repo's own env.
  publish.yml reaches it through `workflow_call`, so a release runs it too.
- `tests/test_tk301_engine_ref_pin.py`: two tests, text reads only: ref in CLAUDE.md == ref in gate.yml (each found
  exactly once); gate.yml has an `engine-lint:` job and a `run:` line with `-m context_engine lint`. Sabotage
  outputs (four mutations, all red, restored, passing again) are in its docstring.
- `CLAUDE.md` § The record engine: one clause (ref also in `gate.yml`'s `engine-lint`; a test holds them equal),
  paid for by dropping the redundant "Details and sabotage evidence" pointer line. 33269 -> 33259 bytes.
  `handoff_lint.py`: clean.

## Linux proof via WSL (MEASURED, partial; SUPERSEDED by the docker section below, 2026-12-07)
- MEASURED: in WSL (Ubuntu, python 3.14.4), `git clone` of HEAD 25423b9 from /mnt/c to /home/user worked, rc 0.
- MEASURED: `python3 -m venv` FAILS there: "ensurepip is not available ... apt install python3.14-venv". So no
  venv and no pip in WSL, and nothing could be installed without sudo or fetching get-pip.py. An attempt to
  bootstrap pip by downloading get-pip.py was refused by the permission classifier, and was not worked around.
  CI is unaffected (setup-python ships ensurepip); this is a WSL-box gap only.
- UNVERIFIED: whether `context-engine lint` is green on a clean Linux clone (line endings, working-state
  check, the contract-vs-kit diff), and whether a corrupted `tasks/` record body turns it red for a
  body_sha reason. Prerequisite: `sudo apt install python3.14-venv` (or any pip) in WSL, then re-run
  `.scratch/2026-12-05c/batch3-lead/wsl301.sh` (adds a get-pip step that should be replaced by apt's pip).

## Linux proof (2026-12-07, MEASURED first-hand by the lead)

WSL has no python3-venv, so the job's commands ran in a local docker image (a Linux Python 3.12 image,
engine installed from the pinned ref into a fresh venv), on a `git clone` of HEAD made under the Linux filesystem.

- Clean clone: `lint: clean`, rc=0 (the job's own command).
- First attempts at corrupting a record (appending to or editing an open or closed task record) stayed `lint: clean`:
  task records carry no body stamp, so that was a bad sabotage, not a lint pass. Instrument controlled.
- Corrupting a STAMPED record (a decision body edited above `## Amendments`): lint rc=1 with
  `G-D10 ... body above ## Amendments changed since it was stamped`. The right reason.
- An earlier clone of an uncommitted-promotion HEAD reds with `G-W5 tasks: NOW holds 0`: lint also checks the board.
- OWED: the CI half (job green on master, red on a corrupted record in CI). Not proven here: Python 3.13 on the runner.
- Output: .scratch/2026-12-05c/batch3-lead/docker301.out (gitignored); the quoted lines above are the record.

## CI half: proven 2026-12-07 (session 2026-12-07b, first-hand READ)

Owner grant, verbatim: "yes you can push the broken branch, record the outcome somehow then remove
the branch and keep only the record".

- Green on master: engine-lint SUCCESS on c03c0f2 (gate run 47695584224) and on 4aadbb5 (gate run 47742493274).
- Red on a corrupted record: commit 5a2facbb3706318b7e545078d3f90f0191e7fe66, parent 4aadbb5 (origin/master),
  changing one word in DEC-34's stamped body ("skip the gate" -> "skip the tests"; nothing else). Pushed to the
  scratch branch `scratch/tk301-corrupt-record`; gate.yml dispatched on it by hand (push triggers are master-only):
  run https://github.com/averykhoo/graph-reachability-zanzibar-index/actions/runs/47763867995, conclusion failure.
  Jobs: engine-lint failure (step "context-engine lint", exit 1); lean, conf 1-5, tests 1-4 success. The engine-lint
  log, lines 288-289, verbatim:

      G-D10 docs/decisions/DEC-34-skip-the-gate-when-no-push-is-needed-gate-and.md: body above `## Amendments` changed since it was stamped (with logged corrections undone, it no longer matches the words as typed). Remedy: restore the original text from git (`git log -p` on the file); record a change with `context-engine record amend`, a fix with `context-engine record correct`
      ##[error]Process completed with exit code 1.

  The red is for the right reason (G-D10, the stamped-body guard), on the Python 3.13 runner.
- The branch was deleted after the run, as granted; the run and its logs stay on GitHub (retention permitting), and
  this section is the record. The corrupted commit was never on master.
