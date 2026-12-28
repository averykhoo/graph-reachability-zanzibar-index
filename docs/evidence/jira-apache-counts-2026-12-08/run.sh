#!/bin/bash
# per project: key total created_last_365d
k=$1
t=$(curl -s -m 40 "https://issues.apache.org/jira/rest/api/2/search?jql=project%3D%22$k%22&maxResults=0" | sed -n 's/.*"total":\([0-9]*\).*/\1/p')
r=$(curl -s -m 40 "https://issues.apache.org/jira/rest/api/2/search?jql=project%3D%22$k%22%20AND%20created%3E%3D-365d&maxResults=0" | sed -n 's/.*"total":\([0-9]*\).*/\1/p')
echo "$k ${t:-NA} ${r:-NA}"
