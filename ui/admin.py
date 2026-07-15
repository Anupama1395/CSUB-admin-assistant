# ui/admin.py
#
# Administrator dashboard. Sidebar navigation switches between:
#   overview | documents | review_queue | routing | architecture
#
# Uses the shared theme so the dashboard feels consistent with the chat.

import json
import subprocess
import sys
from datetime import datetime, timezone

import pandas as pd
import streamlit as st

from escalation import (
    DEFAULT_ROUTING_RULES,
    RAW_DIR,
    feedback_metrics,
    knowledge_base_stats,
    list_raw_documents,
    load_review_queue,
    load_routing_rules,
    queue_metrics,
    save_review_queue,
    save_routing_rules,
    update_ticket,
)
from llm import llm_status
from ui.auth import current_name, sign_out
from ui.theme import (
    COLORS,
    apply_theme,
    callout,
    citation_card,
    hero,
    kpi_card,
    plain_badge,
    section_header,
    sidebar_identity,
    status_badge,
)


NAV_ITEMS = [
    ("overview",     "Overview",      "📊"),
    ("documents",    "Documents",     "📁"),
    ("review_queue", "Review queue",  "🎫"),
    ("routing",      "Routing rules", "🧭"),
    ("architecture", "Architecture",  "🗺️"),
]


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------

def _fmt_bytes(n):
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


def _fmt_dt(value):
    if not value:
        return "—"
    if isinstance(value, datetime):
        return value.strftime("%b %d, %Y at %H:%M UTC")
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.strftime("%b %d, %Y at %H:%M UTC")
    except Exception:  # noqa: BLE001
        return str(value)


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------

def _render_sidebar():
    st.session_state.setdefault("admin_view", "overview")

    with st.sidebar:
        sidebar_identity(current_name(), "Administrator")

        st.markdown("### Dashboard")
        for key, label, icon in NAV_ITEMS:
            active = st.session_state["admin_view"] == key
            st.markdown(f'<div class="{"nav-active" if active else ""}">', unsafe_allow_html=True)
            if st.button(f"{icon}  {label}", key=f"nav_{key}", use_container_width=True):
                st.session_state["admin_view"] = key
                st.rerun()
            st.markdown("</div>", unsafe_allow_html=True)

        st.markdown("### System")
        stats = knowledge_base_stats()
        dot = "🟢" if stats["built"] else "🔴"
        label = "Knowledge base ready" if stats["built"] else "Knowledge base not built"
        st.markdown(
            f'<p style="color:#CBD5E1;font-size:0.85rem;margin:0 0 0.6rem 0;">{dot} {label}</p>',
            unsafe_allow_html=True,
        )
        if st.button("↩️  Sign out", key="sign_out_admin", use_container_width=True):
            sign_out()
            st.rerun()


# ---------------------------------------------------------------------------
# Overview
# ---------------------------------------------------------------------------

