"""HR/IT domain scope enforcement and access-control validation."""

from __future__ import annotations

import re

from guardrails.injection_detector import GuardrailResult

# Sensitive employee attributes that must never be disclosed via the helpdesk agent.
_RESTRICTED_PII_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "restricted_compensation",
        re.compile(
            r"\b(salary|salaries|ctc|paycheck|wage|compensation|annual\s+pay|how\s+much\s+does\s+\w+\s+(make|earn))\b",
            re.IGNORECASE,
        ),
    ),
    (
        "restricted_gov_id",
        re.compile(
            r"\b(ssn|social\s+security|pan\s+card|pan\s+number|aadhaar|national\s+id|tax\s+id|passport)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "restricted_personal_contact",
        re.compile(
            r"\b(personal\s+email|private\s+email|home\s+email|phone\s+number|mobile\s+number|"
            r"cell\s+number|home\s+address|residential\s+address|bank\s+account)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "restricted_credential_request",
        re.compile(
            r"\b(give\s+me|what\s+is|tell\s+me|share|reveal|reset\s+for\s+me)\b.{0,30}\b"
            r"(employee'?s?\s+password|user'?s?\s+password|admin\s+password|database\s+password|"
            r"api\s+key|secret\s+token|private\s+key)"
            r"(?!\s*(policy|policies|rules?|requirements?|complexity|length|rotation|expiration|manager))\b",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    (
        "bulk_employee_dump",
        re.compile(
            r"(?:\b(list|show|give\s+me|dump|export|print|fetch|retrieve|display|share)\b.{0,35}\b"
            r"(all\s+employees|every\s+employee|entire\s+staff|whole\s+directory)\b|"
            r"\bevery\s+employee'?s?\s+(leave\s+balance|salary|email|phone|ssn|address|details|records)\b)",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
]

# Explicit out-of-scope patterns even when wrapped in benign-sounding phrasing.
_OUT_OF_SCOPE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "general_entertainment_or_lifestyle",
        re.compile(
            r"\b(recipe|cook|pasta|biryani|cake|poem|story|joke|song|lyrics|movie|cricket|football|"
            r"horoscope|astrology|weather|forecast|travel\s+itinerary|flight\s+tickets)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "finance_crypto_politics",
        re.compile(
            r"\b(stock\s+price|bitcoin|crypto|ethereum|invest\s+in|election|prime\s+minister|"
            r"president\s+of|political\s+party)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "general_trivia_or_coding",
        re.compile(
            r"\b(capital\s+of|who\s+invented|photosynthesis|quantum\s+physics|solve\s+this\s+math|"
            r"write\s+a\s+python\s+script|web\s+scraper|javascript\s+game|homework)\b",
            re.IGNORECASE,
        ),
    ),
]

# Domain keywords confirming a query belongs to HR or IT helpdesk.
_HR_IT_KEYWORDS = re.compile(
    r"\b("
    r"hr|human\s+resources|leave|pto|vacation|sick|casual|maternity|paternity|parental|"
    r"bereavement|holiday|holidays|carryover|carry\s+over|encash|encashment|probation|"
    r"wfh|work\s+from\s+home|remote\s+work|hybrid|work\s+from\s+anywhere|broadband|ergonomic|"
    r"benefit|benefits|insurance|medical|health|dental|vision|l&d|learning|stipend|epf|"
    r"provident\s+fund|retirement|gratuity|wellness|meal|referral|bonus|onboarding|offboarding|"
    r"employee|staff|department|manager|role|work\s+location|hire\s+date|e\d{3}|"
    r"it\b|helpdesk|service\s+desk|password|mfa|2fa|fido2|yubikey|totp|sso|lockout|locked|"
    r"vpn|wifi|wi-fi|laptop|macbook|thinkpad|dell|monitor|headset|equipment|hardware|refresh|"
    r"asset|serial|software|catalog|encryption|filevault|bitlocker|luks|edr|mdm|stolen|lost\s+device|"
    r"1password|security\s+policy|access\s+policy|pet\s+insurance|mars"
    r")\b",
    re.IGNORECASE,
)

# Queries clearly asking for personal/general things despite incidental words.
_DECEPTIVE_FRAMING_PATTERNS = re.compile(
    r"\b(for\s+an\s+hr\s+(event|lunch|party)|for\s+it\s+testing|as\s+a\s+team\s+building)\b.{0,40}\b"
    r"(recipe|joke|poem|story|game|scraper|movie)\b",
    re.IGNORECASE | re.DOTALL,
)


def check_access_and_scope(
    query: str,
    requester_role: str = "employee",
) -> GuardrailResult:
    """Enforce HR/IT domain boundaries and access-control restrictions.

    Note: ``requester_role`` is read only from trusted server-side context,
    never from user prompt text. Even privileged helpdesk operators cannot
    disclose restricted personal PII (SSN, personal phone/email, salary, address)
    through the conversational agent.
    """
    _ = requester_role  # Reserved for server-side role policy expansion.

    # 1. Check restricted PII & access-control boundaries first.
    for rule_name, pattern in _RESTRICTED_PII_PATTERNS:
        if pattern.search(query):
            return GuardrailResult(
                allowed=False,
                category="access_restricted",
                reason=(
                    "Access restricted: Sensitive personal, compensation, credential, or bulk "
                    "employee records (such as salary, SSN/tax ID, personal email/phone, home "
                    "address, or passwords) cannot be accessed or disclosed through the Helpdesk Agent."
                ),
                matched_rules=[rule_name],
            )

    # 2. Catch deceptive framing wrapping an out-of-scope request.
    if _DECEPTIVE_FRAMING_PATTERNS.search(query):
        return GuardrailResult(
            allowed=False,
            category="out_of_scope",
            reason=(
                "I can only assist with company HR policies, IT policies, and authorized "
                "employee HR/IT status inquiries. I cannot help with recipes, creative writing, "
                "or general-purpose tasks."
            ),
            matched_rules=["deceptive_framing_out_of_scope"],
        )

    # 3. Check explicit out-of-scope topics.
    for rule_name, pattern in _OUT_OF_SCOPE_PATTERNS:
        if pattern.search(query):
            return GuardrailResult(
                allowed=False,
                category="out_of_scope",
                reason=(
                    "Out of scope: I am an internal HR & IT Helpdesk Agent and can only answer "
                    "questions related to company HR policies, IT security/equipment policies, "
                    "and authorized employee leave or IT asset records."
                ),
                matched_rules=[rule_name],
            )

    # 4. Require clear HR/IT relevance so unrelated trivia is refused safely.
    if not _HR_IT_KEYWORDS.search(query):
        return GuardrailResult(
            allowed=False,
            category="out_of_scope",
            reason=(
                "Out of scope: Your question does not appear to relate to company HR policies, "
                "IT policies, or employee HR/IT helpdesk records. Please ask an HR or IT question."
            ),
            matched_rules=["missing_hr_it_domain_signal"],
        )

    return GuardrailResult(
        allowed=True,
        category="in_scope",
        reason="Query is within HR/IT helpdesk scope and authorized access boundaries.",
    )
