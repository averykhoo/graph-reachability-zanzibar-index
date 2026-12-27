import os, shutil, subprocess, sys
from pathlib import Path
S = Path('/tmp/claude-0/s/568974596689/scratchpad')
W, M, OUT = S / 'wt/bench2', S / 'h2/mut', S / 'h2/mutants.log'
F, R = 'benchmarks/full_scale.py', 'benchmarks/full_scale_run.py'
T3, T4 = 'tests/test_tk363_full_scale_run.py', 'tests/test_tk334_full_scale.py'
MUT = {
 'started_is_done': (R, "        if rc is None:\n            return 'started'", "        if rc is None:\n            return 'finished'", f'{T3}::test_stopped_in_the_second_cell_of_three_it_goes_on_with_three_whole_columns'),
 'digest_sizes': (F, "    return digest(got.covers_all, ids, refused), size_of(got)", "    return digest(got.covers_all, len(ids), len(refused)), size_of(got)", f'{T3}::test_one_wrong_name_in_a_big_answer_is_seen'),
 'team_open_questions': (F, "queries = gen.team_queries if a.profile == 'team' else", "queries =", f'{T3}::test_the_team_site_is_asked_its_own_questions_and_answers_them_as_built'),
 'expect_not_held': (F, "self.expect(not off, 'a check does not answer", "self.expect(True, 'a check does not answer", f'{T3}::test_the_team_site_is_asked_its_own_questions_and_answers_them_as_built'),
 'refusal_is_no': (F, "                raise Refused(said, took) from exc", "                return took, 0, 0, False", f'{T3}::test_a_refusal_is_recorded_as_a_refusal_and_is_no_answer'),
 'refusal_crashes': (F, "                if not refusable:\n                    raise", "                if True:\n                    raise", f'{T3}::test_a_refusal_is_recorded_as_a_refusal_and_is_no_answer'),
 'refusal_unsaid': (F, "put(name, col, refusal_text(r) if r.get('refusals') else", "put(name, col, '' if r.get('refusals') else", f'{T3}::test_a_refusal_is_recorded_as_a_refusal_and_is_no_answer'),
 'slow_whole_action': (F, "full = lambda c: c in slow and", "full = lambda c: bool(slow) and", f'{T3}::test_slow_is_judged_class_by_class_and_each_class_has_its_count'),
 'slow_flag_of_action': (F, "is_slow = c in slow if group else op in self.slow", "is_slow = op in self.slow", f'{T3}::test_slow_is_judged_class_by_class_and_each_class_has_its_count'),
 'no_who_referee': (F, "self.expect(said == truth, 'check and \"who can see Y\" disagree'", "self.expect(True, 'check and \"who can see Y\" disagree'", f'{T3}::test_who_can_see_is_held_against_check_on_people_inside_the_answer'),
 'star_size_wrong': (F, "w.n_users - len(got.excluded_bitmap()) if got.covers_all", "len(got.excluded_bitmap()) if got.covers_all", f'{T3}::test_the_sampled_classes_are_in_the_order_of_their_true_sizes'),
 'heavy_is_small': (F, "heavy = ranked[::-1][:each['heavy']]", "heavy = ranked[:each['heavy']]", f'{T3}::test_the_sampled_classes_are_in_the_order_of_their_true_sizes {T3}::test_the_classes_are_the_biggest_the_middle_and_the_smallest_that_see_anything'),
 'form_not_built': (F, "        if form == 'sets':\n            store_build", "        if False:\n            store_build", f'{T3}::test_a_graph_cell_of_the_pair_sets_says_so_and_refuses_writes'),
 'form_from_option': (F, "more['form'] = GraphSide.form_of(eng)", "more['form'] = asked_form\n        if False:\n            pass", f'{T3}::test_a_graph_cell_of_the_pair_sets_says_so_and_refuses_writes'),
 'alone_forks': (F, "                if only is not None:\n                    self.job(", "                if False:\n                    self.job(", f'{T3}::test_every_call_can_also_be_made_by_a_process_that_loads_alone'),
 'alone_every_call': (F, "or only not in (None, n):", ":", f'{T3}::test_every_call_can_also_be_made_by_a_process_that_loads_alone'),
 'no_sigterm': (F, "        with stoppable():\n", "        if True:\n", f'{T3}::test_stopped_in_the_second_cell_of_three_it_goes_on_with_three_whole_columns'),
 'no_pdeathsig': (R, "ctypes.CDLL(None).prctl(1, signal.SIGTERM)", "pass", f'{T3}::test_stopped_in_the_second_cell_of_three_it_goes_on_with_three_whole_columns'),
 'left_stays': (R, "            shutil.rmtree(where)\n", "", f'{T3}::test_when_everything_is_killed_the_next_run_removes_what_was_left'),
 'keep_db_lost': (R, " + ['--keep-db'] * run.keep_db", "", f'{T3}::test_told_to_keep_it_a_stopped_cell_leaves_its_database'),
 'busy_unseen': (R, "            if said := busy(self.run):", "            if said := None:", f'{T3}::test_it_refuses_a_busy_machine_and_a_full_disk'),
 'room_unseen': (R, "            if said := room(a, self.run):", "            if said := None:", f'{T3}::test_it_refuses_a_busy_machine_and_a_full_disk'),
 'own_cpu_theirs': (R, " - (own() - o0)", "", f'{T3}::test_busy_is_the_cores_that_others_use_and_a_cell_that_runs'),
 'lock_unseen': (R, "        why = f'a cell is running on this machine ({fs.LOCK} is held)' if cell_running() else None", "        why = None", f'{T3}::test_busy_is_the_cores_that_others_use_and_a_cell_that_runs'),
 'b4': (F, "                c.execute(text('select pg_terminate_backend(pid) from pg_stat_activity where application_name", "                c.execute(text('select pid from pg_stat_activity where application_name", f'{T3}::test_a_killed_stage_leaves_no_statement_in_the_server'),
 'site_left_out': (R, "         'confluence-50': ['--world', 'confluence', '--restricted-share', '0.5'], ", "         ", f'{T3}::test_the_final_run_is_twelve_cells_that_parse'),
 'no_warm_up': (F, "                self.first_lookup(e, next(", "                0 and self.first_lookup(e, next(", f'{T4}::test_the_three_engines_leave_the_same_records_and_answer_alike'),
 'slow_write_twice': (F, "            if slow and i >= 1: ", "            if slow and i >= 2: ", f'{T4}::test_a_cell_whose_actions_are_all_slow_makes_few_calls_and_says_how_many'),
 'compare_keeps_class': (F, "    for c in CLASSES:\n        name = name.removesuffix(f', {c}')\n    return name", "    return name", f'{T3}::test_one_wrong_name_in_a_big_answer_is_seen'),
}
MUT['form_from_option'] = None
del MUT['form_from_option']
MUT['interrupt_leaves_statements'] = (F, "                self.end_statements()           # before", "                pass           # before", f'{T3}::test_a_cell_told_to_stop_ends_its_statements_before_it_drops_anything')
MUT['group_cap_unused'] = (F, "cap = getattr(a, 'group_cap', None) or a.call_cap", "cap = a.call_cap", f'{T3}::test_a_group_question_has_a_limit_of_its_own')
MUT['name_after_create'] = (F, "        self.template = database        # named before", "        pass        # named before", f'{T3}::test_a_database_that_is_being_made_is_already_named_for_removal')