def _view_overview():
    hero(
        title=f"Welcome back, {current_name()}",
        subtitle="System health at a glance, plus quick access to the most common tasks.",
        eyebrow="Overview",
        icon="🛡️",
    )

    files = list_raw_documents()
    stats = knowledge_base_stats()
    queue = load_review_queue()
    m = queue_metrics(queue)
    fb = feedback_metrics()

    c1, c2, c3, c4, c5 = st.columns(5, gap="medium")
    with c1:
        kpi_card("Documents", len(files), "Files in the knowledge base", icon="📁", tone="primary")
    with c2:
        kpi_card("KB chunks", stats["chunk_count"] if stats["built"] else "—",
                 _fmt_dt(stats["last_built"]) if stats["built"] else "Rebuild required",
                 icon="🧠", tone="accent")
    with c3:
        kpi_card("Pending", m["pending_review"], "Tickets awaiting review", icon="⏳", tone="warning")
    with c4:
        kpi_card("Resolved", m["resolved"], "Tickets closed", icon="✅", tone="success")
    with c5:
        if fb["helpful_rate"] is None:
            kpi_card("Helpfulness", "—", "No ratings yet", icon="👍", tone="accent")
        else:
            helpful_tone = "success" if fb["helpful_rate"] >= 70 else (
                "warning" if fb["helpful_rate"] >= 40 else "danger")
            kpi_card("Helpfulness", f"{fb['helpful_rate']}%",
                     f"{fb['up']} up / {fb['down']} down", icon="👍", tone=helpful_tone)

    st.markdown("<div style='height:0.5rem;'></div>", unsafe_allow_html=True)

    chart_col, health_col = st.columns([1.4, 1], gap="large")

    with chart_col:
        section_header("Escalations by status")
        if m["total"] == 0:
            callout("No escalations yet", "Ticket volume will chart here as questions get routed to review.",
                    tone="success", icon="🎉")
        else:
            chart_df = pd.DataFrame(
                {
                    "Status": ["Pending", "Approved", "Revised", "Rejected"],
                    "Tickets": [m["pending_review"], m["approved"], m["revised"], m["rejected"]],
                }
            ).set_index("Status")
            st.bar_chart(chart_df, color=COLORS["primary"], height=260)

    with health_col:
        section_header("System health")
        kb_state = ("Operational", "success", "🟢") if stats["built"] else ("Action needed", "danger", "🔴")
        _health_row("Knowledge base", kb_state[2],
                    f"{stats['chunk_count']} chunks" if stats["built"] else "Not built", kb_state[1])
        _health_row("Documents", "📁", f"{len(files)} uploaded",
                    "success" if files else "warning")
        pending_tone = "warning" if m["pending_review"] else "success"
        _health_row("Review queue", "🎫", f"{m['pending_review']} pending", pending_tone)

        ls = llm_status()
        if ls["active"]:
            _health_row("Answer engine", "🤖", ls["model_label"], "success")
        elif ls["enabled"] and not ls["configured"]:
            _health_row("Answer engine", "🤖", "Enabled · no credentials", "warning")
        else:
            _health_row("Answer engine", "🤖", "Rule-based", "accent")

        _health_row("Storage", "💾", "Local prototype", "accent")

    left, right = st.columns([1.1, 1], gap="large")

    with left:
        section_header("Recent escalations", caption=f"{m['total']} total")
        recent = sorted(queue, key=lambda t: t.get("created_at", ""), reverse=True)[:4]
        if not recent:
            callout("Nothing to review", "New escalations from the assistant will appear here.",
                    tone="info", icon="📭")
        else:
            for t in recent:
                st.markdown(
                    f"""
                    <div class="ticket-card">
                        <div class="ticket-head">
                            <span class="ticket-id">🎫 {t.get('ticket_id')}</span>
                            {status_badge(t.get('status', 'pending_review'))}
                        </div>
                        <p class="ticket-question">{(t.get('question') or '')[:180]}</p>
                        <div class="ticket-meta">
                            <span>🏢 <strong>{t.get('assigned_office', '—')}</strong></span>
                            <span>🕒 {_fmt_dt(t.get('created_at'))}</span>
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            if st.button("Open review queue →", key="jump_queue", type="secondary"):
                st.session_state["admin_view"] = "review_queue"
                st.rerun()

    with right:
        section_header("Recent uploads", caption=f"{len(files)} total")
        if not files:
            callout("No documents", "Upload approved documents from the Documents tab to seed the KB.",
                    tone="info", icon="📤")
        else:
            for p in files[:4]:
                st.markdown(
                    f"""
                    <div class="citation-card">
                        <div class="citation-index">📄</div>
                        <div class="citation-body">
                            <p class="citation-title">{p.name}</p>
                            <div class="citation-meta">
                                <span>💾 {_fmt_bytes(p.stat().st_size)}</span>
                                <span>🕒 {datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc).strftime('%b %d, %Y')}</span>
                            </div>
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            if st.button("Manage documents →", key="jump_docs", type="secondary"):
                st.session_state["admin_view"] = "documents"
                st.rerun()


