# g4-s2-build (step 2, ordered solve), worktree wtglue4, PG port 56421 (notes/g4s2/pg.sh stop)
- Code: processor.py _solve_scc/_solve_cycle/_scc_inputs/_operands_of; boolean.py::_tarjan_sccs iterative. Upward walk of section 5 built.
- Tests: tests/test_tk349_ordered_solve.py; one-pass pin re-aimed in test_tk312_scc_solve.py.
- Scripts: notes/g4s2/{fz.py,fz2.py,sabs.py,measure.py,meas.sh}; results.jsonl; base worktree scratchpad/g4s2-base (80021ac), remove after.
- To do after: fuzz control with sabotages, fuzz on PG, pg leg, tests/ in 8 parts, conformance, doc, commit.
done: committed 8628b710811875fbaffd0b0d22cdfe8de2d59d32, PG deleted, base worktree and .lake copy removed
