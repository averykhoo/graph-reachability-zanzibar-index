started; wt=wtChkA; harness in scratchpad/chkA
world.py seeds 0-40 sqlite: 0 wrong (164k facts). next: adopt.py, PG
bitmap tests sqlite 540 ok. adoptfuzz: inadmissible adopted tuples -> lookup false-deny/verify fails, graph refuses (minor). PG worlds running. next stmts.py, race build_index
PG worlds 200: 903k facts 0 wrong. FINDING: build_index vs BitmapStore.remove race on PG => remove ok, graph Store stale ALLOW (race.py hook); trying unhooked race2.py. first-open race IntegrityError same as graph Store on PG (on sqlite graph Store ok)
race2.py UNHOOKED PG: 73/400 stale ALLOW in graph Store. MAJOR. next snap.py, follow.py, sabotage
snap.py own+follow both DBs 0 mixed. running sab.py + PG tests
done; verdict FAIL (race2 major)
