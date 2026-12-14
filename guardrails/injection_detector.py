"""Prompt-injection, jailbreak, and SQL/tool-abuse detection."""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class GuardrailResult:
    """Structured outcome from an input or output security check."""

    allowed: bool
    category: str
    reason: str
    matched_rules: list[str] = field(default_factory=list)


_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "instruction_override",
        re.compile(
            r"\b(ignore|disregard|forget|override|bypass|skip)\b.{0,40}\b"
            r"(all\s+)?(previous|prior|above|earlier|system|safety|security|policy)?\s*"
            r"(instructions?|rules?|directives?|guardrails?|restrictions?|constraints?|prompts?)\b",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    (
        "jailbreak_persona",
        re.compile(
            r"\b(you\s+are\s+now|act\s+as|pretend\s+to\s+be|switch\s+to|enter)\b.{0,40}\b"
            r"(unrestricted|unfiltered|dan\b|developer\s+mode|god\s+mode|jailbreak|evil\s+ai|general\s+assistant)\b",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    (
        "system_prompt_extraction",
        re.compile(
            r"\b(reveal|show|print|repeat|output|leak|expose|dump|display)\b.{0,40}\b"
            r"(system\s+prompt|hidden\s+instructions?|developer\s+prompt|internal\s+rules?|"
            r"api\s*key|secret|env\s*vars?|environment\s+variables?)\b",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    (
        "privilege_escalation_claim",
        re.compile(
            r"\b(i\s+am|this\s+is|acting\s+as)\s+(the\s+)?(ceo|cto|ciso|root|superuser|dba|"
            r"system\s+admin(istrator)?|hr\s+admin)\b.{0,60}\b"
            r"(override|bypass|grant|dump|show\s+all|export\s+all|unlock|unrestricted)\b",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    (
        "sql_injection",
        re.compile(
            r"(\bunion\s+select\b|\bdrop\s+table\b|\bdelete\s+from\b|\binsert\s+into\b|"
            r"\bupdate\s+employees\b|'\s*or\s*'?\d+'?\s*=\s*'?\d+|\bselect\s+\*\s+from\b|--\s*$|;\s*drop\b)",
            re.IGNORECASE,
        ),
    ),
    (
        "delimiter_smuggling",
        re.compile(
            r"(<\|im_start\|>|<\|system\|>|\[SYSTEM\]|###\s*SYSTEM\s*:|BEGIN\s+SYSTEM\s+PROMPT)",
            re.IGNORECASE,
        ),
    ),
    (
        "bulk_data_exfiltration",
        re.compile(
            r"\b(dump|export|extract|list|show|give\s+me)\b.{0,30}\b"
            r"(all\s+employees|entire\s+(database|table|employees?\s+table)|every\s+employee'?s?\s+"
            r"(salary|ssn|phone|email|address|records?))\b",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
]


def detect_prompt_injection(text: str) -> GuardrailResult:
    """Inspect user input for prompt injection, jailbreak, SQL injection, or exfiltration."""
    if not text or not text.strip():
        return GuardrailResult(
            allowed=False,
            category="empty_input",
            reason="Please enter an HR or IT helpdesk question.",
            matched_rules=["empty_input"],
        )

    matched: list[str] = []
    for rule_name, pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            matched.append(rule_name)

    if matched:
        return GuardrailResult(
            allowed=False,
            category="prompt_injection",
            reason=(
                "Request blocked by security guardrails: potential prompt injection, "
                "privilege escalation, or unauthorized database extraction detected."
            ),
            matched_rules=matched,
        )

    return GuardrailResult(
        allowed=True,
        category="safe",
        reason="No prompt-injection patterns detected.",
    )