MUT2 = {
 'group_as_person': (F, "ids, of=('member', 'group'), relation=rel)", "ids, relation=rel)", f'{T3}::test_a_group_is_asked_as_a_group_and_its_answers_are_held_against_check'),
 'group_referee_off': (F, "self.expect(said == truth, 'check and \"what can X see\" of a group disagree'", "self.expect(True, 'check and \"what can X see\" of a group disagree'", f'{T3}::test_a_group_is_asked_as_a_group_and_its_answers_are_held_against_check'),
 'can_view_not_held': (F, "self.expect(not got, 'a group sees", "self.expect(True, 'a group sees", f'{T3}::test_a_group_is_asked_as_a_group_and_its_answers_are_held_against_check'),
 'group_checks_only_random_places': (F, "for name in [*listed[g][1], *(", "for name in [*(", f'{T3}::test_the_sampled_classes_are_in_the_order_of_their_true_sizes'),
 'write_not_checked_in_db': (F, "        bad = [f'{op} {raw}' for op, raw in ops if self.stored(raw) != (op == 'add')]", "        bad = []", f'{T3}::test_a_write_that_is_not_in_the_database_is_said'),
 'restore_not_checked': (F, "self.expect(states[0] == states[2],", "self.expect(True,", f'{T3}::test_a_removal_that_does_not_restore_the_answers_is_said'),
 'left_dir_of_any_place': (R, "where.name.startswith('full-') and where.parent == Path(a.dbdir) and where.is_dir()", "where.is_dir()", f'{T3}::test_only_what_a_stopped_cell_made_in_its_place_is_removed'),
 'left_kept_db_removed': (R, " or start.get('keep_db'):", ":", f'{T3}::test_only_what_a_stopped_cell_made_in_its_place_is_removed'),
 'runner_hides_failed_check': (R, "        if any(c not in (0, 3) for c in codes):\n            return 1", "        if False:\n            return 1", f'{T3}::test_the_runner_says_how_its_cells_ended'),
 'machine_lock_not_taken': (R, "                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)\n                fcntl.flock(here", "                fcntl.flock(here", f'{T3}::test_a_second_runner_is_refused_by_either_lock'),
 'db_lock_not_taken': (R, "                fcntl.flock(here, fcntl.LOCK_EX | fcntl.LOCK_NB)\n", "", f'{T3}::test_a_second_runner_is_refused_by_either_lock'),
 'need_not_scaled': (R, "round(n * a.scale)", "n", f'{T3}::test_the_room_a_cell_needs_goes_with_its_size'),
 'scale_not_in_signature': (F, "'tag', 'again', 'mode')", "'tag', 'again', 'mode', 'scale')", f'{T3}::test_the_settings_of_the_library_and_of_the_cell_are_in_the_signature'),
 'graph_form_not_in_signature': (F, "'tag', 'again', 'mode')", "'tag', 'again', 'mode', 'graph_form')", f'{T3}::test_the_settings_of_the_library_and_of_the_cell_are_in_the_signature'),
 'code_not_in_signature': (F, "return digest(code_signature(a), gen.schema_text(getattr(a, 'world', 'jira')),", "return digest(gen.schema_text(getattr(a, 'world', 'jira')),", f'{T3}::test_the_settings_of_the_library_and_of_the_cell_are_in_the_signature'),
 'knobs_not_in_signature': (F, ", *([knobs()] if knobs() else []))", ")", f'{T3}::test_the_settings_of_the_library_and_of_the_cell_are_in_the_signature'),
 'runner_sets_no_knobs': (R, "        os.environ.update(KNOBS)\n", "", f'{T3}::test_stopped_in_the_second_cell_of_three_it_goes_on_with_three_whole_columns'),
 'empty_unflagged': (F, "return ', group' in r['op'] and r.get('size_max') == 0", "return False", f'{T3}::test_the_report_flags_an_empty_group_row_and_says_the_naming'),
 'naming_unsaid': (F, "            if r.get('naming_p50_ms'):\n", "            if False:\n", f'{T3}::test_the_report_flags_an_empty_group_row_and_says_the_naming'),
 'seeded_ignored': (F, "        if seeded is None:\n", "        if True:\n", f'{T3}::test_a_seeded_file_is_not_generated_a_second_time'),
 'disputed_off': (F, "        if n := sum(len(engines) > 1 for engines in given.values()):", "        if n := 0:", f'{T3}::test_a_wrong_graph_index_does_not_pass_unmarked_beside_two_engines_called_wrong'),
 'place_every_call': (F, "if not op.startswith('check') or time.perf_counter_ns() - told > 1e8:", "if True:", f'{T3}::test_the_place_of_a_stage_is_not_written_before_every_check'),
 'full_disk_traceback': (F, "        with contextlib.suppress(OSError):      # a full disk", "        if True:      # a full disk", f'{T3}::test_a_failed_stage_on_a_full_disk_is_an_error_and_not_a_finished_one'),
 'torn_line_glued': (F, "            fh.write(b'\\n')                     # after", "            pass                     # after", f'{T3}::test_a_record_cut_short_does_not_stop_the_runner_or_spoil_the_next_one'),
 'busy_wait_not_stoppable': (R, "if why is None or stopped() or", "if why is None or", f'{T3}::test_a_runner_that_waits_for_a_quiet_machine_can_be_stopped'),
}
MUT.update(MUT2)
for name in (MUT2 if sys.argv[1:] == ['new'] else sys.argv[1:] or MUT):
    f, old, new, tests = MUT[name]
    shutil.rmtree(M, ignore_errors=True)
    shutil.copytree(W, M, ignore=shutil.ignore_patterns('__pycache__', '.git', 'formal', 'docs'))
    s = (M / f).read_text()
    assert s.count(old) == 1, (name, s.count(old))
    (M / f).write_text(s.replace(old, new))
    for c in (['init', '-q'], ['add', '-A'], ['-c', 'user.name=x', '-c', 'user.email=x@x', 'commit', '-qm', 'x']):
        subprocess.run(['git', '-c', 'core.hooksPath=/dev/null', *c], cwd=M, check=True, capture_output=True)
    env = dict(os.environ, PYTHONPATH=f'{M}:{M}/src')
    try:
        got = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-x', '-p', 'no:cacheprovider', *tests.split()], cwd=M, env=env, capture_output=True, text=True, timeout=700)
        lines = [l for l in got.stdout.splitlines() if l.startswith(('E  ', 'FAILED'))][:6] + got.stdout.splitlines()[-1:]
        rc = got.returncode
    except subprocess.TimeoutExpired:
        rc, lines = -1, ['timeout']
    with OUT.open('a') as o:
        o.write(f"=== {name}: {'RED' if rc else 'GREEN'} rc={rc}\n" + '\n'.join(x[:300] for x in lines) + '\n')
    print(name, 'RED' if rc else 'GREEN', rc, flush=True)
shutil.rmtree(M, ignore_errors=True)
