-- made by make_dumps.py with zanzibar-index 0.1.3; do not edit
BEGIN TRANSACTION;
CREATE TABLE zanzibar_delta_outbox (
	id INTEGER NOT NULL, 
	store_id VARCHAR NOT NULL, 
	subject_node_id INTEGER NOT NULL, 
	object_node_id INTEGER NOT NULL, 
	action VARCHAR NOT NULL, 
	subject_type VARCHAR NOT NULL, 
	subject_name VARCHAR NOT NULL, 
	subject_predicate VARCHAR NOT NULL, 
	object_type VARCHAR NOT NULL, 
	object_name VARCHAR NOT NULL, 
	object_predicate VARCHAR NOT NULL, 
	PRIMARY KEY (id)
);
INSERT INTO "zanzibar_delta_outbox" VALUES(1,'a',1,2,'ADDED','user','alice','...','group','eng','member');
INSERT INTO "zanzibar_delta_outbox" VALUES(2,'a',1,3,'ADDED','user','alice','...','doc','1','viewer.0');
INSERT INTO "zanzibar_delta_outbox" VALUES(3,'a',2,3,'ADDED','group','eng','member','doc','1','viewer.0');
INSERT INTO "zanzibar_delta_outbox" VALUES(4,'a',1,4,'ADDED','user','alice','...','doc','1','viewer');
INSERT INTO "zanzibar_delta_outbox" VALUES(5,'a',5,6,'ADDED','user','*','...','doc','2','viewer.0');
INSERT INTO "zanzibar_delta_outbox" VALUES(6,'a',8,9,'ADDED','user','mallory','...','doc','2','banned');
INSERT INTO "zanzibar_delta_outbox" VALUES(7,'a',8,10,'ADDED','user','mallory','...','doc','2','viewer.1');
INSERT INTO "zanzibar_delta_outbox" VALUES(8,'a',11,12,'ADDED','user','bob','...','doc','3','viewer.0');
INSERT INTO "zanzibar_delta_outbox" VALUES(9,'a',11,13,'ADDED','user','bob','...','doc','3','viewer');
INSERT INTO "zanzibar_delta_outbox" VALUES(10,'a',14,12,'ADDED','user','carol','...','doc','3','viewer.0');
INSERT INTO "zanzibar_delta_outbox" VALUES(11,'a',14,13,'ADDED','user','carol','...','doc','3','viewer');
INSERT INTO "zanzibar_delta_outbox" VALUES(12,'a',14,12,'REMOVED','user','carol','...','doc','3','viewer.0');
INSERT INTO "zanzibar_delta_outbox" VALUES(13,'a',14,13,'REMOVED','user','carol','...','doc','3','viewer');
INSERT INTO "zanzibar_delta_outbox" VALUES(14,'b',15,16,'ADDED','user','alice','...','group','eng','member');
INSERT INTO "zanzibar_delta_outbox" VALUES(15,'b',15,17,'ADDED','user','alice','...','doc','1','viewer.0');
INSERT INTO "zanzibar_delta_outbox" VALUES(16,'b',16,17,'ADDED','group','eng','member','doc','1','viewer.0');
INSERT INTO "zanzibar_delta_outbox" VALUES(17,'b',15,18,'ADDED','user','alice','...','doc','1','viewer');
INSERT INTO "zanzibar_delta_outbox" VALUES(18,'b',19,20,'ADDED','user','*','...','doc','2','viewer.0');
INSERT INTO "zanzibar_delta_outbox" VALUES(19,'b',22,23,'ADDED','user','mallory','...','doc','2','banned');
INSERT INTO "zanzibar_delta_outbox" VALUES(20,'b',22,24,'ADDED','user','mallory','...','doc','2','viewer.1');
INSERT INTO "zanzibar_delta_outbox" VALUES(21,'b',25,26,'ADDED','user','bob','...','doc','3','viewer.0');
INSERT INTO "zanzibar_delta_outbox" VALUES(22,'b',25,27,'ADDED','user','bob','...','doc','3','viewer');
INSERT INTO "zanzibar_delta_outbox" VALUES(23,'b',28,26,'ADDED','user','carol','...','doc','3','viewer.0');
INSERT INTO "zanzibar_delta_outbox" VALUES(24,'b',28,27,'ADDED','user','carol','...','doc','3','viewer');
INSERT INTO "zanzibar_delta_outbox" VALUES(25,'b',28,26,'REMOVED','user','carol','...','doc','3','viewer.0');
INSERT INTO "zanzibar_delta_outbox" VALUES(26,'b',28,27,'REMOVED','user','carol','...','doc','3','viewer');
INSERT INTO "zanzibar_delta_outbox" VALUES(27,'raw',29,30,'ADDED','user','dan','...','group','raw','member');
CREATE TABLE zanzibar_edge (
	id INTEGER NOT NULL, 
	store_id VARCHAR NOT NULL, 
	subject_id INTEGER NOT NULL, 
	object_id INTEGER NOT NULL, 
	direct_edge_count INTEGER NOT NULL, 
	indirect_edge_count INTEGER NOT NULL, 
	derived BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT zanzibar_edge_unique_constraint UNIQUE (store_id, subject_id, object_id), 
	FOREIGN KEY(store_id) REFERENCES zanzibar_store (id), 
	FOREIGN KEY(subject_id) REFERENCES zanzibar_node (id), 
	FOREIGN KEY(object_id) REFERENCES zanzibar_node (id)
);
INSERT INTO "zanzibar_edge" VALUES(1,'a',1,2,1,1,0);
INSERT INTO "zanzibar_edge" VALUES(2,'a',1,3,0,1,0);
INSERT INTO "zanzibar_edge" VALUES(3,'a',2,3,1,1,0);
INSERT INTO "zanzibar_edge" VALUES(4,'a',1,4,1,1,1);
INSERT INTO "zanzibar_edge" VALUES(5,'a',5,6,1,1,0);
INSERT INTO "zanzibar_edge" VALUES(6,'a',8,9,1,1,0);
INSERT INTO "zanzibar_edge" VALUES(7,'a',8,10,1,1,0);
INSERT INTO "zanzibar_edge" VALUES(8,'a',11,12,1,1,0);
INSERT INTO "zanzibar_edge" VALUES(9,'a',11,13,1,1,1);
INSERT INTO "zanzibar_edge" VALUES(10,'b',15,16,1,1,0);
INSERT INTO "zanzibar_edge" VALUES(11,'b',15,17,0,1,0);
INSERT INTO "zanzibar_edge" VALUES(12,'b',16,17,1,1,0);
INSERT INTO "zanzibar_edge" VALUES(13,'b',15,18,1,1,1);
INSERT INTO "zanzibar_edge" VALUES(14,'b',19,20,1,1,0);
INSERT INTO "zanzibar_edge" VALUES(15,'b',22,23,1,1,0);
INSERT INTO "zanzibar_edge" VALUES(16,'b',22,24,1,1,0);
INSERT INTO "zanzibar_edge" VALUES(17,'b',25,26,1,1,0);
INSERT INTO "zanzibar_edge" VALUES(18,'b',25,27,1,1,1);
INSERT INTO "zanzibar_edge" VALUES(19,'raw',29,30,1,1,0);
CREATE TABLE zanzibar_index_cursor (
	id INTEGER NOT NULL, 
	index_store_id VARCHAR NOT NULL, 
	source_store_id VARCHAR NOT NULL, 
	applied_log_id INTEGER NOT NULL, 
	stalled_after INTEGER, 
	stall_error VARCHAR, 
	PRIMARY KEY (id), 
	CONSTRAINT zanzibar_index_cursor_unique UNIQUE (index_store_id)
);
INSERT INTO "zanzibar_index_cursor" VALUES(1,'a','a',7,NULL,NULL);
INSERT INTO "zanzibar_index_cursor" VALUES(2,'b','b',14,NULL,NULL);
CREATE TABLE zanzibar_node (
	id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, 
	store_id VARCHAR NOT NULL, 
	predicate VARCHAR NOT NULL, 
	type VARCHAR NOT NULL, 
	name VARCHAR NOT NULL, 
	wildcard VARCHAR NOT NULL, 
	implicit BOOLEAN NOT NULL, 
	reference_count INTEGER NOT NULL, 
	CONSTRAINT zanzibar_node_unique_constraint UNIQUE (store_id, predicate, type, name, wildcard), 
	FOREIGN KEY(store_id) REFERENCES zanzibar_store (id)
);
INSERT INTO "zanzibar_node" VALUES(1,'a','...','user','alice','',1,2);
INSERT INTO "zanzibar_node" VALUES(2,'a','member','group','eng','',0,2);
INSERT INTO "zanzibar_node" VALUES(3,'a','viewer.0','doc','1','',1,1);
INSERT INTO "zanzibar_node" VALUES(4,'a','viewer','doc','1','',0,1);
INSERT INTO "zanzibar_node" VALUES(5,'a','...','user','*','any',1,1);
INSERT INTO "zanzibar_node" VALUES(6,'a','viewer.0','doc','2','',1,1);
INSERT INTO "zanzibar_node" VALUES(7,'a','viewer','doc','2','',0,0);
INSERT INTO "zanzibar_node" VALUES(8,'a','...','user','mallory','',1,2);
INSERT INTO "zanzibar_node" VALUES(9,'a','banned','doc','2','',1,1);
INSERT INTO "zanzibar_node" VALUES(10,'a','viewer.1','doc','2','',1,1);
INSERT INTO "zanzibar_node" VALUES(11,'a','...','user','bob','',1,2);
INSERT INTO "zanzibar_node" VALUES(12,'a','viewer.0','doc','3','',1,1);
INSERT INTO "zanzibar_node" VALUES(13,'a','viewer','doc','3','',0,1);
INSERT INTO "zanzibar_node" VALUES(15,'b','...','user','alice','',1,2);
INSERT INTO "zanzibar_node" VALUES(16,'b','member','group','eng','',0,2);
INSERT INTO "zanzibar_node" VALUES(17,'b','viewer.0','doc','1','',1,1);
INSERT INTO "zanzibar_node" VALUES(18,'b','viewer','doc','1','',0,1);
INSERT INTO "zanzibar_node" VALUES(19,'b','...','user','*','any',1,1);
INSERT INTO "zanzibar_node" VALUES(20,'b','viewer.0','doc','2','',1,1);
INSERT INTO "zanzibar_node" VALUES(21,'b','viewer','doc','2','',0,0);
INSERT INTO "zanzibar_node" VALUES(22,'b','...','user','mallory','',1,2);
INSERT INTO "zanzibar_node" VALUES(23,'b','banned','doc','2','',1,1);
INSERT INTO "zanzibar_node" VALUES(24,'b','viewer.1','doc','2','',1,1);
INSERT INTO "zanzibar_node" VALUES(25,'b','...','user','bob','',1,2);
INSERT INTO "zanzibar_node" VALUES(26,'b','viewer.0','doc','3','',1,1);
INSERT INTO "zanzibar_node" VALUES(27,'b','viewer','doc','3','',0,1);
INSERT INTO "zanzibar_node" VALUES(29,'raw','...','user','dan','',1,1);
INSERT INTO "zanzibar_node" VALUES(30,'raw','member','group','raw','',1,1);
CREATE TABLE zanzibar_relation_tuple (
	id INTEGER NOT NULL, 
	store_id VARCHAR NOT NULL, 
	subject_predicate VARCHAR NOT NULL, 
	subject_type VARCHAR NOT NULL, 
	subject_name VARCHAR NOT NULL, 
	relation VARCHAR NOT NULL, 
	object_type VARCHAR NOT NULL, 
	object_name VARCHAR NOT NULL, 
	created_at FLOAT NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT zanzibar_relation_tuple_unique UNIQUE (store_id, subject_predicate, subject_type, subject_name, relation, object_type, object_name)
);
INSERT INTO "zanzibar_relation_tuple" VALUES(1,'a','...','user','alice','member','group','eng',1798444331.5951707);
INSERT INTO "zanzibar_relation_tuple" VALUES(2,'a','member','group','eng','viewer','doc','1',1798444331.6198349);
INSERT INTO "zanzibar_relation_tuple" VALUES(3,'a','...','user','*','viewer','doc','2',1798444331.6483021);
INSERT INTO "zanzibar_relation_tuple" VALUES(4,'a','...','user','mallory','banned','doc','2',1798444331.66271);
INSERT INTO "zanzibar_relation_tuple" VALUES(5,'a','...','user','bob','viewer','doc','3',1798444331.6829965);
INSERT INTO "zanzibar_relation_tuple" VALUES(6,'b','...','user','alice','member','group','eng',1798444331.7438405);
INSERT INTO "zanzibar_relation_tuple" VALUES(7,'b','member','group','eng','viewer','doc','1',1798444331.7560189);
INSERT INTO "zanzibar_relation_tuple" VALUES(8,'b','...','user','*','viewer','doc','2',1798444331.7766211);
INSERT INTO "zanzibar_relation_tuple" VALUES(9,'b','...','user','mallory','banned','doc','2',1798444331.7912276);
INSERT INTO "zanzibar_relation_tuple" VALUES(10,'b','...','user','bob','viewer','doc','3',1798444331.8106325);
INSERT INTO "zanzibar_relation_tuple" VALUES(11,'src','...','user','alice','member','group','eng',1798444331.866776);
INSERT INTO "zanzibar_relation_tuple" VALUES(12,'src','member','group','eng','viewer','doc','1',1798444331.870213);
INSERT INTO "zanzibar_relation_tuple" VALUES(13,'src','...','user','*','viewer','doc','2',1798444331.8729239);
INSERT INTO "zanzibar_relation_tuple" VALUES(14,'src','...','user','mallory','banned','doc','2',1798444331.8756733);
INSERT INTO "zanzibar_relation_tuple" VALUES(15,'src','...','user','bob','viewer','doc','3',1798444331.8783865);
CREATE TABLE zanzibar_residue (
	id INTEGER NOT NULL, 
	store_id VARCHAR NOT NULL, 
	object_node_id INTEGER NOT NULL, 
	relation VARCHAR NOT NULL, 
	stars VARCHAR NOT NULL, 
	neg VARCHAR NOT NULL, 
	upos VARCHAR NOT NULL, 
	version INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT zanzibar_residue_unique UNIQUE (store_id, object_node_id), 
	FOREIGN KEY(object_node_id) REFERENCES zanzibar_node (id)
);
INSERT INTO "zanzibar_residue" VALUES(1,'a',4,'viewer','[]','[]','[2]',1);
INSERT INTO "zanzibar_residue" VALUES(2,'a',7,'viewer','[["user", "..."]]','[8]','[]',2);
INSERT INTO "zanzibar_residue" VALUES(3,'b',18,'viewer','[]','[]','[16]',1);
INSERT INTO "zanzibar_residue" VALUES(4,'b',21,'viewer','[["user", "..."]]','[22]','[]',2);
CREATE TABLE zanzibar_residue_ref (
	id INTEGER NOT NULL, 
	store_id VARCHAR NOT NULL, 
	subject_node_id INTEGER NOT NULL, 
	object_node_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT zanzibar_residue_ref_unique UNIQUE (store_id, subject_node_id, object_node_id)
);
INSERT INTO "zanzibar_residue_ref" VALUES(1,'a',2,4);
INSERT INTO "zanzibar_residue_ref" VALUES(2,'a',8,7);
INSERT INTO "zanzibar_residue_ref" VALUES(3,'b',16,18);
INSERT INTO "zanzibar_residue_ref" VALUES(4,'b',22,21);
CREATE TABLE zanzibar_schema_record (
	store_id VARCHAR NOT NULL, 
	schema_text VARCHAR NOT NULL, 
	object_wildcard_shapes VARCHAR NOT NULL, 
	created_at FLOAT NOT NULL, 
	PRIMARY KEY (store_id)
);
INSERT INTO "zanzibar_schema_record" VALUES('a','
model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define banned: [user]
    define viewer: [user, user:*, group#member] but not banned
','[]',1798444331.58148);
INSERT INTO "zanzibar_schema_record" VALUES('b','
model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define banned: [user]
    define viewer: [user, user:*, group#member] but not banned
','[]',1798444331.737942);
INSERT INTO "zanzibar_schema_record" VALUES('src','
model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define banned: [user]
    define viewer: [user, user:*, group#member] but not banned
','[]',1798444331.8620055);
INSERT INTO "zanzibar_schema_record" VALUES('raw','
model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define banned: [user]
    define viewer: [user, user:*, group#member] but not banned
','[]',1798444331.8809331);
CREATE TABLE zanzibar_store (
	id VARCHAR NOT NULL, 
	description VARCHAR NOT NULL, 
	created_at FLOAT NOT NULL, 
	PRIMARY KEY (id)
);
INSERT INTO "zanzibar_store" VALUES('a','',1798444331.5841);
INSERT INTO "zanzibar_store" VALUES('b','',1798444331.7387328);
INSERT INTO "zanzibar_store" VALUES('raw','',1798444331.8822291);
CREATE TABLE zanzibar_tuple_log (
	id INTEGER NOT NULL, 
	store_id VARCHAR NOT NULL, 
	op VARCHAR NOT NULL, 
	subject_predicate VARCHAR NOT NULL, 
	subject_type VARCHAR NOT NULL, 
	subject_name VARCHAR NOT NULL, 
	relation VARCHAR NOT NULL, 
	object_type VARCHAR NOT NULL, 
	object_name VARCHAR NOT NULL, 
	created_at FLOAT NOT NULL, 
	PRIMARY KEY (id)
);
INSERT INTO "zanzibar_tuple_log" VALUES(1,'a','ADD','...','user','alice','member','group','eng',1798444331.5954733);
INSERT INTO "zanzibar_tuple_log" VALUES(2,'a','ADD','member','group','eng','viewer','doc','1',1798444331.6201119);
INSERT INTO "zanzibar_tuple_log" VALUES(3,'a','ADD','...','user','*','viewer','doc','2',1798444331.648514);
INSERT INTO "zanzibar_tuple_log" VALUES(4,'a','ADD','...','user','mallory','banned','doc','2',1798444331.6629419);
INSERT INTO "zanzibar_tuple_log" VALUES(5,'a','ADD','...','user','bob','viewer','doc','3',1798444331.6832154);
INSERT INTO "zanzibar_tuple_log" VALUES(6,'a','ADD','...','user','carol','viewer','doc','3',1798444331.7008023);
INSERT INTO "zanzibar_tuple_log" VALUES(7,'a','REMOVE','...','user','carol','viewer','doc','3',1798444331.7196987);
INSERT INTO "zanzibar_tuple_log" VALUES(8,'b','ADD','...','user','alice','member','group','eng',1798444331.7441177);
INSERT INTO "zanzibar_tuple_log" VALUES(9,'b','ADD','member','group','eng','viewer','doc','1',1798444331.7562404);
INSERT INTO "zanzibar_tuple_log" VALUES(10,'b','ADD','...','user','*','viewer','doc','2',1798444331.7768621);
INSERT INTO "zanzibar_tuple_log" VALUES(11,'b','ADD','...','user','mallory','banned','doc','2',1798444331.7914443);
INSERT INTO "zanzibar_tuple_log" VALUES(12,'b','ADD','...','user','bob','viewer','doc','3',1798444331.8108649);
INSERT INTO "zanzibar_tuple_log" VALUES(13,'b','ADD','...','user','carol','viewer','doc','3',1798444331.8283913);
INSERT INTO "zanzibar_tuple_log" VALUES(14,'b','REMOVE','...','user','carol','viewer','doc','3',1798444331.8459454);
INSERT INTO "zanzibar_tuple_log" VALUES(15,'src','ADD','...','user','alice','member','group','eng',1798444331.8670025);
INSERT INTO "zanzibar_tuple_log" VALUES(16,'src','ADD','member','group','eng','viewer','doc','1',1798444331.8704152);
INSERT INTO "zanzibar_tuple_log" VALUES(17,'src','ADD','...','user','*','viewer','doc','2',1798444331.8731222);
INSERT INTO "zanzibar_tuple_log" VALUES(18,'src','ADD','...','user','mallory','banned','doc','2',1798444331.8759267);
INSERT INTO "zanzibar_tuple_log" VALUES(19,'src','ADD','...','user','bob','viewer','doc','3',1798444331.8786166);
CREATE INDEX ix_zanzibar_residue_ref_store_object ON zanzibar_residue_ref (store_id, object_node_id);
CREATE INDEX ix_zanzibar_delta_outbox_store_id_id ON zanzibar_delta_outbox (store_id, id);
CREATE INDEX ix_zanzibar_tuple_log_store_id_id ON zanzibar_tuple_log (store_id, id);
CREATE INDEX ix_zanzibar_index_cursor_source_store_id ON zanzibar_index_cursor (source_store_id);
CREATE INDEX ix_zanzibar_relation_tuple_store_id ON zanzibar_relation_tuple (store_id);
CREATE INDEX ix_zanzibar_node_store_id ON zanzibar_node (store_id);
CREATE INDEX ix_zanzibar_edge_store_object ON zanzibar_edge (store_id, object_id);
CREATE INDEX ix_zanzibar_residue_object_node_id ON zanzibar_residue (object_node_id);
CREATE INDEX ix_zanzibar_residue_store_id ON zanzibar_residue (store_id);
DELETE FROM "sqlite_sequence";
INSERT INTO "sqlite_sequence" VALUES('zanzibar_node',30);
COMMIT;
