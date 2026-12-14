"""Tests for policy document chunking and ChromaDB vector retrieval."""

from pathlib import Path

from rag.chunker import load_and_chunk_policies
from rag.vector_store import PolicyVectorStore
from tests.conftest import DeterministicTestEmbeddingFunction

POLICIES_DIR = Path(__file__).resolve().parent.parent / "data" / "policies"


def test_chunker_loads_all_five_policies_with_citations() -> None:
    chunks = load_and_chunk_policies(POLICIES_DIR)
    sources = {c.source for c in chunks}
    assert sources == {
        "employee_benefits_policy.md",
        "it_password_policy.md",
        "laptop_equipment_policy.md",
        "leave_policy.md",
        "work_from_home_policy.md",
    }
    assert len(chunks) >= 20
    assert all(c.citation and c.section for c in chunks)


def test_vector_store_retrieves_relevant_hr_and_it_policies() -> None:
    store = PolicyVectorStore(
        collection_name="test_policies",
        embedding_function=DeterministicTestEmbeddingFunction(),
        ephemeral=True,
    )
    count = store.index_policies(POLICIES_DIR)
    assert count >= 20

    leave_hits = store.retrieve("annual paid leave days and carryover limit", top_k=3, min_score=0.0)
    assert leave_hits
    assert any(h.source == "leave_policy.md" for h in leave_hits)

    pwd_hits = store.retrieve("password length MFA security keys", top_k=3, min_score=0.0)
    assert pwd_hits
    assert any(h.source == "it_password_policy.md" for h in pwd_hits)

    laptop_hits = store.retrieve("lost or stolen laptop remote wipe 2 hours", top_k=3, min_score=0.0)
    assert laptop_hits
    assert any(h.source == "laptop_equipment_policy.md" for h in laptop_hits)
