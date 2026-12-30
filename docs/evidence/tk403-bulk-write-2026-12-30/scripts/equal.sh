for spec in "jira0.05|a big group|1" "jira0.05|a big group|2" "confluence0.05-r0.05|a big group|1" "confluence0.05-r0.05|a big group|2" "confluence0.05-r0.05|a page is|1" "confluence0.05-r0.05|a page is|2"; do
  IFS='|' read db k h <<< "$spec"
  HALVES=$h /root/.venvs/zanzibar/bin/python /tmp/claude-0/s/568974596689/scratchpad/bulkspike/scripts/run.py $db "$k" >/dev/null
  rm -f /var/tmp/bulkspike_data/base.sqlite*; cp /var/tmp/bulkspike_data/work-$db.sqlite /var/tmp/bulkspike_data/base.sqlite; [ -f /var/tmp/bulkspike_data/work-$db.sqlite-wal ] && cp /var/tmp/bulkspike_data/work-$db.sqlite-wal /var/tmp/bulkspike_data/base.sqlite-wal
  HALVES=$h /root/.venvs/zanzibar/bin/python /tmp/claude-0/s/568974596689/scratchpad/bulkspike/scripts/run.py $db "$k" --proto --alike | grep proto:
  echo "$spec"; /root/.venvs/zanzibar/bin/python /tmp/claude-0/s/568974596689/scratchpad/bulkspike/scripts/dump.py /var/tmp/bulkspike_data/base.sqlite /var/tmp/bulkspike_data/work-$db.sqlite
done
