"""CLI script to ingest HR & IT policy documents into ChromaDB."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from dotenv import load_dotenv

from rag.vector_store import PolicyVectorStore


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Ingest HR & IT policy documents into ChromaDB.")
    parser.add_argument(
        "--policies-dir",
        default=os.getenv("POLICY_DOCS_DIR", "./data/policies"),
        help="Path to policy markdown directory.",
    )
    parser.add_argument(
        "--persist-dir",
        default=os.getenv("CHROMA_PERSIST_DIR", "./chroma_db"),
        help="ChromaDB persistence directory.",
    )
    parser.add_argument(
        "--collection",
        default=os.getenv("CHROMA_COLLECTION", "hr_it_policies"),
        help="ChromaDB collection name.",
    )
    parser.add_argument(
        "--model",
        default=os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2"),
        help="SentenceTransformers embedding model name.",
    )
    parser.add_argument(
        "--rebuild",
        action="store_true",
        help="Delete and rebuild existing vector collection.",
    )
    args = parser.parse_args()

    store = PolicyVectorStore(
        persist_dir=Path(args.persist_dir),
        collection_name=args.collection,
        embedding_model=args.model,
    )
    count = store.index_policies(args.policies_dir, force_rebuild=args.rebuild)
    print(f"Indexed {count} policy chunks into '{args.collection}' at {args.persist_dir}.")


if __name__ == "__main__":
    main()
