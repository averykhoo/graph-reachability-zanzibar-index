# t.sh <venv> <tag> <tree> files...
v=$1; tag=$2; tree=$3; shift 3; cd $tree || exit 9
PYTHONPATH=$tree:$tree/src $v/bin/python -c "import zanzibar,sqlalchemy,sqlmodel;print(zanzibar.__file__,sqlalchemy.__version__,sqlmodel.__version__)" > $D/t-$tag.log 2>&1
PYTHONPATH=$tree:$tree/src $v/bin/python -m pytest -q -p no:cacheprovider "$@" >> $D/t-$tag.log 2>&1; rc=$?
echo "rc=$rc" >> $D/t-$tag.log; exit $rc
