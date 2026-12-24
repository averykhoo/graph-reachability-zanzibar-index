import tempfile, pathlib, pytest, tests.test_tk350_columnar_db as T
for name in ['none','exclusion ignored', 'one relation never re-evaluated', 'dependents through from forgotten','paths through two new edges forgotten']:
    mp=pytest.MonkeyPatch()
    if name!='none': T._sabotage(mp,name)
    for seed in (3,11,12):
        try: r=T._run('sqlite',seed,20,pathlib.Path(tempfile.mkdtemp(dir='/var/tmp/duckf')))[0]
        except AssertionError as e: r=str(e)[:170]
        print(name,seed,r)
    mp.undo()
