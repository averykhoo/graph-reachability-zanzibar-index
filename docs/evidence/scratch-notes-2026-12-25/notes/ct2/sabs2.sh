bash sab.sh "M1 ensure_cursor no lock" store/apply.py "        lock_source(session, source_store_id)
" "" t3.py pg:t 90 9 
bash sab.sh "M1b build_index no lock" store/build.py "        lock_source(session, source_store_id)
" "" t3.py pg:t 60 9
echo DONE2
