verify-E9, commit 384de8eb: FAIL. Scripts and raw output in notes/verify-E9/ (sab.py, w2.py, w3.py, count.py, ans.py, mut.py; *.out).
- Major: writes that never reach the store (sab.py skip_writes) pass all controls-bitmap controls and the cell, rc 0, statements 0, verdict "no". Same with the view left behind (w3.py).
- Answers f=0.01, 4 combinations: 0 wrong. Builder tests: 39 SQLite, 39 PostgreSQL; neighbours 61 + 145 passed.
- 7 of 10 instrument mutations survive the test file (mut.out).
