# escalation.py
#
# Data layer for the human-review queue, routing rules, ticket lifecycle, and
# lightweight knowledge-base health stats. Kept free of any Streamlit imports
# so both the end-user chat and the admin dashboard can share it.

import json
import re
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
from pathlib import Path

DATA_DIR = Path("data")
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
VECTOR_DIR = DATA_DIR / "vectorstore"

QUEUE_PATH = DATA_DIR / "human_review_queue.json"
FEEDBACK_PATH = DATA_DIR / "feedback.json"
ROUTING_RULES_PATH = Path("routing_rules.json")

CHUNKS_FILE = PROCESSED_DIR / "chunks.json"
VECTOR_MATRIX_FILE = VECTOR_DIR / "tfidf_matrix.pkl"
VECTORIZER_FILE = VECTOR_DIR / "vectorizer.pkl"


DEFAULT_ROUTING_RULES = {
    "background_check": "HR Background Check Coordinator",
    "payroll": "Payroll Office",
    "grant_funded": "Assigned Grant Analyst / AVP GRASP",
    "foundation_funded": "Foundation Office",
    "individual_decision": "NSME Dean's Office",
    "legal_or_policy_exception": "NSME Dean's Office",
    "default": "NSME Dean's Office",
}

VALID_TICKET_STATUSES = ("pending_review", "approved", "revised", "rejected")


# ---------------------------------------------------------------------------
# File setup
# ---------------------------------------------------------------------------

