create unique index node_store_id_id on zanzibar_node (store_id, id); drop index ix_zanzibar_node_store_id;
alter table zanzibar_edge drop constraint zanzibar_edge_subject_id_fkey, drop constraint zanzibar_edge_object_id_fkey;
alter table zanzibar_edge add constraint fks foreign key (store_id, subject_id) references zanzibar_node (store_id, id), add constraint fko foreign key (store_id, object_id) references zanzibar_node (store_id, id);
