-- made by make_dumps.py with zanzibar-index 0.1.3; do not edit
CREATE TABLE public.zanzibar_delta_outbox (
    id integer NOT NULL,
    store_id character varying NOT NULL,
    subject_node_id integer NOT NULL,
    object_node_id integer NOT NULL,
    action character varying NOT NULL,
    subject_type character varying NOT NULL,
    subject_name character varying NOT NULL,
    subject_predicate character varying NOT NULL,
    object_type character varying NOT NULL,
    object_name character varying NOT NULL,
    object_predicate character varying NOT NULL
);
CREATE SEQUENCE public.zanzibar_delta_outbox_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.zanzibar_delta_outbox_id_seq OWNED BY public.zanzibar_delta_outbox.id;
CREATE TABLE public.zanzibar_edge (
    id integer NOT NULL,
    store_id character varying NOT NULL,
    subject_id integer NOT NULL,
    object_id integer NOT NULL,
    direct_edge_count integer NOT NULL,
    indirect_edge_count integer NOT NULL,
    derived boolean NOT NULL
);
CREATE SEQUENCE public.zanzibar_edge_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.zanzibar_edge_id_seq OWNED BY public.zanzibar_edge.id;
CREATE TABLE public.zanzibar_index_cursor (
    id integer NOT NULL,
    index_store_id character varying NOT NULL,
    source_store_id character varying NOT NULL,
    applied_log_id integer NOT NULL,
    stalled_after integer,
    stall_error character varying
);
CREATE SEQUENCE public.zanzibar_index_cursor_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.zanzibar_index_cursor_id_seq OWNED BY public.zanzibar_index_cursor.id;
CREATE TABLE public.zanzibar_node (
    id integer NOT NULL,
    store_id character varying NOT NULL,
    predicate character varying NOT NULL,
    type character varying NOT NULL,
    name character varying NOT NULL,
    wildcard character varying NOT NULL,
    implicit boolean NOT NULL,
    reference_count integer NOT NULL
);
CREATE SEQUENCE public.zanzibar_node_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.zanzibar_node_id_seq OWNED BY public.zanzibar_node.id;
CREATE TABLE public.zanzibar_relation_tuple (
    id integer NOT NULL,
    store_id character varying NOT NULL,
    subject_predicate character varying NOT NULL,
    subject_type character varying NOT NULL,
    subject_name character varying NOT NULL,
    relation character varying NOT NULL,
    object_type character varying NOT NULL,
    object_name character varying NOT NULL,
    created_at double precision NOT NULL
);
CREATE SEQUENCE public.zanzibar_relation_tuple_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.zanzibar_relation_tuple_id_seq OWNED BY public.zanzibar_relation_tuple.id;
CREATE TABLE public.zanzibar_residue (
    id integer NOT NULL,
    store_id character varying NOT NULL,
    object_node_id integer NOT NULL,
    relation character varying NOT NULL,
    stars character varying NOT NULL,
    neg character varying NOT NULL,
    upos character varying NOT NULL,
    version integer NOT NULL
);
CREATE SEQUENCE public.zanzibar_residue_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.zanzibar_residue_id_seq OWNED BY public.zanzibar_residue.id;
CREATE TABLE public.zanzibar_residue_ref (
    id integer NOT NULL,
    store_id character varying NOT NULL,
    subject_node_id integer NOT NULL,
    object_node_id integer NOT NULL
);
CREATE SEQUENCE public.zanzibar_residue_ref_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.zanzibar_residue_ref_id_seq OWNED BY public.zanzibar_residue_ref.id;
CREATE TABLE public.zanzibar_schema_record (
    store_id character varying NOT NULL,
    schema_text character varying NOT NULL,
    object_wildcard_shapes character varying NOT NULL,
    created_at double precision NOT NULL
);
CREATE TABLE public.zanzibar_store (
    id character varying NOT NULL,
    description character varying NOT NULL,
    created_at double precision NOT NULL
);
CREATE TABLE public.zanzibar_tuple_log (
    id integer NOT NULL,
    store_id character varying NOT NULL,
    op character varying NOT NULL,
    subject_predicate character varying NOT NULL,
    subject_type character varying NOT NULL,
    subject_name character varying NOT NULL,
    relation character varying NOT NULL,
    object_type character varying NOT NULL,
    object_name character varying NOT NULL,
    created_at double precision NOT NULL
);
CREATE SEQUENCE public.zanzibar_tuple_log_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.zanzibar_tuple_log_id_seq OWNED BY public.zanzibar_tuple_log.id;
ALTER TABLE ONLY public.zanzibar_delta_outbox ALTER COLUMN id SET DEFAULT nextval('public.zanzibar_delta_outbox_id_seq'::regclass);
ALTER TABLE ONLY public.zanzibar_edge ALTER COLUMN id SET DEFAULT nextval('public.zanzibar_edge_id_seq'::regclass);
ALTER TABLE ONLY public.zanzibar_index_cursor ALTER COLUMN id SET DEFAULT nextval('public.zanzibar_index_cursor_id_seq'::regclass);
ALTER TABLE ONLY public.zanzibar_node ALTER COLUMN id SET DEFAULT nextval('public.zanzibar_node_id_seq'::regclass);
ALTER TABLE ONLY public.zanzibar_relation_tuple ALTER COLUMN id SET DEFAULT nextval('public.zanzibar_relation_tuple_id_seq'::regclass);
ALTER TABLE ONLY public.zanzibar_residue ALTER COLUMN id SET DEFAULT nextval('public.zanzibar_residue_id_seq'::regclass);
ALTER TABLE ONLY public.zanzibar_residue_ref ALTER COLUMN id SET DEFAULT nextval('public.zanzibar_residue_ref_id_seq'::regclass);
ALTER TABLE ONLY public.zanzibar_tuple_log ALTER COLUMN id SET DEFAULT nextval('public.zanzibar_tuple_log_id_seq'::regclass);
INSERT INTO public.zanzibar_delta_outbox VALUES (1, 'a', 1, 2, 'ADDED', 'user', 'alice', '...', 'group', 'eng', 'member');
INSERT INTO public.zanzibar_delta_outbox VALUES (2, 'a', 1, 3, 'ADDED', 'user', 'alice', '...', 'doc', '1', 'viewer.0');
INSERT INTO public.zanzibar_delta_outbox VALUES (3, 'a', 2, 3, 'ADDED', 'group', 'eng', 'member', 'doc', '1', 'viewer.0');
INSERT INTO public.zanzibar_delta_outbox VALUES (4, 'a', 1, 4, 'ADDED', 'user', 'alice', '...', 'doc', '1', 'viewer');
INSERT INTO public.zanzibar_delta_outbox VALUES (5, 'a', 5, 6, 'ADDED', 'user', '*', '...', 'doc', '2', 'viewer.0');
INSERT INTO public.zanzibar_delta_outbox VALUES (6, 'a', 8, 9, 'ADDED', 'user', 'mallory', '...', 'doc', '2', 'banned');
INSERT INTO public.zanzibar_delta_outbox VALUES (7, 'a', 8, 10, 'ADDED', 'user', 'mallory', '...', 'doc', '2', 'viewer.1');
INSERT INTO public.zanzibar_delta_outbox VALUES (8, 'a', 11, 12, 'ADDED', 'user', 'bob', '...', 'doc', '3', 'viewer.0');
INSERT INTO public.zanzibar_delta_outbox VALUES (9, 'a', 11, 13, 'ADDED', 'user', 'bob', '...', 'doc', '3', 'viewer');
INSERT INTO public.zanzibar_delta_outbox VALUES (10, 'a', 14, 12, 'ADDED', 'user', 'carol', '...', 'doc', '3', 'viewer.0');
INSERT INTO public.zanzibar_delta_outbox VALUES (11, 'a', 14, 13, 'ADDED', 'user', 'carol', '...', 'doc', '3', 'viewer');
INSERT INTO public.zanzibar_delta_outbox VALUES (12, 'a', 14, 12, 'REMOVED', 'user', 'carol', '...', 'doc', '3', 'viewer.0');
INSERT INTO public.zanzibar_delta_outbox VALUES (13, 'a', 14, 13, 'REMOVED', 'user', 'carol', '...', 'doc', '3', 'viewer');
INSERT INTO public.zanzibar_delta_outbox VALUES (14, 'b', 15, 16, 'ADDED', 'user', 'alice', '...', 'group', 'eng', 'member');
INSERT INTO public.zanzibar_delta_outbox VALUES (15, 'b', 15, 17, 'ADDED', 'user', 'alice', '...', 'doc', '1', 'viewer.0');
INSERT INTO public.zanzibar_delta_outbox VALUES (16, 'b', 16, 17, 'ADDED', 'group', 'eng', 'member', 'doc', '1', 'viewer.0');
INSERT INTO public.zanzibar_delta_outbox VALUES (17, 'b', 15, 18, 'ADDED', 'user', 'alice', '...', 'doc', '1', 'viewer');
INSERT INTO public.zanzibar_delta_outbox VALUES (18, 'b', 19, 20, 'ADDED', 'user', '*', '...', 'doc', '2', 'viewer.0');
INSERT INTO public.zanzibar_delta_outbox VALUES (19, 'b', 22, 23, 'ADDED', 'user', 'mallory', '...', 'doc', '2', 'banned');
INSERT INTO public.zanzibar_delta_outbox VALUES (20, 'b', 22, 24, 'ADDED', 'user', 'mallory', '...', 'doc', '2', 'viewer.1');
INSERT INTO public.zanzibar_delta_outbox VALUES (21, 'b', 25, 26, 'ADDED', 'user', 'bob', '...', 'doc', '3', 'viewer.0');
INSERT INTO public.zanzibar_delta_outbox VALUES (22, 'b', 25, 27, 'ADDED', 'user', 'bob', '...', 'doc', '3', 'viewer');
INSERT INTO public.zanzibar_delta_outbox VALUES (23, 'b', 28, 26, 'ADDED', 'user', 'carol', '...', 'doc', '3', 'viewer.0');
INSERT INTO public.zanzibar_delta_outbox VALUES (24, 'b', 28, 27, 'ADDED', 'user', 'carol', '...', 'doc', '3', 'viewer');
INSERT INTO public.zanzibar_delta_outbox VALUES (25, 'b', 28, 26, 'REMOVED', 'user', 'carol', '...', 'doc', '3', 'viewer.0');
INSERT INTO public.zanzibar_delta_outbox VALUES (26, 'b', 28, 27, 'REMOVED', 'user', 'carol', '...', 'doc', '3', 'viewer');
INSERT INTO public.zanzibar_delta_outbox VALUES (27, 'raw', 29, 30, 'ADDED', 'user', 'dan', '...', 'group', 'raw', 'member');
INSERT INTO public.zanzibar_edge VALUES (1, 'a', 1, 2, 1, 1, false);
INSERT INTO public.zanzibar_edge VALUES (2, 'a', 1, 3, 0, 1, false);
INSERT INTO public.zanzibar_edge VALUES (3, 'a', 2, 3, 1, 1, false);
INSERT INTO public.zanzibar_edge VALUES (4, 'a', 1, 4, 1, 1, true);
INSERT INTO public.zanzibar_edge VALUES (5, 'a', 5, 6, 1, 1, false);
INSERT INTO public.zanzibar_edge VALUES (6, 'a', 8, 9, 1, 1, false);
INSERT INTO public.zanzibar_edge VALUES (7, 'a', 8, 10, 1, 1, false);
INSERT INTO public.zanzibar_edge VALUES (8, 'a', 11, 12, 1, 1, false);
INSERT INTO public.zanzibar_edge VALUES (9, 'a', 11, 13, 1, 1, true);
INSERT INTO public.zanzibar_edge VALUES (12, 'b', 15, 16, 1, 1, false);
INSERT INTO public.zanzibar_edge VALUES (13, 'b', 15, 17, 0, 1, false);
INSERT INTO public.zanzibar_edge VALUES (14, 'b', 16, 17, 1, 1, false);
INSERT INTO public.zanzibar_edge VALUES (15, 'b', 15, 18, 1, 1, true);
INSERT INTO public.zanzibar_edge VALUES (16, 'b', 19, 20, 1, 1, false);
INSERT INTO public.zanzibar_edge VALUES (17, 'b', 22, 23, 1, 1, false);
INSERT INTO public.zanzibar_edge VALUES (18, 'b', 22, 24, 1, 1, false);
INSERT INTO public.zanzibar_edge VALUES (19, 'b', 25, 26, 1, 1, false);
INSERT INTO public.zanzibar_edge VALUES (20, 'b', 25, 27, 1, 1, true);
INSERT INTO public.zanzibar_edge VALUES (23, 'raw', 29, 30, 1, 1, false);
INSERT INTO public.zanzibar_index_cursor VALUES (1, 'a', 'a', 7, NULL, NULL);
INSERT INTO public.zanzibar_index_cursor VALUES (2, 'b', 'b', 14, NULL, NULL);
INSERT INTO public.zanzibar_node VALUES (3, 'a', 'viewer.0', 'doc', '1', '', true, 1);
INSERT INTO public.zanzibar_node VALUES (1, 'a', '...', 'user', 'alice', '', true, 2);
INSERT INTO public.zanzibar_node VALUES (4, 'a', 'viewer', 'doc', '1', '', false, 1);
INSERT INTO public.zanzibar_node VALUES (2, 'a', 'member', 'group', 'eng', '', false, 2);
INSERT INTO public.zanzibar_node VALUES (5, 'a', '...', 'user', '*', 'any', true, 1);
INSERT INTO public.zanzibar_node VALUES (6, 'a', 'viewer.0', 'doc', '2', '', true, 1);
INSERT INTO public.zanzibar_node VALUES (7, 'a', 'viewer', 'doc', '2', '', false, 0);
INSERT INTO public.zanzibar_node VALUES (9, 'a', 'banned', 'doc', '2', '', true, 1);
INSERT INTO public.zanzibar_node VALUES (8, 'a', '...', 'user', 'mallory', '', true, 2);
INSERT INTO public.zanzibar_node VALUES (10, 'a', 'viewer.1', 'doc', '2', '', true, 1);
INSERT INTO public.zanzibar_node VALUES (11, 'a', '...', 'user', 'bob', '', true, 2);
INSERT INTO public.zanzibar_node VALUES (12, 'a', 'viewer.0', 'doc', '3', '', true, 1);
INSERT INTO public.zanzibar_node VALUES (13, 'a', 'viewer', 'doc', '3', '', false, 1);
INSERT INTO public.zanzibar_node VALUES (17, 'b', 'viewer.0', 'doc', '1', '', true, 1);
INSERT INTO public.zanzibar_node VALUES (15, 'b', '...', 'user', 'alice', '', true, 2);
INSERT INTO public.zanzibar_node VALUES (18, 'b', 'viewer', 'doc', '1', '', false, 1);
INSERT INTO public.zanzibar_node VALUES (16, 'b', 'member', 'group', 'eng', '', false, 2);
INSERT INTO public.zanzibar_node VALUES (19, 'b', '...', 'user', '*', 'any', true, 1);
INSERT INTO public.zanzibar_node VALUES (20, 'b', 'viewer.0', 'doc', '2', '', true, 1);
INSERT INTO public.zanzibar_node VALUES (21, 'b', 'viewer', 'doc', '2', '', false, 0);
INSERT INTO public.zanzibar_node VALUES (23, 'b', 'banned', 'doc', '2', '', true, 1);
INSERT INTO public.zanzibar_node VALUES (22, 'b', '...', 'user', 'mallory', '', true, 2);
INSERT INTO public.zanzibar_node VALUES (24, 'b', 'viewer.1', 'doc', '2', '', true, 1);
INSERT INTO public.zanzibar_node VALUES (25, 'b', '...', 'user', 'bob', '', true, 2);
INSERT INTO public.zanzibar_node VALUES (26, 'b', 'viewer.0', 'doc', '3', '', true, 1);
INSERT INTO public.zanzibar_node VALUES (27, 'b', 'viewer', 'doc', '3', '', false, 1);
INSERT INTO public.zanzibar_node VALUES (29, 'raw', '...', 'user', 'dan', '', true, 1);
INSERT INTO public.zanzibar_node VALUES (30, 'raw', 'member', 'group', 'raw', '', true, 1);
INSERT INTO public.zanzibar_relation_tuple VALUES (1, 'a', '...', 'user', 'alice', 'member', 'group', 'eng', 1798444332.0685182);
INSERT INTO public.zanzibar_relation_tuple VALUES (2, 'a', 'member', 'group', 'eng', 'viewer', 'doc', '1', 1798444332.0942476);
INSERT INTO public.zanzibar_relation_tuple VALUES (3, 'a', '...', 'user', '*', 'viewer', 'doc', '2', 1798444332.1316516);
INSERT INTO public.zanzibar_relation_tuple VALUES (4, 'a', '...', 'user', 'mallory', 'banned', 'doc', '2', 1798444332.152358);
INSERT INTO public.zanzibar_relation_tuple VALUES (5, 'a', '...', 'user', 'bob', 'viewer', 'doc', '3', 1798444332.1823056);
INSERT INTO public.zanzibar_relation_tuple VALUES (7, 'b', '...', 'user', 'alice', 'member', 'group', 'eng', 1798444332.2850258);
INSERT INTO public.zanzibar_relation_tuple VALUES (8, 'b', 'member', 'group', 'eng', 'viewer', 'doc', '1', 1798444332.3015518);
INSERT INTO public.zanzibar_relation_tuple VALUES (9, 'b', '...', 'user', '*', 'viewer', 'doc', '2', 1798444332.331831);
INSERT INTO public.zanzibar_relation_tuple VALUES (10, 'b', '...', 'user', 'mallory', 'banned', 'doc', '2', 1798444332.3519561);
INSERT INTO public.zanzibar_relation_tuple VALUES (11, 'b', '...', 'user', 'bob', 'viewer', 'doc', '3', 1798444332.3799016);
INSERT INTO public.zanzibar_relation_tuple VALUES (13, 'src', '...', 'user', 'alice', 'member', 'group', 'eng', 1798444332.4673996);
INSERT INTO public.zanzibar_relation_tuple VALUES (14, 'src', 'member', 'group', 'eng', 'viewer', 'doc', '1', 1798444332.4708304);
INSERT INTO public.zanzibar_relation_tuple VALUES (15, 'src', '...', 'user', '*', 'viewer', 'doc', '2', 1798444332.473544);
INSERT INTO public.zanzibar_relation_tuple VALUES (16, 'src', '...', 'user', 'mallory', 'banned', 'doc', '2', 1798444332.4769173);
INSERT INTO public.zanzibar_relation_tuple VALUES (17, 'src', '...', 'user', 'bob', 'viewer', 'doc', '3', 1798444332.47954);
INSERT INTO public.zanzibar_residue VALUES (1, 'a', 4, 'viewer', '[]', '[]', '[2]', 1);
INSERT INTO public.zanzibar_residue VALUES (2, 'a', 7, 'viewer', '[["user", "..."]]', '[8]', '[]', 2);
INSERT INTO public.zanzibar_residue VALUES (3, 'b', 18, 'viewer', '[]', '[]', '[16]', 1);
INSERT INTO public.zanzibar_residue VALUES (4, 'b', 21, 'viewer', '[["user", "..."]]', '[22]', '[]', 2);
INSERT INTO public.zanzibar_residue_ref VALUES (1, 'a', 2, 4);
INSERT INTO public.zanzibar_residue_ref VALUES (2, 'a', 8, 7);
INSERT INTO public.zanzibar_residue_ref VALUES (3, 'b', 16, 18);
INSERT INTO public.zanzibar_residue_ref VALUES (4, 'b', 22, 21);
INSERT INTO public.zanzibar_schema_record VALUES ('a', '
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
', '[]', 1798444332.0562458);
INSERT INTO public.zanzibar_schema_record VALUES ('b', '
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
', '[]', 1798444332.2771766);
INSERT INTO public.zanzibar_schema_record VALUES ('src', '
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
', '[]', 1798444332.4616668);
INSERT INTO public.zanzibar_schema_record VALUES ('raw', '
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
', '[]', 1798444332.4818616);
INSERT INTO public.zanzibar_store VALUES ('a', '', 1798444332.0581486);
INSERT INTO public.zanzibar_store VALUES ('b', '', 1798444332.2781315);
INSERT INTO public.zanzibar_store VALUES ('raw', '', 1798444332.4834313);
INSERT INTO public.zanzibar_tuple_log VALUES (1, 'a', 'ADD', '...', 'user', 'alice', 'member', 'group', 'eng', 1798444332.0688004);
INSERT INTO public.zanzibar_tuple_log VALUES (2, 'a', 'ADD', 'member', 'group', 'eng', 'viewer', 'doc', '1', 1798444332.0944612);
INSERT INTO public.zanzibar_tuple_log VALUES (3, 'a', 'ADD', '...', 'user', '*', 'viewer', 'doc', '2', 1798444332.1319172);
INSERT INTO public.zanzibar_tuple_log VALUES (4, 'a', 'ADD', '...', 'user', 'mallory', 'banned', 'doc', '2', 1798444332.152656);
INSERT INTO public.zanzibar_tuple_log VALUES (5, 'a', 'ADD', '...', 'user', 'bob', 'viewer', 'doc', '3', 1798444332.1825175);
INSERT INTO public.zanzibar_tuple_log VALUES (6, 'a', 'ADD', '...', 'user', 'carol', 'viewer', 'doc', '3', 1798444332.2099695);
INSERT INTO public.zanzibar_tuple_log VALUES (7, 'a', 'REMOVE', '...', 'user', 'carol', 'viewer', 'doc', '3', 1798444332.2498107);
INSERT INTO public.zanzibar_tuple_log VALUES (8, 'b', 'ADD', '...', 'user', 'alice', 'member', 'group', 'eng', 1798444332.28523);
INSERT INTO public.zanzibar_tuple_log VALUES (9, 'b', 'ADD', 'member', 'group', 'eng', 'viewer', 'doc', '1', 1798444332.3018327);
INSERT INTO public.zanzibar_tuple_log VALUES (10, 'b', 'ADD', '...', 'user', '*', 'viewer', 'doc', '2', 1798444332.332112);
INSERT INTO public.zanzibar_tuple_log VALUES (11, 'b', 'ADD', '...', 'user', 'mallory', 'banned', 'doc', '2', 1798444332.3521743);
INSERT INTO public.zanzibar_tuple_log VALUES (12, 'b', 'ADD', '...', 'user', 'bob', 'viewer', 'doc', '3', 1798444332.3801267);
INSERT INTO public.zanzibar_tuple_log VALUES (13, 'b', 'ADD', '...', 'user', 'carol', 'viewer', 'doc', '3', 1798444332.4119067);
INSERT INTO public.zanzibar_tuple_log VALUES (14, 'b', 'REMOVE', '...', 'user', 'carol', 'viewer', 'doc', '3', 1798444332.4393873);
INSERT INTO public.zanzibar_tuple_log VALUES (15, 'src', 'ADD', '...', 'user', 'alice', 'member', 'group', 'eng', 1798444332.467672);
INSERT INTO public.zanzibar_tuple_log VALUES (16, 'src', 'ADD', 'member', 'group', 'eng', 'viewer', 'doc', '1', 1798444332.471033);
INSERT INTO public.zanzibar_tuple_log VALUES (17, 'src', 'ADD', '...', 'user', '*', 'viewer', 'doc', '2', 1798444332.473805);
INSERT INTO public.zanzibar_tuple_log VALUES (18, 'src', 'ADD', '...', 'user', 'mallory', 'banned', 'doc', '2', 1798444332.4771225);
INSERT INTO public.zanzibar_tuple_log VALUES (19, 'src', 'ADD', '...', 'user', 'bob', 'viewer', 'doc', '3', 1798444332.479803);
SELECT pg_catalog.setval('public.zanzibar_delta_outbox_id_seq', 27, true);
SELECT pg_catalog.setval('public.zanzibar_edge_id_seq', 23, true);
SELECT pg_catalog.setval('public.zanzibar_index_cursor_id_seq', 2, true);
SELECT pg_catalog.setval('public.zanzibar_node_id_seq', 30, true);
SELECT pg_catalog.setval('public.zanzibar_relation_tuple_id_seq', 17, true);
SELECT pg_catalog.setval('public.zanzibar_residue_id_seq', 4, true);
SELECT pg_catalog.setval('public.zanzibar_residue_ref_id_seq', 4, true);
SELECT pg_catalog.setval('public.zanzibar_tuple_log_id_seq', 19, true);
ALTER TABLE ONLY public.zanzibar_delta_outbox
    ADD CONSTRAINT zanzibar_delta_outbox_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.zanzibar_edge
    ADD CONSTRAINT zanzibar_edge_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.zanzibar_edge
    ADD CONSTRAINT zanzibar_edge_unique_constraint UNIQUE (store_id, subject_id, object_id);
ALTER TABLE ONLY public.zanzibar_index_cursor
    ADD CONSTRAINT zanzibar_index_cursor_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.zanzibar_index_cursor
    ADD CONSTRAINT zanzibar_index_cursor_unique UNIQUE (index_store_id);
ALTER TABLE ONLY public.zanzibar_node
    ADD CONSTRAINT zanzibar_node_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.zanzibar_node
    ADD CONSTRAINT zanzibar_node_unique_constraint UNIQUE (store_id, predicate, type, name, wildcard);
ALTER TABLE ONLY public.zanzibar_relation_tuple
    ADD CONSTRAINT zanzibar_relation_tuple_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.zanzibar_relation_tuple
    ADD CONSTRAINT zanzibar_relation_tuple_unique UNIQUE (store_id, subject_predicate, subject_type, subject_name, relation, object_type, object_name);
ALTER TABLE ONLY public.zanzibar_residue
    ADD CONSTRAINT zanzibar_residue_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.zanzibar_residue_ref
    ADD CONSTRAINT zanzibar_residue_ref_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.zanzibar_residue_ref
    ADD CONSTRAINT zanzibar_residue_ref_unique UNIQUE (store_id, subject_node_id, object_node_id);
ALTER TABLE ONLY public.zanzibar_residue
    ADD CONSTRAINT zanzibar_residue_unique UNIQUE (store_id, object_node_id);
ALTER TABLE ONLY public.zanzibar_schema_record
    ADD CONSTRAINT zanzibar_schema_record_pkey PRIMARY KEY (store_id);
ALTER TABLE ONLY public.zanzibar_store
    ADD CONSTRAINT zanzibar_store_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.zanzibar_tuple_log
    ADD CONSTRAINT zanzibar_tuple_log_pkey PRIMARY KEY (id);
CREATE INDEX ix_zanzibar_delta_outbox_store_id_id ON public.zanzibar_delta_outbox USING btree (store_id, id);
CREATE INDEX ix_zanzibar_edge_store_object ON public.zanzibar_edge USING btree (store_id, object_id);
CREATE INDEX ix_zanzibar_index_cursor_source_store_id ON public.zanzibar_index_cursor USING btree (source_store_id);
CREATE INDEX ix_zanzibar_node_store_id ON public.zanzibar_node USING btree (store_id);
CREATE INDEX ix_zanzibar_relation_tuple_store_id ON public.zanzibar_relation_tuple USING btree (store_id);
CREATE INDEX ix_zanzibar_residue_object_node_id ON public.zanzibar_residue USING btree (object_node_id);
CREATE INDEX ix_zanzibar_residue_ref_store_object ON public.zanzibar_residue_ref USING btree (store_id, object_node_id);
CREATE INDEX ix_zanzibar_residue_store_id ON public.zanzibar_residue USING btree (store_id);
CREATE INDEX ix_zanzibar_tuple_log_store_id_id ON public.zanzibar_tuple_log USING btree (store_id, id);
ALTER TABLE ONLY public.zanzibar_edge
    ADD CONSTRAINT zanzibar_edge_object_id_fkey FOREIGN KEY (object_id) REFERENCES public.zanzibar_node(id);
ALTER TABLE ONLY public.zanzibar_edge
    ADD CONSTRAINT zanzibar_edge_store_id_fkey FOREIGN KEY (store_id) REFERENCES public.zanzibar_store(id);
ALTER TABLE ONLY public.zanzibar_edge
    ADD CONSTRAINT zanzibar_edge_subject_id_fkey FOREIGN KEY (subject_id) REFERENCES public.zanzibar_node(id);
ALTER TABLE ONLY public.zanzibar_node
    ADD CONSTRAINT zanzibar_node_store_id_fkey FOREIGN KEY (store_id) REFERENCES public.zanzibar_store(id);
ALTER TABLE ONLY public.zanzibar_residue
    ADD CONSTRAINT zanzibar_residue_object_node_id_fkey FOREIGN KEY (object_node_id) REFERENCES public.zanzibar_node(id);
