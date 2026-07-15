# ui/chat.py
#
# End-user chat experience.
#
# Pipeline: (rewrite follow-up) -> classify -> retrieve -> evidence check ->
# answer or escalate. Everything is presented conversationally. End users
# never see raw ticket JSON; escalations render as a friendly card.
#
# Intelligence: when the LLM is active, follow-up questions are rewritten into
# standalone queries and recent turns are passed as context, so "what about
# foundation hires?" works after asking about grants.

from datetime import datetime, timezone
from typing import Optional

import streamlit as st

from classifier import classify_question, needs_exact_data_validation
from escalation import create_escalation, save_feedback_entry
from llm import llm_status, rewrite_query
from rag import build_answer, evidence_is_strong, retrieve
from ui.auth import current_name, sign_out
from ui.theme import (
    apply_theme,
    citation_card,
    confidence_badge,
    hero,
    plain_badge,
    sidebar_identity,
)


SUGGESTED_QUESTIONS = [
    ("🧾", "How do I fill out Form 105 and Form 108?"),
    ("📄", "What is the routing for a grant-funded student hire?"),
    ("📝", "What happens if the packet is incomplete?"),
    ("🔍", "When is a background check required?"),
    ("⏱️", "How many hours can student assistants work?"),
    ("📋", "When do I use Form 105 vs Form 108?"),
]

# How many prior turns to feed the model for context.
HISTORY_TURNS = 6


# ---------------------------------------------------------------------------
# Session state
# ---------------------------------------------------------------------------

def _init_state():
    if "chat_messages" not in st.session_state:
        st.session_state["chat_messages"] = []
        st.session_state["msg_counter"] = 0
        _greet()
    st.session_state.setdefault("pending_prompt", None)
    st.session_state.setdefault("logged_feedback", set())


def _now():
    return datetime.now(timezone.utc).strftime("%H:%M")


def _greet():
    _add("assistant", "welcome", (
        f"Hi {current_name()}, I'm your NSME student hiring assistant. "
        "Ask me about Forms 105 and 108, routing, approvals, background checks, "
        "payroll handoff, or funding-source routing. I answer only from approved "
        "documents, cite my sources, and loop in a human reviewer when I'm unsure."
    ))


def _reset():
    st.session_state["chat_messages"] = []
    st.session_state["msg_counter"] = 0
    st.session_state["pending_prompt"] = None
    _greet()


def _add(role, kind, content, meta=None):
    mid = st.session_state.get("msg_counter", 0)
    st.session_state["msg_counter"] = mid + 1
    st.session_state["chat_messages"].append({
        "id": mid, "role": role, "kind": kind,
        "content": content, "meta": meta or {}, "ts": _now(),
    })


def _history():
    """Recent conversation as [{role, content}] for the LLM (excludes the
    system greeting and any non-substantive markers)."""
    turns = []
    for m in st.session_state.get("chat_messages", []):
        if m["kind"] == "welcome":
            continue
        role = "user" if m["role"] == "user" else "assistant"
        turns.append({"role": role, "content": m["content"]})
    return turns[-HISTORY_TURNS:]


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------

def _transcript_text():
    lines = [f"NSME Student Hiring Assistant — conversation ({current_name()})", ""]
    for m in st.session_state.get("chat_messages", []):
        who = "You" if m["role"] == "user" else "Assistant"
        lines.append(f"[{m.get('ts', '')}] {who}: {m['content']}")
        lines.append("")
    return "\n".join(lines)


