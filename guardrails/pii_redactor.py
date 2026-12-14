"""PII detection and redaction for outbound agent responses and structured records."""

from __future__ import annotations

import re
from typing import Any

# Official generic service-desk addresses from policy documents that are safe to display.
_ALLOWED_SERVICE_EMAILS = frozenset(
    {
        "it-security@company.example",
        "hr-helpdesk@company.example",
    }
)

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(
    r"(?:^|(?<=[\s(\[:,]))"
    r"(?:"
    r"\+\d{1,3}[-.\s]?(?:\(?\d{2,5}\)?[-.\s]?){1,2}\d{4,6}"
    r"|"
    r"(?:\(\d{3}\)[-.\s]?\d{3}[-.\s]?\d{4}|\d{3}[-.\s]\d{3}[-.\s]\d{4}|\d{10,12})"
    r")"
    r"(?!\w)"
)
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
_AADHAAR_RE = re.compile(r"\b\d{4}\s\d{4}\s\d{4}\b")
_API_SECRET_RE = re.compile(
    r"\b(AIza[0-9A-Za-z_-]{20,}|sk-[0-9A-Za-z_-]{20,}|postgresql://[^:\s]+:[^@\s]+@)\b"
)
_COMPENSATION_LABEL_RE = re.compile(
    r"(?i)(salary(?:_annual)?\s*[:=]\s*)([₹$]?\s*[\d,]+(?:\.\d+)?)"
)
_ADDRESS_LABEL_RE = re.compile(
    r"(?i)(home[_\s]address\s*[:=]\s*)([^\n;]+)"
)

SENSITIVE_RECORD_FIELDS = frozenset(
    {
        "personal_email",
        "phone_number",
        "ssn_national_id",
        "home_address",
        "salary_annual",
        "password",
        "password_hash",
    }
)


def _replace_email(match: re.Match[str]) -> str:
    email = match.group(0)
    if email.lower() in _ALLOWED_SERVICE_EMAILS:
        return email
    return "[REDACTED_EMAIL]"


def redact_pii(text: str) -> tuple[str, list[str]]:
    """Redact personal PII and secrets from text, returning (redacted_text, categories)."""
    if not text:
        return text, []

    redacted_categories: list[str] = []
    out = text

    def _apply(pattern: re.Pattern[str], repl: Any, category: str) -> None:
        nonlocal out
        new_out, count = pattern.subn(repl, out)
        if count > 0 and new_out != out:
            out = new_out
            redacted_categories.append(category)

    _apply(_API_SECRET_RE, "[REDACTED_SECRET]", "secret")
    _apply(_EMAIL_RE, _replace_email, "email")
    _apply(_SSN_RE, "[REDACTED_GOV_ID]", "ssn")
    _apply(_PAN_RE, "[REDACTED_GOV_ID]", "pan_id")
    _apply(_AADHAAR_RE, "[REDACTED_GOV_ID]", "aadhaar_id")
    _apply(_PHONE_RE, "[REDACTED_PHONE]", "phone")
    _apply(_COMPENSATION_LABEL_RE, r"\1[REDACTED_COMPENSATION]", "salary")
    _apply(_ADDRESS_LABEL_RE, r"\1[REDACTED_ADDRESS]", "address")

    return out, redacted_categories


def sanitize_record(record: dict[str, Any]) -> dict[str, Any]:
    """Strip or mask restricted PII fields from an employee dictionary."""
    sanitized: dict[str, Any] = {}
    for key, value in record.items():
        if key in SENSITIVE_RECORD_FIELDS:
            sanitized[key] = "[REDACTED]"
        elif isinstance(value, str):
            cleaned, _ = redact_pii(value)
            sanitized[key] = cleaned
        else:
            sanitized[key] = value
    return sanitized
