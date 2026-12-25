# fast-recheck running note (2026-12-25)
- READ: plan with section 11, seam.py, glue.py, by_reference.py, limits.py, step3.py. Worktrees wtfr2-base, wtfr2-ref (0b78709)
- RUN grow.py: 7 small writes flat from 100 to 6000 (statements, rows, CPU): finding 1 closed
- FOUND RUN page.py: seam Rows.page side 0 (used by wide(), region > bound) orders by subject_id: SQLite without ANALYZE and PG with ANALYZE walk the whole store's unique index. 300x200 edge: page() 0.001 s -> .018 (500k unrelated pairs) -> .117 s (2M) sqlite, .003 -> .069 pg. Grows with the site.
- FOUND RUN after.py/after2.py: bound(w) forgets nin/nout, then weight()->ahead()->into() reads whole sides: refused 150k-person grant after ONE small edge at default bound: 150,001 rows, 86 MB, 1.2 s vs 0 rows alone (shipped .06 s, 0.3 MB). At bound 2000, 150,001 rows held for accepted too. Findings 2 and 5 only partly closed
- RUN realpage.py: Jira sqlite 300i/1000i page() 71/135 ms vs into() 1.2/0.9 ms (whole-index walk); PG on that group picks the right index
- RUN gen2.py: 445,650 oracle + 262,066 own facts, 0 wrong (by ref 128,520; PG 39,720; object star 71,270). bench recount conf + 300i sqlite: statements identical. lookups.py conf 6072/1539/1417 reproduced
- DONE: PG stopped+deleted, worktrees removed. Verdict FAIL: page() grows with the site; counts forgotten before a wide edge
