# ui/auth.py
#
# Authentication + role gating.
#
# Roles:
#   - "end_user": student/staff asking questions. No password.
#   - "admin":    manages documents, escalations, routing. Password gated.
#
# The admin password comes from the ADMIN_PASSWORD env var. If unset, a demo
# default is used with a visible reminder. This is prototype auth, not
# production-grade security.

import os
from textwrap import dedent

import streamlit as st

from ui.theme import apply_theme


ROLE_END_USER = "end_user"
ROLE_ADMIN = "admin"

_DEMO_ADMIN_PASSWORD = "admin123"


def _admin_password():
    return os.environ.get("ADMIN_PASSWORD") or _DEMO_ADMIN_PASSWORD


def _admin_password_is_demo():
    return not os.environ.get("ADMIN_PASSWORD")


# ---------------------------------------------------------------------------
# Session state
# ---------------------------------------------------------------------------

def init_auth_state():
    st.session_state.setdefault(
        "auth", {"authenticated": False, "role": None, "name": None}
    )
    st.session_state.setdefault("login_mode", "landing")  # landing | end_user | admin


def is_authenticated():
    return bool(st.session_state.get("auth", {}).get("authenticated"))


def current_role():
    return st.session_state.get("auth", {}).get("role")


def current_name():
    return st.session_state.get("auth", {}).get("name") or "Guest"


def sign_in(role, name):
    st.session_state["auth"] = {
        "authenticated": True,
        "role": role,
        "name": name or ("Administrator" if role == ROLE_ADMIN else "Guest"),
    }
    st.session_state["login_mode"] = "landing"


def sign_out():
    st.session_state["auth"] = {"authenticated": False, "role": None, "name": None}
    st.session_state["login_mode"] = "landing"
    for key in ("chat_messages", "admin_view", "pending_prompt"):
        st.session_state.pop(key, None)


# ---------------------------------------------------------------------------
# Screens
# ---------------------------------------------------------------------------

def _login_header(icon, title, subtitle):
    st.markdown(
        dedent(
            f"""
            <div class="login-shell">
                <div class="login-badge">{icon}</div>
                <h1 class="login-title">{title}</h1>
                <p class="login-subtitle">{subtitle}</p>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )


def _login_footer(text, icon="🔒"):
    st.markdown(
        f'<div class="login-footer">{icon} {text}</div>',
        unsafe_allow_html=True,
    )


def _render_landing():
    _login_header(
        "🎓",
        "NSME Student Hiring Assistant",
        "A grounded assistant for student assistant hiring policies, forms, routing, "
        "and approvals. Choose how you'd like to sign in.",
    )

    left, right = st.columns(2, gap="large")

    with left:
        st.markdown(
            dedent(
                """
                <div class="role-card">
                    <div class="role-icon">💬</div>
                    <h3>Student or staff</h3>
                    <p>Ask questions about hiring, forms, routing, and approvals in plain language.</p>
                    <ul>
                        <li>Chat with grounded answers</li>
                        <li>See the source documents cited</li>
                        <li>Auto-escalation to humans when needed</li>
                    </ul>
                </div>
                """
            ),
            unsafe_allow_html=True,
        )
        if st.button("Continue as end user", key="role_enduser", type="primary", use_container_width=True):
            st.session_state["login_mode"] = "end_user"
            st.rerun()

    with right:
        st.markdown(
            dedent(
                """
                <div class="role-card">
                    <div class="role-icon">🛡️</div>
                    <h3>Administrator</h3>
                    <p>Manage the knowledge base, review escalations, and monitor system health.</p>
                    <ul>
                        <li>Upload and manage documents</li>
                        <li>Approve, revise, or reject tickets</li>
                        <li>Edit routing rules and view metrics</li>
                    </ul>
                </div>
                """
            ),
            unsafe_allow_html=True,
        )
        if st.button("Sign in as admin", key="role_admin", type="secondary", use_container_width=True):
            st.session_state["login_mode"] = "admin"
            st.rerun()

    _login_footer("Prototype build · data stored locally · do not enter confidential PII", icon="🔒")


def _render_end_user_form():
    _login_header(
        "💬",
        "Welcome",
        "Add a display name so the assistant can greet you, or continue as guest.",
    )
    _, mid, _ = st.columns([1, 1.6, 1])
    with mid:
        with st.form("end_user_form"):
            name = st.text_input("Display name (optional)", placeholder="e.g. Jamie")
            c1, c2 = st.columns([2, 1])
            enter = c1.form_submit_button("Enter chat", type="primary", use_container_width=True)
            back = c2.form_submit_button("Back", use_container_width=True)

        _login_footer("No account needed · you can browse as a guest", icon="✨")

        if back:
            st.session_state["login_mode"] = "landing"
            st.rerun()
        if enter:
            sign_in(ROLE_END_USER, name.strip() or "Guest")
            st.rerun()


def _render_admin_form():
    _login_header("🛡️", "Administrator sign in", "Enter your credentials to open the dashboard.")

    _, mid, _ = st.columns([1, 1.6, 1])
    with mid:
        if _admin_password_is_demo():
            st.markdown(
                dedent(
                    """
                    <div class="login-note">
                        <span class="note-icon">🔑</span>
                        <span class="note-body"><strong>Prototype mode.</strong>
                        Sign in with the password <code>admin123</code>. Set the
                        <code>ADMIN_PASSWORD</code> environment variable to secure this
                        before sharing the app.</span>
                    </div>
                    """
                ),
                unsafe_allow_html=True,
            )

        with st.form("admin_form"):
            name = st.text_input("Your name", placeholder="e.g. Dr. Rivera")
            password = st.text_input("Password", type="password", placeholder="Enter admin password")
            c1, c2 = st.columns([2, 1])
            enter = c1.form_submit_button("Sign in", type="primary", use_container_width=True)
            back = c2.form_submit_button("Back", use_container_width=True)

        if back:
            st.session_state["login_mode"] = "landing"
            st.rerun()
        if enter:
            if password == _admin_password():
                sign_in(ROLE_ADMIN, name.strip() or "Administrator")
                st.rerun()
            else:
                st.error("Incorrect password. Try again or contact the app owner.")

        _login_footer("Secure area · authorized staff only")


def render_login_screen():
    apply_theme()
    mode = st.session_state.get("login_mode", "landing")
    if mode == "end_user":
        _render_end_user_form()
    elif mode == "admin":
        _render_admin_form()
    else:
        _render_landing()