def setup_files():
    """Ensure required data directories and seed files exist."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    if not QUEUE_PATH.exists():
        QUEUE_PATH.write_text("[]", encoding="utf-8")

    if not ROUTING_RULES_PATH.exists():
        ROUTING_RULES_PATH.write_text(
            json.dumps(DEFAULT_ROUTING_RULES, indent=2), encoding="utf-8"
        )


# ---------------------------------------------------------------------------
# Review queue
# ---------------------------------------------------------------------------

def load_review_queue():
    setup_files()
    try:
        return json.loads(QUEUE_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []


def save_review_queue(queue):
    QUEUE_PATH.write_text(json.dumps(queue, indent=2), encoding="utf-8")


# ---------------------------------------------------------------------------
# Routing rules
# ---------------------------------------------------------------------------

def load_routing_rules():
    setup_files()
    try:
        rules = json.loads(ROUTING_RULES_PATH.read_text(encoding="utf-8"))
        return {**DEFAULT_ROUTING_RULES, **rules}
    except json.JSONDecodeError:
        return dict(DEFAULT_ROUTING_RULES)


def save_routing_rules(rules):
    ROUTING_RULES_PATH.write_text(json.dumps(rules, indent=2), encoding="utf-8")


def determine_assigned_office(question, risk_flags):
    """Route a ticket to an office using the classifier's risk flags first,
    then word-boundary keyword cues in the question text as a fallback."""
    q = (question or "").lower()
    flags = {str(f).lower() for f in (risk_flags or [])}
    rules = load_routing_rules()

    def rule(key):
        return rules.get(key, rules.get("default", "NSME Dean's Office"))

    def mentions(*words):
        # Word-boundary match avoids false hits like "pi" inside "expiration"
        # or "pay" inside "display".
        return any(re.search(rf"\b{re.escape(w)}\b", q) for w in words)

    if "background_check" in flags or mentions("background check", "background"):
        return rule("background_check")
    if mentions("payroll", "salary", "pay", "wage", "wages", "paycheck"):
        return rule("payroll")
    if mentions("grant", "grasp", "pi", "principal investigator"):
        return rule("grant_funded")
    if mentions("foundation"):
        return rule("foundation_funded")
    if {"legal_or_policy", "policy_exception"} & flags or mentions("exception", "legal"):
        return rule("legal_or_policy_exception")
    if (
        {"individual_decision", "pii"} & flags
        or mentions("student", "eligible", "eligibility", "start", "started")
    ):
        return rule("individual_decision")
    return rule("default")


# ---------------------------------------------------------------------------
# Ticket lifecycle
# ---------------------------------------------------------------------------

def _classification_to_dict(classification):
    if is_dataclass(classification):
        return asdict(classification)
    return dict(classification)


def _next_ticket_id(queue):
    """Derive the next ID from the highest existing number so deletions never
    cause a collision. Handles both 'TKT-0004' and legacy 'ticket-4' formats."""
    highest = 0
    for t in queue:
        match = re.search(r"(\d+)\s*$", str(t.get("ticket_id", "")))
        if match:
            highest = max(highest, int(match.group(1)))
    return f"TKT-{highest + 1:04d}"


def create_escalation(question, classification, retrieved_sources=None, submitted_by=None):
    queue = load_review_queue()
    cls = _classification_to_dict(classification)

    assigned_office = determine_assigned_office(
        question=question,
        risk_flags=cls.get("risk_flags", []),
    )

    ticket = {
        "ticket_id": _next_ticket_id(queue),
        "question": question,
        "classification": cls.get("label"),
        "reason": cls.get("reason"),
        "risk_flags": cls.get("risk_flags", []),
        "retrieved_sources": retrieved_sources or [],
        "status": "pending_review",
        "assigned_office": assigned_office,
        "assigned_reviewer": "PLACEHOLDER_APPROVED_STAFF_CONTACT",
        "reviewer_response": "",
        "reviewed_by": "",
        "submitted_by": submitted_by or "anonymous",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "resolved_at": "",
    }

    queue.append(ticket)
    save_review_queue(queue)
    return ticket


def update_ticket(ticket_id, *, status, reviewer_name, reviewer_response):
    """Update one ticket in place. Returns the full queue."""
    if status not in VALID_TICKET_STATUSES:
        raise ValueError(f"Invalid status: {status}")

    queue = load_review_queue()
    for ticket in queue:
        if ticket.get("ticket_id") == ticket_id:
            ticket["status"] = status
            ticket["reviewer_response"] = reviewer_response
            ticket["reviewed_by"] = reviewer_name
            ticket["resolved_at"] = datetime.now(timezone.utc).isoformat()
            break
    save_review_queue(queue)
    return queue


# ---------------------------------------------------------------------------
# Answer feedback
# ---------------------------------------------------------------------------

def load_feedback():
    if not FEEDBACK_PATH.exists():
        return []
    try:
        return json.loads(FEEDBACK_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []


def save_feedback_entry(*, question, rating, answer_source=None, submitted_by=None):
    """Record a single thumbs up/down on an answer. rating in {'up','down'}."""
    if rating not in ("up", "down"):
        raise ValueError(f"Invalid rating: {rating}")

    entries = load_feedback()
    entries.append({
        "question": question,
        "rating": rating,
        "answer_source": answer_source or "unknown",
        "submitted_by": submitted_by or "anonymous",
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    FEEDBACK_PATH.write_text(json.dumps(entries, indent=2), encoding="utf-8")
    return entries


def feedback_metrics(entries=None):
    """Counts and a helpfulness rate for the feedback log."""
    items = entries if entries is not None else load_feedback()
    up = sum(1 for e in items if e.get("rating") == "up")
    down = sum(1 for e in items if e.get("rating") == "down")
    total = up + down
    return {
        "total": total,
        "up": up,
        "down": down,
        # Percentage of rated answers marked helpful; None when no ratings yet.
        "helpful_rate": round(100 * up / total) if total else None,
    }


def queue_metrics(queue=None):
    """Counts by status for the given queue (or the persisted one)."""
    q = queue if queue is not None else load_review_queue()
    counts = {
        "total": len(q),
        "pending_review": 0,
        "approved": 0,
        "revised": 0,
        "rejected": 0,
    }
    for t in q:
        status = t.get("status")
        if status in counts:
            counts[status] += 1
    counts["resolved"] = counts["approved"] + counts["revised"] + counts["rejected"]
    return counts


# ---------------------------------------------------------------------------
# Knowledge-base health
# ---------------------------------------------------------------------------

def knowledge_base_stats():
    """Describe the current state of the ingested knowledge base."""
    stats = {"built": False, "chunk_count": 0, "last_built": None, "documents": 0}

    if CHUNKS_FILE.exists() and VECTOR_MATRIX_FILE.exists():
        stats["built"] = True
        try:
            chunks = json.loads(CHUNKS_FILE.read_text(encoding="utf-8"))
            stats["chunk_count"] = len(chunks)
            stats["documents"] = len({c.get("document_name") for c in chunks})
        except Exception:  # noqa: BLE001
            pass
        try:
            ts = datetime.fromtimestamp(
                VECTOR_MATRIX_FILE.stat().st_mtime, tz=timezone.utc
            )
            stats["last_built"] = ts
        except Exception:  # noqa: BLE001
            pass

    return stats


def list_raw_documents():
    """Return raw document paths, newest first."""
    if not RAW_DIR.exists():
        return []
    return sorted(
        (p for p in RAW_DIR.iterdir() if p.is_file() and not p.name.startswith(".")),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
