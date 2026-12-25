# sab.sh name file python-replace-expr cmd...
S=/tmp/claude-0/s/625499367457/scratchpad; cd $S/notes/ct2
n=$1; W=$S/chkTsab; rm -rf $W; mkdir $W; cp -r $S/chkT/src $S/chkT/tests $W/
( cd $W/src/zanzibar && python3 - "$2" "$3" "$4" <<'P'
import sys
f,a,b=sys.argv[1:]; s=open(f).read(); assert s.count(a)>=1,(a,'missing'); open(f,'w').write(s.replace(a,b,1))
P
) || exit 1
shift 4; echo "### $n"; TREE=$W timeout 300 ./run.sh "$@" 2>&1 | grep -vE "^Exception ignored|_collection_gced|KeyboardInterrupt|^  File|^    " | tail -${TL:-6} | cut -c1-260; rm -rf $W