def _render_sidebar():
    with st.sidebar:
        sidebar_identity(current_name(), "Student or staff")

        st.markdown("### Suggested questions")
        for icon, question in SUGGESTED_QUESTIONS:
            if st.button(f"{icon}  {question}", key=f"sugg_{question[:24]}", use_container_width=True):
                st.session_state["pending_prompt"] = question
                st.rerun()

        st.markdown("### Session")
        if st.button("🆕  New conversation", key="new_convo", use_container_width=True):
            _reset()
            st.rerun()

        has_convo = any(m["role"] == "user" for m in st.session_state.get("chat_messages", []))
        st.download_button(
            "⬇️  Download transcript",
            data=_transcript_text(),
            file_name="hiring_assistant_chat.txt",
            mime="text/plain",
            use_container_width=True,
            disabled=not has_convo,
        )

        if st.button("↩️  Sign out", key="sign_out_user", use_container_width=True):
            sign_out()
            st.rerun()

        st.markdown(
            '<p style="color:#94A3B8;font-size:0.78rem;margin-top:1rem;line-height:1.55;">'
            "This assistant answers only from approved documents. Sensitive or "
            "individual-specific questions are routed to a human reviewer.</p>",
            unsafe_allow_html=True,
        )


# ---------------------------------------------------------------------------
# Message renderers
# ---------------------------------------------------------------------------

def _engine_badge(source):
    if source == "llm":
        return plain_badge(f"✨ {llm_status()['model_label']}", tone="primary")
    if source == "rules":
        return plain_badge("Rule-based", tone="muted")
    return ""


def _render_answer(msg):
    meta = msg.get("meta", {}) or {}

    if meta.get("interpreted"):
        st.caption(f"Interpreted as: {meta['interpreted']}")

    st.markdown(msg["content"])

    tags = [confidence_badge(meta.get("confidence", "unknown"))]
    if meta.get("exact_check_needed"):
        tags.append(plain_badge("Verify exact values", tone="accent"))
    engine = _engine_badge(meta.get("answer_source"))
    if engine:
        tags.append(engine)
    st.markdown(
        f'<div style="margin-top:0.4rem;display:flex;gap:0.4rem;flex-wrap:wrap;">{"".join(tags)}</div>',
        unsafe_allow_html=True,
    )

    citations = meta.get("citations") or []
    if citations:
        with st.expander(f"📚 Sources ({len(citations)})", expanded=False):
            for i, c in enumerate(citations, start=1):
                citation_card(
                    index=i,
                    document_name=c.get("document_name", "Unknown document"),
                    page_number=c.get("page_number"),
                    section=c.get("section"),
                    score=c.get("score"),
                )
                preview = c.get("preview")
                if preview:
                    st.caption(preview)

    _render_feedback(msg)


def _render_feedback(msg):
    mid = msg["id"]
    meta = msg.get("meta", {}) or {}
    cols = st.columns([1, 6])
    with cols[0]:
        rating = st.feedback("thumbs", key=f"fb_{mid}")
    with cols[1]:
        if mid in st.session_state.get("logged_feedback", set()):
            st.caption("Thanks for the feedback.")

    if rating is not None and mid not in st.session_state["logged_feedback"]:
        save_feedback_entry(
            question=meta.get("question", ""),
            rating="up" if rating == 1 else "down",
            answer_source=meta.get("answer_source"),
            submitted_by=current_name(),
        )
        st.session_state["logged_feedback"].add(mid)
        st.rerun()


