# app.py
#
# Entry point for the NSME Student Hiring Assistant.
#
# Thin router only:
#   1. Configure the page.
#   2. Ensure data files exist.
#   3. Initialize auth state.
#   4. Route to login, end-user chat, or admin dashboard based on role.

import os

# --- Native-library safety: MUST run before torch / scikit-learn import ------
# PyTorch (via sentence-transformers) and scikit-learn each bundle their own
# OpenMP runtime. On macOS, loading both into one process — especially when
# torch initializes inside Streamlit's background script thread — can trigger a
# hard "malloc: pointer being freed was not allocated" abort. Allowing the
# duplicate runtime and pinning thread counts resolves the crash.
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

import streamlit as st
from dotenv import load_dotenv

# Load .env (LLM provider, API keys, admin password) before anything reads it.
load_dotenv()

from escalation import setup_files
from ui.admin import render_admin_dashboard
from ui.auth import (
    ROLE_ADMIN,
    ROLE_END_USER,
    current_role,
    init_auth_state,
    is_authenticated,
    render_login_screen,
)
from ui.chat import render_chat_page


APP_TITLE = "NSME Student Hiring Assistant"


def main():
    st.set_page_config(
        page_title=APP_TITLE,
        page_icon="🎓",
        layout="wide",
        initial_sidebar_state="auto",
    )

    setup_files()
    init_auth_state()

    if not is_authenticated():
        # Full-bleed login: hide the empty sidebar.
        st.markdown(
            "<style>section[data-testid='stSidebar']{display:none;}</style>",
            unsafe_allow_html=True,
        )
        render_login_screen()
        return

    role = current_role()
    if role == ROLE_ADMIN:
        render_admin_dashboard()
    elif role == ROLE_END_USER:
        render_chat_page()
    else:
        render_login_screen()


if __name__ == "__main__":
    main()
