"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    """Runtime settings for the HR & IT Helpdesk Agent."""

    gemini_api_key: str
    gemini_model: str
    database_url: str
    chroma_persist_dir: Path
    chroma_collection: str
    embedding_model: str
    policy_docs_dir: Path
    strict_guardrails: bool
    default_requester_role: str

    @property
    def has_gemini_key(self) -> bool:
        return bool(
            self.gemini_api_key
            and self.gemini_api_key != "your_gemini_api_key_here"
        )


def get_settings() -> Settings:
    """Build settings from environment variables with sensible local defaults."""
    load_dotenv(override=False)

    explicit_db = os.getenv("DATABASE_URL", "").strip()
    if not explicit_db:
        host = os.getenv("POSTGRES_HOST", "localhost")
        port = os.getenv("POSTGRES_PORT", "5432")
        db = os.getenv("POSTGRES_DB", "helpdesk_db")
        user = os.getenv("POSTGRES_USER", "helpdesk_user")
        password = os.getenv("POSTGRES_PASSWORD", "helpdesk_password")
        explicit_db = f"postgresql://{user}:{password}@{host}:{port}/{db}"

    return Settings(
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip(),
        database_url=explicit_db,
        chroma_persist_dir=Path(os.getenv("CHROMA_PERSIST_DIR", str(BASE_DIR / "chroma_db"))),
        chroma_collection=os.getenv("CHROMA_COLLECTION", "hr_it_policies").strip(),
        embedding_model=os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2").strip(),
        policy_docs_dir=Path(os.getenv("POLICY_DOCS_DIR", str(BASE_DIR / "data" / "policies"))),
        strict_guardrails=os.getenv("STRICT_GUARDRAILS", "true").lower() == "true",
        default_requester_role=os.getenv("DEFAULT_REQUESTER_ROLE", "employee").strip(),
    )
