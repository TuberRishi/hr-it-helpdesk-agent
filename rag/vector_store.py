"""ChromaDB + SentenceTransformers vector store for HR & IT policy retrieval."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Avoid slow/failing TensorFlow imports inside transformers when using PyTorch embeddings.
os.environ.setdefault("USE_TF", "0")
os.environ.setdefault("TRANSFORMERS_NO_TF", "1")
os.environ.setdefault("USE_TORCH", "1")

import chromadb
from chromadb.api.types import Documents, EmbeddingFunction, Embeddings

from rag.chunker import PolicyChunk, load_and_chunk_policies

_MODEL_CACHE: dict[str, Any] = {}


@dataclass(frozen=True)
class RetrievedChunk:
    """A retrieved policy chunk with similarity score and source citation."""

    chunk_id: str
    source: str
    policy_title: str
    section: str
    category: str
    citation: str
    text: str
    score: float


class LocalSentenceTransformerEF(EmbeddingFunction[Documents]):
    """ChromaDB-compatible embedding function backed by SentenceTransformers."""

    def __init__(self, model_name: str = "all-MiniLM-L6-v2") -> None:
        self.model_name = model_name

    @staticmethod
    def name() -> str:
        return "local-sentence-transformer"

    def get_config(self) -> dict[str, Any]:
        return {"model_name": self.model_name}

    @classmethod
    def build_from_config(cls, config: dict[str, Any]) -> "LocalSentenceTransformerEF":
        return cls(model_name=config.get("model_name", "all-MiniLM-L6-v2"))

    def _get_model(self) -> Any:
        if self.model_name not in _MODEL_CACHE:
            from sentence_transformers import SentenceTransformer

            _MODEL_CACHE[self.model_name] = SentenceTransformer(self.model_name)
        return _MODEL_CACHE[self.model_name]

    def __call__(self, input: Documents) -> Embeddings:  # noqa: A002
        model = self._get_model()
        vectors = model.encode(list(input), normalize_embeddings=True)
        return [vec.tolist() for vec in vectors]


class PolicyVectorStore:
    """Manages ingestion and semantic retrieval of policy chunks in ChromaDB."""

    def __init__(
        self,
        persist_dir: str | Path | None = "./chroma_db",
        collection_name: str = "hr_it_policies",
        embedding_model: str = "all-MiniLM-L6-v2",
        embedding_function: EmbeddingFunction[Documents] | None = None,
        ephemeral: bool = False,
    ) -> None:
        self.collection_name = collection_name
        self.embedding_function = embedding_function or LocalSentenceTransformerEF(embedding_model)

        if ephemeral or persist_dir is None:
            self.client = chromadb.EphemeralClient()
        else:
            Path(persist_dir).mkdir(parents=True, exist_ok=True)
            self.client = chromadb.PersistentClient(path=str(persist_dir))

        self.collection = self.client.get_or_create_collection(
            name=self.collection_name,
            embedding_function=self.embedding_function,
            metadata={"hnsw:space": "cosine"},
        )

    def count(self) -> int:
        return self.collection.count()

    def index_policies(self, policies_dir: str | Path, force_rebuild: bool = False) -> int:
        """Index policy documents into ChromaDB if empty or ``force_rebuild`` is True."""
        if force_rebuild and self.collection.count() > 0:
            self.client.delete_collection(name=self.collection_name)
            self.collection = self.client.get_or_create_collection(
                name=self.collection_name,
                embedding_function=self.embedding_function,
                metadata={"hnsw:space": "cosine"},
            )

        if self.collection.count() > 0 and not force_rebuild:
            return self.collection.count()

        chunks: list[PolicyChunk] = load_and_chunk_policies(policies_dir)
        if not chunks:
            return 0

        self.collection.upsert(
            ids=[c.chunk_id for c in chunks],
            documents=[c.text for c in chunks],
            metadatas=[
                {
                    "source": c.source,
                    "policy_title": c.policy_title,
                    "section": c.section,
                    "category": c.category,
                    "citation": c.citation,
                }
                for c in chunks
            ],
        )
        return len(chunks)

    def retrieve(
        self,
        query: str,
        top_k: int = 4,
        category: str | None = None,
        min_score: float = 0.20,
    ) -> list[RetrievedChunk]:
        """Search policy chunks with vector similarity + lightweight lexical re-ranking."""
        total = self.collection.count()
        if total == 0:
            return []

        where_filter: dict[str, Any] | None = {"category": category} if category else None
        candidate_k = min(max(top_k * 2, 8), total)
        results = self.collection.query(
            query_texts=[query],
            n_results=candidate_k,
            where=where_filter,
            include=["documents", "metadatas", "distances"],
        )

        ids = results.get("ids", [[]])[0]
        docs = results.get("documents", [[]])[0]
        metas = results.get("metadatas", [[]])[0]
        distances = results.get("distances", [[]])[0]

        stopwords = {
            "what", "when", "where", "which", "does", "company", "policy", "policies",
            "the", "and", "for", "are", "how", "many", "much", "can", "from", "with",
            "employees", "employee", "get", "their", "should", "they", "this", "that",
        }
        q_terms = [
            t for t in re.findall(r"[a-z0-9]+", query.lower())
            if len(t) >= 3 and t not in stopwords
        ]

        hits: list[RetrievedChunk] = []
        for chunk_id, doc, meta, dist in zip(ids, docs, metas, distances):
            # Cosine distance in [0, 2] -> similarity = 1 - distance
            semantic_score = max(0.0, 1.0 - float(dist))
            doc_lower = doc.lower()
            if q_terms:
                matched = sum(
                    1 for t in q_terms
                    if t in doc_lower or (len(t) >= 5 and t[:4] in doc_lower)
                )
                lexical_score = matched / len(q_terms)
            else:
                lexical_score = 0.0

            blended = round(0.75 * semantic_score + 0.25 * lexical_score, 4)
            if blended < min_score:
                continue
            hits.append(
                RetrievedChunk(
                    chunk_id=chunk_id,
                    source=str(meta.get("source", "")),
                    policy_title=str(meta.get("policy_title", "")),
                    section=str(meta.get("section", "")),
                    category=str(meta.get("category", "")),
                    citation=str(meta.get("citation", "")),
                    text=doc,
                    score=blended,
                )
            )
        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:top_k]
