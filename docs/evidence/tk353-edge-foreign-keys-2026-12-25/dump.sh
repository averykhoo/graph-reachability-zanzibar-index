/usr/lib/postgresql/16/bin/pg_dump -h 127.0.0.1 -p 56411 -U postgres -s -t zanzibar_node -t zanzibar_edge $1 | grep -v '^--\|^$\|^SET\|restrict' | sed 's/^ *//'
