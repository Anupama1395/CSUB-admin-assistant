# classifier.py
#
# Lightweight, rule-based intent classifier for the student hiring assistant.
#
# The classifier is intentionally conservative: when a question touches an
# individual employment decision, sensitive data, or a policy exception, it
# routes to human review rather than risking an unsupported answer.
#
# Public interface (relied on by ui/chat.py and escalation.py):
#   classify_question(question) -> Classification(label, reason, risk_flags)
#   needs_exact_data_validation(question) -> bool
#
# Valid labels: needs_human_review | outside_scope | ambiguous | potentially_covered

from dataclasses import dataclass, field


@dataclass
class Classification:
    label: str
    reason: str
    risk_flags: list = field(default_factory=list)


VALID_LABELS = (
    "needs_human_review",
    "outside_scope",
    "ambiguous",
    "potentially_covered",
)

# A question with this many words or fewer is treated as too vague to answer.
MAX_AMBIGUOUS_WORDS = 4


# ---------------------------------------------------------------------------
# Keyword groups
# ---------------------------------------------------------------------------

# Human-review triggers, grouped by the specific risk flag each one implies.
# The routing layer (escalation.determine_assigned_office) uses these flags to
# send tickets to the right office, so keep the flag names meaningful.
HUMAN_REVIEW_KEYWORDS = {
    "background_check": [
        "background check cleared",
        "background check clear",
    ],
    "pii": [
        "private",
        "ssn",
        "social security",
        "csub id",
        "student id",
    ],
    "legal_or_policy": [
        "payroll dispute",
        "legal",
        "disciplinary",
    ],
    "policy_exception": [
        "exception",
    ],
    "individual_decision": [
        "this student",
        "my student",
        "specific student",
        "can they start",
        "approve",
        "deny",
        "eligible",
        "eligibility",
    ],
}

OUTSIDE_SCOPE_KEYWORDS = [
    "parking",
    "housing",
    "financial aid",
    "admissions",
    "medical",
    "visa advice",
    "grades",
    "class registration",
    "dorm",
]

# Questions that hinge on precise values (numbers, dates, form fields) should be
# answered against structured/exact data, not paraphrased from prose.
EXACT_DATA_KEYWORDS = [
    "rate",
    "salary",
    "hour",
    "hours",
    "date",
    "deadline",
    "unit",
    "units",
    "eligibility",
    "eligible",
    "form field",
    "start date",
    "end date",
    "pay",
    "background check",
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _normalize(question) -> str:
    """Lowercase and collapse whitespace; tolerate None / non-string input."""
    if not isinstance(question, str):
        question = "" if question is None else str(question)
    return " ".join(question.lower().split())


def _matched_human_flags(text: str) -> list:
    """Return the risk flags whose keywords appear in the question."""
    flags = []
    for flag, keywords in HUMAN_REVIEW_KEYWORDS.items():
        if any(kw in text for kw in keywords):
            flags.append(flag)
    return flags


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def classify_question(question: str) -> Classification:
    """Classify a user question into one of the VALID_LABELS."""
    q = _normalize(question)

    if not q:
        return Classification(
            label="ambiguous",
            reason="Empty question; please ask something specific.",
            risk_flags=[],
        )

    human_flags = _matched_human_flags(q)
    if human_flags:
        return Classification(
            label="needs_human_review",
            reason="Question may require staff judgment or an individual employment decision.",
            # Specific flags first (for routing), then the generic sensitivity flag.
            risk_flags=[*human_flags, "sensitive_or_high_risk"],
        )

    if any(word in q for word in OUTSIDE_SCOPE_KEYWORDS):
        return Classification(
            label="outside_scope",
            reason="Question appears outside the current student hiring knowledge base.",
            risk_flags=[],
        )

    if len(q.split()) <= MAX_AMBIGUOUS_WORDS:
        return Classification(
            label="ambiguous",
            reason="Question needs clarification.",
            risk_flags=[],
        )

    return Classification(
        label="potentially_covered",
        reason="Question may be answerable from approved documents.",
        risk_flags=[],
    )


def needs_exact_data_validation(question: str) -> bool:
    """True when the question depends on precise values that must be verified."""
    q = _normalize(question)
    return any(word in q for word in EXACT_DATA_KEYWORDS)
