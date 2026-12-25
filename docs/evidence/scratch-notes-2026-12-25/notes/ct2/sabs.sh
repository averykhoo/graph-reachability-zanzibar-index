cd $(dirname $0); B=store/bitmap.py; P=$PWD
bash sab.sh "M1 ensure_cursor no lock" store/apply.py "        lock_source(session, source_store_id)
" "" t3.py pg:t 60 9
bash sab.sh "M1b build_index no lock" store/build.py "        lock_source(session, source_store_id)
" "" t3.py pg:t 60 9
bash sab.sh "M2 reads in a READ COMMITTED side session" $B "with snapshot_read(self.session) as snap:
                view" "with side_session(self.session) as snap:
                view" t2.py pg:t 2 12 own
bash sab.sh "M3 rebuild without the view lock" $B "        view.lock()
        saved" "        saved" t2.py pg:t 4 14 graph
bash sab.sh "M4 no interrupt mark on _write" $B "    @own_autoflush(lambda self: self.session, owns=True)
    def _write" "    def _write" t1.py $P/s.db 0 1
bash sab.sh "M5 header read before the lock" $B "        view.lock()
        header = view.header()
        if header is None:
            raise _no_view(self.store_id)
        return" "        header = view.header()
        if header is None:
            raise _no_view(self.store_id)
        view.lock()
        return" t2.py pg:t 4 12 graph
bash sab.sh "M6 transient recorded" $B "if not _transient(exc):" "if True:" t1.py $P/s.db 0 1
bash sab.sh "M7 lagging untokened read served" $B "                if header.watermark >= wanted:" "                if header.watermark >= wanted or tries == 0 and at_least is None and surface == 'expand':" t2.py pg:t 2 12 src
bash sab.sh "M8 cursor not asked" $B "        if index is not None:
            raise Graph" "        if False:
            raise Graph" t3.py pg:t 24 9
echo SABDONE