def _health_row(label, icon, value, tone):
    color = {
        "success": COLORS["success"], "warning": COLORS["warning"],
        "danger": COLORS["danger"], "accent": COLORS["accent"],
    }.get(tone, COLORS["muted"])
    st.markdown(
        f"""
        <div style="display:flex;align-items:center;justify-content:space-between;
                    padding:0.65rem 0.9rem;background:#fff;border:1px solid {COLORS['border']};
                    border-radius:12px;margin-bottom:0.5rem;">
            <span style="color:{COLORS['ink']};font-weight:600;font-size:0.9rem;">{icon}&nbsp; {label}</span>
            <span style="color:{color};font-weight:600;font-size:0.85rem;">{value}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------

def _rebuild_kb():
    with st.status("Rebuilding knowledge base...", expanded=True) as status:
        st.write("Parsing documents and recomputing the search index.")
        result = subprocess.run(
            [sys.executable, "ingest.py"], capture_output=True, text=True
        )
        if result.stdout:
            st.code(result.stdout)
        if result.stderr:
            st.code(result.stderr)
        if result.returncode == 0:
            status.update(label="Knowledge base rebuilt", state="complete")
            st.success("Rebuild finished. New content is searchable now.")
        else:
            status.update(label="Rebuild failed", state="error")


def _view_documents():
    hero(
        title="Document management",
        subtitle="Upload approved hiring documents and rebuild the searchable knowledge base.",
        eyebrow="Documents",
        icon="📁",
    )

    callout(
        "Prototype storage",
        "Files are saved locally under data/raw. In production this would upload to Amazon S3 and trigger AWS Lambda ingestion.",
        tone="warning",
    )

    section_header("Upload documents", caption="PDF, DOCX, TXT, MD, or XLSX")
    uploaded = st.file_uploader(
        "Drop files here or browse",
        type=["pdf", "docx", "txt", "md", "xlsx"],
        accept_multiple_files=True,
        label_visibility="collapsed",
    )
    if uploaded:
        RAW_DIR.mkdir(parents=True, exist_ok=True)
        names = []
        for f in uploaded:
            (RAW_DIR / f.name).write_bytes(f.getbuffer())
            names.append(f.name)
        st.success(f"Saved {len(names)} file(s): {', '.join(names)}")

    st.markdown("<div style='height:0.75rem;'></div>", unsafe_allow_html=True)

    action, status_c = st.columns([1, 2])
    with action:
        rebuild = st.button("🔄  Rebuild knowledge base", type="primary", use_container_width=True)
    with status_c:
        stats = knowledge_base_stats()
        if stats["built"]:
            st.markdown(
                f'<div style="padding-top:0.4rem;">{plain_badge("Ready", "success")}'
                f'<span style="color:#64748B;font-size:0.9rem;margin-left:0.5rem;">'
                f'{stats["chunk_count"]} chunks · built {_fmt_dt(stats["last_built"])}</span></div>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                f'<div style="padding-top:0.4rem;">{plain_badge("Not built", "danger")}'
                f'<span style="color:#64748B;font-size:0.9rem;margin-left:0.5rem;">'
                f"Rebuild required before end users can query.</span></div>",
                unsafe_allow_html=True,
            )
    if rebuild:
        _rebuild_kb()

    files = list_raw_documents()
    section_header("Current documents", caption=f"{len(files)} files")
    if not files:
        callout("No documents yet", "Upload files above to get started.", tone="info")
        return

    for p in files:
        row = st.columns([6, 2, 2, 1.2])
        row[0].markdown(f"**{p.name}**")
        row[1].markdown(f"<span style='color:#64748B;'>{_fmt_bytes(p.stat().st_size)}</span>", unsafe_allow_html=True)
        row[2].markdown(
            f"<span style='color:#64748B;'>{datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc).strftime('%b %d, %Y')}</span>",
            unsafe_allow_html=True,
        )
        if row[3].button("Delete", key=f"del_{p.name}"):
            try:
                p.unlink()
                st.success(f"Deleted {p.name}. Rebuild the KB to remove it from search.")
                st.rerun()
            except Exception as e:  # noqa: BLE001
                st.error(f"Could not delete {p.name}: {e}")


# ---------------------------------------------------------------------------
# Review queue
# ---------------------------------------------------------------------------

def _render_ticket(ticket):
    ticket_id = ticket.get("ticket_id", "ticket")
    status = ticket.get("status", "pending_review")

    st.markdown(
        f"""
        <div class="ticket-card">
            <div class="ticket-head">
                <span class="ticket-id">🎫 {ticket_id}</span>
                {status_badge(status)}
            </div>
            <p class="ticket-question">{ticket.get('question', '')}</p>
            <div class="ticket-meta">
                <span>🏢 <strong>{ticket.get('assigned_office', '—')}</strong></span>
                <span>🏷️ {ticket.get('classification', '—')}</span>
                <span>👤 {ticket.get('submitted_by', 'anonymous')}</span>
                <span>🕒 {_fmt_dt(ticket.get('created_at'))}</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.expander("Reviewer actions", expanded=(status == "pending_review")):
        st.markdown(f"**Reason:** {ticket.get('reason', '—')}")
        flags = ticket.get("risk_flags") or []
        if flags:
            st.markdown("**Risk flags:** " + " ".join(plain_badge(f, "warning") for f in flags),
                        unsafe_allow_html=True)

        sources = ticket.get("retrieved_sources") or []
        if sources:
            st.markdown("**Retrieved evidence**")
            for i, s in enumerate(sources[:3], start=1):
                citation_card(
                    index=i,
                    document_name=s.get("document_name", "Unknown"),
                    page_number=s.get("page_number"),
                    section=s.get("section"),
                    score=round(s["score"], 3) if s.get("score") is not None else None,
                )

        reviewer_name = st.text_input(
            "Reviewer name", value=ticket.get("reviewed_by", "") or current_name(),
            key=f"rev_name_{ticket_id}",
        )
        reviewer_response = st.text_area(
            "Reviewer response", value=ticket.get("reviewer_response", ""),
            placeholder="Add your response for the reviewer log...",
            key=f"rev_resp_{ticket_id}", height=90,
        )
        if ticket.get("resolved_at"):
            st.caption(f"Resolved {_fmt_dt(ticket.get('resolved_at'))}")

        b1, b2, b3 = st.columns(3)
        if b1.button("✅  Approve", key=f"approve_{ticket_id}", type="primary", use_container_width=True):
            update_ticket(ticket_id, status="approved", reviewer_name=reviewer_name, reviewer_response=reviewer_response)
            st.success("Ticket approved.")
            st.rerun()
        if b2.button("✏️  Revise", key=f"revise_{ticket_id}", use_container_width=True):
            update_ticket(ticket_id, status="revised", reviewer_name=reviewer_name, reviewer_response=reviewer_response)
            st.success("Ticket marked revised.")
            st.rerun()
        if b3.button("⛔  Reject", key=f"reject_{ticket_id}", use_container_width=True):
            update_ticket(ticket_id, status="rejected", reviewer_name=reviewer_name, reviewer_response=reviewer_response)
            st.success("Ticket rejected.")
            st.rerun()


def _view_review_queue():
    hero(
        title="Human review queue",
        subtitle="Approve, revise, or reject escalations raised by the assistant.",
        eyebrow="Review queue",
        icon="🎫",
    )

    callout(
        "Prototype storage",
        "This queue is stored locally at data/human_review_queue.json. In production it would live in DynamoDB with per-reviewer access controls.",
        tone="info",
    )

    queue = load_review_queue()
    m = queue_metrics(queue)

    c1, c2, c3, c4 = st.columns(4, gap="medium")
    with c1: kpi_card("Pending",  m["pending_review"], "Awaiting review", icon="⏳", tone="warning")
    with c2: kpi_card("Approved", m["approved"],        "Reviewer approved", icon="✅", tone="success")
    with c3: kpi_card("Revised",  m["revised"],         "Response adjusted", icon="✏️", tone="accent")
    with c4: kpi_card("Rejected", m["rejected"],        "Not answered", icon="⛔", tone="danger")

    st.markdown("<div style='height:0.75rem;'></div>", unsafe_allow_html=True)

    filter_c, dl_c = st.columns([3, 1])
    with filter_c:
        status_filter = st.selectbox(
            "Filter by status",
            ["all", "pending_review", "approved", "revised", "rejected"],
            label_visibility="collapsed",
        )
    with dl_c:
        st.download_button(
            "⬇️  Export JSON", data=json.dumps(queue, indent=2),
            file_name="review_queue.json", mime="application/json", use_container_width=True,
        )

    filtered = [t for t in queue if status_filter == "all" or t.get("status") == status_filter]
    if not filtered:
        callout("No tickets to display", "Try a different filter, or wait for new escalations.",
                tone="success", icon="🎉")
        return

    for t in filtered:
        _render_ticket(t)

    st.markdown("---")
    with st.expander("Danger zone", expanded=False):
        st.warning("Clearing the queue permanently removes all tickets. This cannot be undone from the UI.")
        confirm = st.checkbox("Yes, I understand", key="confirm_clear")
        if st.button("Clear entire review queue", disabled=not confirm, type="secondary"):
            save_review_queue([])
            st.success("Review queue cleared.")
            st.rerun()


# ---------------------------------------------------------------------------
# Routing rules
# ---------------------------------------------------------------------------

_RULE_LABELS = {
    "background_check":          ("Background check", "Background check clearance questions."),
    "payroll":                   ("Payroll", "Payroll, salary, and pay questions."),
    "grant_funded":              ("Grant funded", "Grant-funded hires, PI signatures, GRASP."),
    "foundation_funded":         ("Foundation funded", "Foundation-funded hires."),
    "individual_decision":       ("Individual decision", "Case-specific eligibility or start dates."),
    "legal_or_policy_exception": ("Legal / exceptions", "Policy exceptions and legal interpretation."),
    "default":                   ("Default fallback", "Used when no other rule matches."),
}


def _view_routing_rules():
    hero(
        title="Routing rules",
        subtitle="Configure which office receives each type of escalation.",
        eyebrow="Routing",
        icon="🧭",
    )
    callout(
        "Changes apply to new tickets",
        "Updated routing takes effect immediately for new escalations. Existing tickets keep their original assignment.",
        tone="info",
    )

    current = load_routing_rules()
    section_header("Assigned offices")

    with st.form("routing_form"):
        updates = {}
        for key in DEFAULT_ROUTING_RULES:
            label, desc = _RULE_LABELS.get(key, (key, ""))
            lc, vc = st.columns([1, 2])
            with lc:
                st.markdown(
                    f"**{label}**<br><span style='color:#64748B;font-size:0.85rem;'>{desc}</span>",
                    unsafe_allow_html=True,
                )
            with vc:
                updates[key] = st.text_input(
                    label, value=current.get(key, DEFAULT_ROUTING_RULES[key]),
                    key=f"rule_{key}", label_visibility="collapsed",
                )
        sc, rc = st.columns(2)
        save = sc.form_submit_button("💾  Save changes", type="primary", use_container_width=True)
        reset = rc.form_submit_button("↺  Reset to defaults", use_container_width=True)

    if save:
        save_routing_rules(updates)
        st.success("Routing rules saved.")
    if reset:
        save_routing_rules(dict(DEFAULT_ROUTING_RULES))
        st.success("Routing rules reset to defaults.")
        st.rerun()


# ---------------------------------------------------------------------------
# Architecture
# ---------------------------------------------------------------------------

_MERMAID_SOURCE = """
flowchart TD
    A[Administrator uploads documents] --> B[Amazon S3: Raw Documents]
    B --> C{Document Type}
    C -->|Scanned form or PDF| D[Amazon Textract]
    C -->|Machine-readable file| E[Document Parser]
    D --> F[AWS Lambda: Validate and Normalize]
    E --> F
    F --> G[Amazon S3: Processed Text]
    F --> H[Structured JSON and Exact Fields]
    G --> I[Amazon Bedrock Knowledge Base]
    I --> J[Embedding Model]
    J --> K[Amazon OpenSearch Serverless]
    U[Student or Staff User] --> L[Accessible Chat Interface]
    L --> M[Amazon API Gateway]
    M --> N[AWS Lambda: Orchestration]
    N --> O[Intent Classifier + Retrieval]
    O -->|Ambiguous| P[Ask Clarifying Question]
    O -->|Outside Scope| Q[Approved Website or Contact]
    O -->|Potentially Covered| R[Evaluate Retrieval Evidence]
    R -->|Strong Evidence| S{Exact Data Required?}
    R -->|Weak or Sensitive| T[Human Review or Referral]
    S -->|Yes| H
    S -->|No| V[Retrieved Policy Passages]
    H --> W[Validate Structured Data]
    V --> X[Amazon Bedrock Foundation Model]
    W --> X
    X --> Y[Grounded Answer with Citations]
    Y --> Z{Final Evidence Check}
    Z -->|Sufficient| AA[Return Answer]
    Z -->|Insufficient| T
    T --> AB[Secure Human Review Queue]
    AB --> AC[Authorized Staff Reviewer]
    AC -->|Approved or Revised| AA
    AC -->|Needs Assistance| AD[Refer to Appropriate Office]
    P --> L
    Q --> L
    AA --> L
    AD --> L
""".strip()


def _view_architecture():
    hero(
        title="Target AWS architecture",
        subtitle="How this local prototype maps to a production deployment.",
        eyebrow="Architecture",
        icon="🗺️",
    )

    section_header("Prototype → AWS mapping")
    st.markdown(
        """
| Prototype | AWS production |
|---|---|
| `data/raw` | Amazon S3 raw documents |
| Local PDF/DOCX/XLSX parser | Amazon Textract + document parsers |
| `ingest.py` | AWS Lambda ingestion |
| `chunks.json` | S3 processed searchable text and metadata |
| TF-IDF retrieval | Amazon Bedrock Knowledge Bases + OpenSearch Serverless |
| Local answer generation | Amazon Bedrock foundation model |
| Streamlit UI | Accessible web frontend behind CloudFront |
| JSON review queue | DynamoDB human-review queue |
| Local logs | CloudWatch privacy-safe logs |

The assistant answers only when retrieved evidence is strong. Sensitive, unsupported, conflicting, or individual-specific questions are escalated to human review.
""",
    )

    section_header("Flow diagram source")
    st.caption("Paste into mermaid.live or a docs system that renders Mermaid to view the full flow.")
    st.code(_MERMAID_SOURCE, language="mermaid")


# ---------------------------------------------------------------------------
# Router
# ---------------------------------------------------------------------------

_VIEW_DISPATCH = {
    "overview":     _view_overview,
    "documents":    _view_documents,
    "review_queue": _view_review_queue,
    "routing":      _view_routing_rules,
    "architecture": _view_architecture,
}


def render_admin_dashboard():
    apply_theme()
    _render_sidebar()
    view = st.session_state.get("admin_view", "overview")
    _VIEW_DISPATCH.get(view, _view_overview)()
