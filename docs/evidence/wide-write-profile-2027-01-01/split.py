"""split.py <py-spy raw>: every sample goes to ONE group, by the first frame from the inside that names one."""
import collections, re, sys
G = [('pack/unpack: object-side bit strings (zlib)', r'^(encode_bits|decode_bits) '),
     ('pack/unpack: subject-side roaring sets', r'^(_encode_set|_decode_set|encode_in|decode_in|_parts_of_in|members_in|direct_count_in) '),
     ('SQLite itself (execute, fetch)', r'do_execute|do_executemany|fetchall|fetchmany|fetchone|do_commit'),
     ('SQLAlchemy / node objects', r'sqlalchemy|sqlmodel|pydantic'),
     ('put changed pairs into sets, one at a time', r'^(InRow\.put|put|_set_planes|InRow\.get|PairSets\._apply_\w+|PairSets\.apply|_apply_\w+|apply|PairSets\.\S+|SetWrites\.\S+|send_new\S*|send_stored|bits_of|_u16|_from_u16) .*pair'),
     ('a Python object per pair: make, look up, change', r'^(Pair\.__init__|Overlay\.(_add|_get|_set|read_block|change_block|_insert_edges|_send_edges|pair|into|out|holding|require|from_among|to_among|paths_\w+|direct|read_into|read_out|_reading|room|breathe|one_change|_done|_tearing)|ReachabilityIndex\._change\S*|ReachabilityIndex\._add\S*|persisted_id|ReachabilityIndex\.\S+|WildcardIndex\._write_people\S*) '),
     ('node upkeep (reference counts, lookup of nodes)', r'^(Overlay\.(set_node|_select_nodes|load_nodes|node|find|know|create|kill|_keep|gone|_entity_changed|_name_entities|_send_nodes)|rows_by_\w+) '),
     ('pass changes on to the next rule', r'^(Overlay\.(_feed|hear|_chunks|_named)|Unheard\.\S+|DeltaProcessor\._(keys_heard|map_deltas\S*)) |unheard\.py'),
     ('work out the rules (and / or / but not)', r'^(_Piece\.\S+|_Context\.\S+|_Change\.\S+|_set_fn\S*|_wanted|_Group\.\S+|DeltaProcessor\._decide\S*) |memberset|setops'),
     ('cascade: gather operands, write results', r'blocks\.py|processor\.py|wildcard\.py')]
C, T, other = collections.Counter(), 0, collections.Counter()
for line in open(sys.argv[1]):
    st, n = line.rsplit(' ', 1); n = int(n); T += n
    for f in reversed(st.split(';')):
        g = next((name for name, p in G if re.search(p, f)), None)
        if g: C[g] += n; break
    else:
        C['other'] += n; other[st.split(';')[-1][:80]] += n
for k, v in C.most_common(): print(f'{v/T*100:5.1f}%  {k}')
print(other.most_common(4))
