"""Markdown policy loader and section-aware chunker with citation metadata."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class PolicyChunk:
    """A single policy section chunk with structured citation metadata."""

    chunk_id: str
    source: str
    policy_title: str
    section: str
    category: str
    citation: str
    text: str


_H1_RE = re.compile(r"^#\s+(.+)$", re.MULTILINE)
_H2_SPLIT_RE = re.compile(r"(?m)^##\s+")


def _infer_category(filename: str, content: str) -> str:
    lower_name = filename.lower()
    if "it_" in lower_name or "laptop" in lower_name or "password" in lower_name or "IT-POL" in content:
        return "IT"
    return "HR"


def _split_long_section(body: str, max_chars: int = 900, overlap: int = 120) -> list[str]:
    if len(body) <= max_chars:
        return [body]

    chunks: list[str] = []
    start = 0
    while start < len(body):
        end = min(len(body), start + max_chars)
        if end < len(body):
            newline_pos = body.rfind("\n", start + max_chars // 2, end)
            if newline_pos != -1:
                end = newline_pos
        chunks.append(body[start:end].strip())
        if end >= len(body):
            break
        start = max(start + 1, end - overlap)
    return [c for c in chunks if c]


def load_and_chunk_policies(policies_dir: str | Path) -> list[PolicyChunk]:
    """Read all markdown/text policy files in ``policies_dir`` and chunk by section."""
    base_dir = Path(policies_dir)
    if not base_dir.exists():
        raise FileNotFoundError(f"Policy directory not found: {base_dir}")

    policy_files = sorted(
        p for p in base_dir.iterdir() if p.is_file() and p.suffix.lower() in {".md", ".txt"}
    )
    all_chunks: list[PolicyChunk] = []

    for path in policy_files:
        raw_text = path.read_text(encoding="utf-8").strip()
        if not raw_text:
            continue

        h1_match = _H1_RE.search(raw_text)
        policy_title = h1_match.group(1).strip() if h1_match else path.stem.replace("_", " ").title()
        category = _infer_category(path.name, raw_text)

        parts = _H2_SPLIT_RE.split(raw_text)
        # parts[0] is document header before first ##; parts[1:] are "## Section\nBody"
        sections: list[tuple[str, str]] = []
        if len(parts) == 1:
            sections.append(("Overview", raw_text))
        else:
            for part in parts[1:]:
                lines = part.strip().splitlines()
                if not lines:
                    continue
                section_title = lines[0].strip()
                section_body = "\n".join(lines[1:]).strip()
                if section_body:
                    sections.append((section_title, section_body))

        for sec_idx, (section_title, section_body) in enumerate(sections, start=1):
            sub_chunks = _split_long_section(section_body)
            for sub_idx, sub_body in enumerate(sub_chunks, start=1):
                suffix = f"_part{sub_idx}" if len(sub_chunks) > 1 else ""
                chunk_id = f"{path.name}::sec_{sec_idx}{suffix}"
                citation = f"{path.name} — {section_title}"
                contextualized_text = (
                    f"Policy: {policy_title}\n"
                    f"Category: {category}\n"
                    f"Section: {section_title}\n"
                    f"{sub_body}"
                )
                all_chunks.append(
                    PolicyChunk(
                        chunk_id=chunk_id,
                        source=path.name,
                        policy_title=policy_title,
                        section=section_title,
                        category=category,
                        citation=citation,
                        text=contextualized_text,
                    )
                )

    return all_chunks