def _render_escalation(msg):
    meta = msg.get("meta", {}) or {}
    ticket = meta.get("ticket", {})
    st.markdown(msg["content"])
    st.markdown(
        f"""
        <div class="ticket-card" style="border-left:4px solid #D97706;">
            <div class="ticket-head">
                <span class="ticket-id">🎫 {ticket.get('ticket_id', 'pending')}</span>
                <span class="badge" style="background:#FEF3C7;color:#D97706;">
                    <span class="dot"></span>Pending human review
                </span>
            </div>
            <p class="ticket-question">Routed to: {ticket.get('assigned_office', "NSME Dean's Office")}</p>
            <div class="ticket-meta">
                <span>A reviewer from the assigned office will follow up on this request.</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_tagged(msg, badge_text, tone):
    st.markdown(msg["content"])
    st.markdown(
        '<div style="margin-top:0.5rem;">' + plain_badge(badge_text, tone=tone) + "</div>",
        unsafe_allow_html=True,
    )


def _render_history():
    for msg in st.session_state["chat_messages"]:
        role = msg["role"]
        avatar = "🧑" if role == "user" else "🎓"
        with st.chat_message(role, avatar=avatar):
            kind = msg.get("kind", "text")
            if kind == "answer":
                _render_answer(msg)
            elif kind == "escalation":
                _render_escalation(msg)
            elif kind == "clarify":
                _render_tagged(msg, "Needs clarification", "warning")
            elif kind == "outside_scope":
                _render_tagged(msg, "Outside my knowledge base", "muted")
            else:
                st.markdown(msg["content"])

            if msg.get("ts"):
                st.markdown(
                    f'<div style="text-align:right;color:#94A3B8;font-size:0.72rem;'
                    f'margin-top:0.25rem;">{msg["ts"]} UTC</div>',
                    unsafe_allow_html=True,
                )


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------

def _process(question: str):
    # Capture history BEFORE adding this turn, then show the user message.
    history = _history()
    _add("user", "text", question)

    # Follow-up rewriting: standalone query for retrieval + classification.
    # No-op when the LLM is off or there is no prior context.
    search_q = rewrite_query(question, history)
    interpreted = search_q if search_q.strip() != question.strip() else None

    classification = classify_question(search_q)

    if classification.label == "ambiguous":
        _add("assistant", "clarify", (
            "Could you add a little more detail? For example, are you asking about **Form 105** "
            "or **Form 108**, or about **grant-funded**, **foundation**, or **stateside** hiring? "
            "A more specific question helps me find the right policy."
        ))
        return

    if classification.label == "outside_scope":
        _add("assistant", "outside_scope", (
            "That looks like it's outside what I'm trained on. For topics like parking, housing, "
            "financial aid, admissions, or class registration, please check the approved school "
            "website or contact the appropriate campus office."
        ))
        return

    if classification.label == "needs_human_review":
        ticket = create_escalation(search_q, classification, submitted_by=current_name())
        _add("assistant", "escalation", (
            "This one needs a person to weigh in. It may involve an individual hiring decision, "
            "employment status, a background check, or a policy exception, so I've opened a review "
            "ticket and routed it to the right office."
        ), {"ticket": ticket})
        return

    exact_check_needed = needs_exact_data_validation(search_q)

    try:
        results = retrieve(search_q)
    except FileNotFoundError:
        _add("assistant", "text", (
            "I can't reach the knowledge base right now. Please let an administrator know so they "
            "can rebuild it from the admin dashboard."
        ))
        return
    except Exception as e:  # noqa: BLE001
        _add("assistant", "text", (
            "Something went wrong while searching the documents. An administrator can check the logs."
            f"\n\n_Details:_ `{type(e).__name__}: {e}`"
        ))
        return

    if not evidence_is_strong(results):
        ticket = create_escalation(
            question=search_q,
            classification=classification,
            retrieved_sources=results,
            submitted_by=current_name(),
        )
        _add("assistant", "escalation", (
            "I didn't find strong enough evidence in the approved documents to answer this safely, "
            "so I've routed it to a human reviewer."
        ), {"ticket": ticket})
        return

    result = build_answer(search_q, results, history=history)
    _add("assistant", "answer", result.get("answer", "No answer returned."), {
        "confidence": result.get("confidence", "unknown"),
        "citations": result.get("citations", []),
        "exact_check_needed": exact_check_needed,
        "answer_source": result.get("answer_source", "rules"),
        "question": search_q,
        "interpreted": interpreted,
    })


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def render_chat_page():
    apply_theme()
    _init_state()
    _render_sidebar()

    hero(
        title="Student Hiring Assistant",
        subtitle=(
            "Ask about student assistant hiring policies, forms, and routing. "
            "Answers come only from approved documents, with sources cited."
        ),
        eyebrow="Chat",
        icon="🎓",
    )

    _render_history()

    pending: Optional[str] = st.session_state.pop("pending_prompt", None)
    typed = st.chat_input("Ask about routing, forms, background checks, hours, or approvals...")

    submitted = pending or typed
    if submitted:
        with st.spinner("Searching approved documents..."):
            _process(submitted)
        st.rerun()
