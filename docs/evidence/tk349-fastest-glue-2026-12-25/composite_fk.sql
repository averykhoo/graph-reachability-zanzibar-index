-- plan step 1 (row 353): the edge table's foreign keys point at (store_id, id) of the node table
create unique index zanzibar_node_store_id_id on zanzibar_node (store_id, id); drop index ix_zanzibar_node_store_id;
alter table zanzibar_edge drop constraint zanzibar_edge_subject_id_fkey, drop constraint zanzibar_edge_object_id_fkey;
alter table zanzibar_edge add constraint zanzibar_edge_subject_fkey foreign key (store_id, subject_id) references zanzibar_node (store_id, id), add constraint zanzibar_edge_object_fkey foreign key (store_id, object_id) references zanzibar_node (store_id, id);
