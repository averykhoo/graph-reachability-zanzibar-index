# report v403

FROZEN 2026-12-31: the checking agent's own notes, as written.
## 1 states (s/states.py): 38 states x 20 aftermaths; only difference = InstanceState.callables keeps a leftover deferred loader (defer/load_only states); values, SQL, history, db same. Versions: SA 2.0.31/2.0.59/2.1.10.
## 2 lowest declared (sqlmodel 0.0.39 -> SA>=2.0.14) cannot import on Python 3.13 below SA 2.0.31. set_committed_value/_commit/_expire* AST identical 2.0.31..2.1.10
## 2 SA 2.0.31: core modules 4 failed/259 passed, same 4 of tk347 fail on BASE with 2.0.31 (QueuePool timeout) => not this change. SA 2.1.10 + sqlmodel 0.0.69: 263 passed.
   Simulated future: committed_state gone -> AttributeError, nothing stored. Dict store not reaching the attribute -> writes ok, WRONG reference_count, silent with paranoia off and residue; only full (I13) raises. (s/future.py)
## 3 sabotages: sab.txt sab1.txt. tk403 test misses fast-no-implicit (only overlay test catches), only-count-key, only-implicit-key guards.
## micro: base 2.81us, chg 1.10us, var(public: skip unchanged implicit) 1.77, var2 (read once only) 2.51
## 4 SQLite 80 modules: 2705 passed, 21 skipped, 5 failed (test_tasktool, need repo git history; fail on base copy too). PG 33 modules: 1308 passed.
## 5 timing (time.txt, 6 rounds): insert 16.69 -> 15.41 (pair 7.6%), removal 16.98 -> 15.93 (6.2%); public variant 15.90 (4.8%), 16.57 (3.8%).
## 6 README: "about 20% at worst" is wrong: Jira 0.2 base insert 445 vs 625 s (+40%), confirm.txt removal 16.0..25.6.
