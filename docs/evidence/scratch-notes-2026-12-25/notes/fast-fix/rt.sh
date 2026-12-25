# rt.sh TREE args: pytest with the prototype on copy TREE
S=/tmp/claude-0/s/625499367457/scratchpad; T=$S/$1; shift; cd $T; D=$S/wtfastglue/docs/evidence/tk349-fastest-glue-2026-12-25
[ -n "$BG" ] && :
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD:$PWD/src:$D nice timeout ${TMO:-1500} ../v313/bin/python -m pytest -c pytest.ini -p glueplugin -p no:cacheprovider -q "$@"; echo rc $?
