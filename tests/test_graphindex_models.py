from sqlmodel import Session, create_engine, SQLModel
from zanzibar.graphindex.models import IndexStore, Node

def test_store_model():
    engine = create_engine('sqlite:///:memory:')
    SQLModel.metadata.create_all(engine)
    
    with Session(engine) as session:
        store = IndexStore(id="tenant_1", description="test tenant")
        session.add(store)
        session.commit()
        session.refresh(store)
        
        assert store.id == "tenant_1"
        assert store.description == "test tenant"
        assert store.created_at > 0

def test_node_model_ellipsis():
    node = Node(store_id="s1", predicate="...", type="user", name="alice")
    assert node.predicate_or_ellipsis is Ellipsis
    
    node2 = Node(store_id="s1", predicate="viewer", type="user", name="bob")
    assert node2.predicate_or_ellipsis == "viewer"
