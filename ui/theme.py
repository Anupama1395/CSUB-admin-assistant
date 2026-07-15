# ui/theme.py
#
# Central design system. All colors, spacing, and reusable HTML components
# live here so the end-user chat and the admin dashboard render with one
# consistent, modern, responsive look.

import html as _html
from textwrap import dedent

import streamlit as st


# ---------------------------------------------------------------------------
# Design tokens
# ---------------------------------------------------------------------------

COLORS = {
    "primary": "#4F46E5",        # indigo 600
    "primary_dark": "#4338CA",   # indigo 700
    "primary_soft": "#EEF2FF",   # indigo 50
    "accent": "#0EA5E9",         # sky 500
    "accent_soft": "#E0F2FE",
    "success": "#059669",        # emerald 600
    "success_soft": "#D1FAE5",
    "warning": "#D97706",        # amber 600
    "warning_soft": "#FEF3C7",
    "danger": "#DC2626",          # red 600
    "danger_soft": "#FEE2E2",
    "ink": "#0F172A",             # slate 900
    "muted": "#64748B",           # slate 500
    "border": "#E2E8F0",          # slate 200
    "canvas": "#F1F5F9",          # slate 100
    "surface": "#FFFFFF",
}

STATUS_STYLES = {
    "pending_review": {"label": "Pending review", "color": COLORS["warning"], "bg": COLORS["warning_soft"]},
    "approved":       {"label": "Approved",       "color": COLORS["success"], "bg": COLORS["success_soft"]},
    "revised":        {"label": "Revised",        "color": COLORS["accent"],  "bg": COLORS["accent_soft"]},
    "rejected":       {"label": "Rejected",       "color": COLORS["danger"],  "bg": COLORS["danger_soft"]},
}

CONFIDENCE_STYLES = {
    "high":    {"label": "High confidence",   "color": COLORS["success"], "bg": COLORS["success_soft"]},
    "medium":  {"label": "Medium confidence", "color": COLORS["warning"], "bg": COLORS["warning_soft"]},
    "low":     {"label": "Low confidence",    "color": COLORS["danger"],  "bg": COLORS["danger_soft"]},
    "unknown": {"label": "Unverified",        "color": COLORS["muted"],   "bg": "#F1F5F9"},
}


# ---------------------------------------------------------------------------
# Global CSS
# ---------------------------------------------------------------------------

_GLOBAL_CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

:root {{
    --primary: {COLORS['primary']};
    --primary-dark: {COLORS['primary_dark']};
    --primary-soft: {COLORS['primary_soft']};
    --accent: {COLORS['accent']};
    --success: {COLORS['success']};
    --warning: {COLORS['warning']};
    --danger: {COLORS['danger']};
    --ink: {COLORS['ink']};
    --muted: {COLORS['muted']};
    --border: {COLORS['border']};
    --canvas: {COLORS['canvas']};
    --surface: {COLORS['surface']};
}}

html, body, [class*="css"], .stApp, button, input, textarea, select {{
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
}}

.stApp {{
    background:
        radial-gradient(1100px 560px at 92% -12%, rgba(79, 70, 229, 0.10), transparent 60%),
        radial-gradient(820px 480px at -8% -4%, rgba(14, 165, 233, 0.09), transparent 60%),
        var(--canvas);
}}

.block-container {{
    padding-top: 2rem !important;
    padding-bottom: 3rem !important;
    max-width: 1200px;
}}

#MainMenu, footer {{ visibility: hidden; }}
header[data-testid="stHeader"] {{ background: transparent; }}

/* -- Sidebar -------------------------------------------------------- */
section[data-testid="stSidebar"] {{
    background: linear-gradient(185deg, #0F172A 0%, #1E293B 100%);
    border-right: 1px solid rgba(148, 163, 184, 0.14);
}}
section[data-testid="stSidebar"] * {{ color: #E2E8F0; }}
section[data-testid="stSidebar"] h3 {{
    color: #94A3B8 !important;
    font-size: 0.76rem !important;
    font-weight: 700 !important;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    margin: 1rem 0 0.5rem 0 !important;
}}
section[data-testid="stSidebar"] .stButton > button {{
    background: rgba(255, 255, 255, 0.05);
    color: #E2E8F0;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 10px;
    width: 100%;
    text-align: left;
    padding: 0.55rem 0.85rem;
    font-weight: 500;
    font-size: 0.9rem;
    transition: all 0.15s ease;
}}
section[data-testid="stSidebar"] .stButton > button:hover {{
    background: rgba(99, 102, 241, 0.22);
    border-color: rgba(129, 140, 248, 0.45);
    transform: translateX(3px);
}}
section[data-testid="stSidebar"] .stButton > button:focus:not(:active) {{
    border-color: rgba(129, 140, 248, 0.6);
    box-shadow: none;
    color: #FFFFFF;
}}
.nav-active > div > .stButton > button,
.nav-active .stButton > button {{
    background: rgba(99, 102, 241, 0.30) !important;
    border-color: rgba(129, 140, 248, 0.65) !important;
    color: #FFFFFF !important;
    font-weight: 600 !important;
}}

/* -- Buttons -------------------------------------------------------- */
.stButton > button[kind="primary"] {{
    background: linear-gradient(135deg, var(--primary) 0%, var(--primary-dark) 100%);
    border: none;
    border-radius: 10px;
    font-weight: 600;
    padding: 0.55rem 1.25rem;
    box-shadow: 0 4px 14px rgba(79, 70, 229, 0.28);
    transition: transform 0.12s ease, box-shadow 0.12s ease;
}}
.stButton > button[kind="primary"]:hover {{
    transform: translateY(-1px);
    box-shadow: 0 8px 20px rgba(79, 70, 229, 0.38);
}}
.stButton > button[kind="secondary"] {{
    background: var(--surface);
    color: var(--ink);
    border: 1px solid var(--border);
    border-radius: 10px;
    font-weight: 500;
    transition: all 0.12s ease;
}}
.stButton > button[kind="secondary"]:hover {{
    border-color: var(--primary);
    color: var(--primary);
}}

/* -- Inputs --------------------------------------------------------- */
.stTextInput input, .stTextArea textarea,
.stSelectbox div[data-baseweb="select"] > div {{
    border-radius: 10px !important;
    border: 1px solid var(--border) !important;
}}
.stTextInput input:focus, .stTextArea textarea:focus {{
    border-color: var(--primary) !important;
    box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.15) !important;
}}
div[data-testid="stChatInput"] {{
    border-radius: 14px !important;
    border: 1px solid var(--border) !important;
    box-shadow: 0 4px 18px -10px rgba(15, 23, 42, 0.25);
}}
div[data-testid="stChatInput"] textarea {{ font-size: 0.98rem !important; }}

[data-testid="stFileUploaderDropzone"] {{
    background: var(--surface);
    border: 2px dashed var(--border);
    border-radius: 14px;
    transition: all 0.15s ease;
}}
[data-testid="stFileUploaderDropzone"]:hover {{
    border-color: var(--primary);
    background: var(--primary-soft);
}}

/* -- Hero ----------------------------------------------------------- */
.app-hero {{
    background: linear-gradient(120deg, #4F46E5 0%, #7C3AED 48%, #0EA5E9 100%);
    color: #fff;
    border-radius: 22px;
    padding: 2rem 2.25rem;
    margin-bottom: 1.5rem;
    box-shadow: 0 24px 44px -22px rgba(79, 70, 229, 0.55);
    position: relative;
    overflow: hidden;
}}
.app-hero::after {{
    content: "";
    position: absolute; inset: 0;
    background: radial-gradient(480px 240px at 88% 15%, rgba(255,255,255,0.20), transparent 62%);
    pointer-events: none;
}}
.app-hero h1 {{
    margin: 0 0 0.35rem 0;
    font-size: 1.8rem;
    font-weight: 800;
    letter-spacing: -0.02em;
}}
.app-hero p {{ margin: 0; opacity: 0.94; font-size: 1.02rem; max-width: 760px; }}
.hero-eyebrow {{
    display: inline-flex; align-items: center; gap: 0.4rem;
    padding: 0.25rem 0.8rem;
    background: rgba(255, 255, 255, 0.20);
    border-radius: 999px;
    font-size: 0.76rem; font-weight: 700; letter-spacing: 0.06em;
    text-transform: uppercase; margin-bottom: 0.9rem;
}}

/* -- KPI cards ------------------------------------------------------ */
.kpi-card {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 1.15rem 1.25rem;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
    transition: transform 0.15s ease, box-shadow 0.15s ease;
    height: 100%;
}}
.kpi-card:hover {{
    transform: translateY(-2px);
    box-shadow: 0 14px 26px -16px rgba(15, 23, 42, 0.22);
}}
.kpi-icon {{
    display: inline-flex; align-items: center; justify-content: center;
    width: 40px; height: 40px; border-radius: 11px;
    font-size: 1.2rem; margin-bottom: 0.65rem;
}}
.kpi-label {{
    color: var(--muted); font-size: 0.8rem; font-weight: 600;
    text-transform: uppercase; letter-spacing: 0.04em; margin: 0;
}}
.kpi-value {{
    color: var(--ink); font-size: 1.9rem; font-weight: 800;
    line-height: 1.1; margin: 0.15rem 0 0.1rem 0; letter-spacing: -0.02em;
}}
.kpi-caption {{ color: var(--muted); font-size: 0.82rem; margin: 0; }}

/* -- Section header ------------------------------------------------- */
.section-header {{
    display: flex; align-items: baseline; justify-content: space-between;
    margin: 1.6rem 0 0.9rem 0; gap: 1rem; flex-wrap: wrap;
}}
.section-header h2 {{
    font-size: 1.22rem; font-weight: 700; color: var(--ink); margin: 0;
    letter-spacing: -0.01em;
}}
.section-caption {{ color: var(--muted); font-size: 0.88rem; }}

/* -- Badges --------------------------------------------------------- */
.badge {{
    display: inline-flex; align-items: center; gap: 0.35rem;
    padding: 0.2rem 0.7rem; border-radius: 999px;
    font-size: 0.78rem; font-weight: 600; white-space: nowrap;
}}
.badge .dot {{ width: 6px; height: 6px; border-radius: 50%; background: currentColor; }}

/* -- Citation cards ------------------------------------------------- */
.citation-card {{
    background: var(--surface); border: 1px solid var(--border);
    border-radius: 12px; padding: 0.8rem 1rem; margin-bottom: 0.6rem;
    display: flex; align-items: flex-start; gap: 0.75rem;
    transition: border-color 0.12s ease;
}}
.citation-card:hover {{ border-color: var(--primary); }}
.citation-index {{
    flex-shrink: 0; width: 28px; height: 28px; border-radius: 8px;
    background: var(--primary-soft); color: var(--primary);
    display: flex; align-items: center; justify-content: center;
    font-weight: 700; font-size: 0.85rem;
}}
.citation-body {{ flex: 1; min-width: 0; }}
.citation-title {{
    color: var(--ink); font-weight: 600; font-size: 0.92rem;
    margin: 0 0 0.15rem 0; word-break: break-word;
}}
.citation-meta {{
    color: var(--muted); font-size: 0.8rem;
    display: flex; flex-wrap: wrap; gap: 0.6rem;
}}
.citation-meta span {{ display: inline-flex; align-items: center; gap: 0.3rem; }}

/* -- Callouts ------------------------------------------------------- */
.callout {{
    border-radius: 12px; padding: 0.85rem 1rem; display: flex;
    gap: 0.75rem; align-items: flex-start; margin: 0.5rem 0 0.9rem 0;
    border: 1px solid var(--border); background: var(--surface);
}}
.callout-icon {{
    flex-shrink: 0; width: 30px; height: 30px; border-radius: 8px;
    display: flex; align-items: center; justify-content: center; font-size: 1rem;
}}
.callout-body {{ flex: 1; }}
.callout-title {{ font-weight: 600; color: var(--ink); margin: 0 0 0.15rem 0; font-size: 0.95rem; }}
.callout-text {{ color: var(--muted); font-size: 0.9rem; margin: 0; line-height: 1.5; }}
.callout-info    {{ background: {COLORS['primary_soft']}; border-color: #C7D2FE; }}
.callout-info .callout-icon    {{ background: #fff; color: {COLORS['primary']}; }}
.callout-warning {{ background: {COLORS['warning_soft']}; border-color: #FCD34D; }}
.callout-warning .callout-icon {{ background: #fff; color: {COLORS['warning']}; }}
.callout-success {{ background: {COLORS['success_soft']}; border-color: #A7F3D0; }}
.callout-success .callout-icon {{ background: #fff; color: {COLORS['success']}; }}
.callout-danger  {{ background: {COLORS['danger_soft']}; border-color: #FCA5A5; }}
.callout-danger .callout-icon  {{ background: #fff; color: {COLORS['danger']}; }}

/* -- Ticket cards --------------------------------------------------- */
.ticket-card {{
    background: var(--surface); border: 1px solid var(--border);
    border-radius: 16px; padding: 1.1rem 1.25rem; margin-bottom: 0.9rem;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03);
}}
.ticket-head {{
    display: flex; align-items: center; justify-content: space-between;
    gap: 0.75rem; margin-bottom: 0.4rem; flex-wrap: wrap;
}}
.ticket-id {{
    font-family: 'SF Mono', ui-monospace, monospace; font-size: 0.82rem;
    color: var(--muted); font-weight: 600;
}}
.ticket-question {{
    color: var(--ink); font-size: 1rem; font-weight: 600;
    margin: 0.15rem 0 0.55rem 0; line-height: 1.42;
}}
.ticket-meta {{
    display: flex; flex-wrap: wrap; gap: 1.1rem;
    color: var(--muted); font-size: 0.85rem;
}}
.ticket-meta strong {{ color: var(--ink); font-weight: 600; }}

/* -- Chat bubbles --------------------------------------------------- */
div[data-testid="stChatMessage"] {{
    background: var(--surface); border: 1px solid var(--border);
    border-radius: 14px; padding: 0.9rem 1.05rem;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03); margin-bottom: 0.6rem;
}}
div[data-testid="stChatMessage"]:has(div[data-testid="stChatMessageAvatarUser"]) {{
    background: var(--primary-soft); border-color: #C7D2FE;
}}

/* -- Login ---------------------------------------------------------- */
.login-shell {{ display: flex; flex-direction: column; align-items: center; padding: 1.5rem 0 0.5rem 0; }}
.login-badge {{
    background: linear-gradient(135deg, var(--primary) 0%, var(--accent) 100%);
    color: #fff; width: 66px; height: 66px; border-radius: 19px;
    display: flex; align-items: center; justify-content: center;
    font-size: 1.9rem; box-shadow: 0 14px 30px -8px rgba(79, 70, 229, 0.55);
    margin-bottom: 1rem;
}}
.login-title {{ font-size: 1.7rem; font-weight: 800; color: var(--ink); margin: 0; letter-spacing: -0.02em; text-align: center; }}
.login-subtitle {{ color: var(--muted); font-size: 0.98rem; margin: 0.4rem 0 1.6rem 0; text-align: center; max-width: 500px; }}
.role-card {{
    background: var(--surface); border: 1px solid var(--border);
    border-radius: 18px; padding: 1.5rem 1.4rem; height: 100%; transition: all 0.15s ease;
}}
.role-card:hover {{
    border-color: var(--primary); transform: translateY(-3px);
    box-shadow: 0 22px 38px -20px rgba(79, 70, 229, 0.4);
}}
.role-icon {{
    width: 46px; height: 46px; border-radius: 13px; background: var(--primary-soft);
    color: var(--primary); display: flex; align-items: center; justify-content: center;
    font-size: 1.45rem; margin-bottom: 0.7rem;
}}
.role-card h3 {{ margin: 0 0 0.3rem 0; font-size: 1.08rem; color: var(--ink); font-weight: 700; }}
.role-card p {{ margin: 0 0 0.9rem 0; color: var(--muted); font-size: 0.88rem; line-height: 1.5; }}
.role-card ul {{ margin: 0 0 0.9rem 1.05rem; padding: 0; color: var(--muted); font-size: 0.85rem; }}
.role-card ul li {{ margin-bottom: 0.25rem; }}

/* -- Login: form card, demo note, footer --------------------------- */
[data-testid="stForm"] {{
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 1.6rem 1.5rem 1.3rem 1.5rem;
    background: var(--surface);
    box-shadow: 0 16px 40px -24px rgba(15, 23, 42, 0.35);
}}
.login-note {{
    display: flex; gap: 0.6rem; align-items: flex-start;
    background: {COLORS['warning_soft']}; border: 1px solid #FCD34D;
    border-radius: 12px; padding: 0.7rem 0.9rem; margin: 0 0 1rem 0;
}}
.login-note .note-icon {{ font-size: 1.05rem; line-height: 1.3; flex-shrink: 0; }}
.login-note .note-body {{ color: #92400E; font-size: 0.83rem; line-height: 1.5; }}
.login-note code {{
    background: rgba(146, 64, 14, 0.14); color: #92400E; padding: 0.04rem 0.4rem;
    border-radius: 6px; font-size: 0.8rem; font-weight: 700;
}}
.login-footer {{
    text-align: center; color: #94A3B8; font-size: 0.82rem;
    margin-top: 1.3rem; display: flex; align-items: center;
    justify-content: center; gap: 0.4rem;
}}

/* -- Sidebar identity ---------------------------------------------- */
.sidebar-identity {{
    background: rgba(255, 255, 255, 0.05); border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 12px; padding: 0.85rem; margin-bottom: 0.5rem;
}}
.sidebar-identity .avatar {{
    width: 38px; height: 38px; border-radius: 50%;
    background: linear-gradient(135deg, var(--primary), var(--accent));
    display: inline-flex; align-items: center; justify-content: center;
    color: #fff; font-weight: 700; font-size: 0.95rem; margin-right: 0.65rem; vertical-align: middle;
}}
.identity-name {{ color: #F1F5F9; font-weight: 600; font-size: 0.95rem; display: inline-block; vertical-align: middle; }}
.identity-role {{ color: #94A3B8; font-size: 0.78rem; margin-top: 0.45rem; }}

/* -- Misc widgets --------------------------------------------------- */
[data-testid="stExpander"] {{
    border: 1px solid var(--border) !important; border-radius: 12px !important; background: var(--surface);
}}
[data-testid="stExpander"] summary {{ font-weight: 600; color: var(--ink); }}
[data-testid="stTable"], [data-testid="stDataFrame"] {{
    border-radius: 12px; overflow: hidden; border: 1px solid var(--border);
}}

/* -- Responsive ----------------------------------------------------- */
@media (max-width: 640px) {{
    .app-hero {{ padding: 1.5rem 1.4rem; }}
    .app-hero h1 {{ font-size: 1.45rem; }}
    .kpi-value {{ font-size: 1.55rem; }}
    .ticket-meta {{ gap: 0.6rem; }}
}}
</style>
"""


def apply_theme():
    """Inject the global CSS. Called once by whichever page is active."""
    st.markdown(_GLOBAL_CSS, unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Component helpers
# ---------------------------------------------------------------------------

def _esc(value):
    return _html.escape("" if value is None else str(value))


def hero(title, subtitle=None, eyebrow=None, icon="🎓"):
    eyebrow_html = f'<div class="hero-eyebrow">{_esc(icon)} {_esc(eyebrow)}</div>' if eyebrow else ""
    subtitle_html = f"<p>{_esc(subtitle)}</p>" if subtitle else ""
    st.markdown(
        dedent(
            f"""
            <div class="app-hero">
                {eyebrow_html}
                <h1>{_esc(title)}</h1>
                {subtitle_html}
            </div>
            """
        ),
        unsafe_allow_html=True,
    )


def section_header(title, caption=None):
    caption_html = f'<div class="section-caption">{_esc(caption)}</div>' if caption else ""
    st.markdown(
        f'<div class="section-header"><h2>{_esc(title)}</h2>{caption_html}</div>',
        unsafe_allow_html=True,
    )


def kpi_card(label, value, caption=None, icon="📊", tone="primary"):
    tone_map = {
        "primary": (COLORS["primary_soft"], COLORS["primary"]),
        "success": (COLORS["success_soft"], COLORS["success"]),
        "warning": (COLORS["warning_soft"], COLORS["warning"]),
        "danger":  (COLORS["danger_soft"],  COLORS["danger"]),
        "accent":  (COLORS["accent_soft"],  COLORS["accent"]),
    }
    bg, fg = tone_map.get(tone, tone_map["primary"])
    caption_html = f'<p class="kpi-caption">{_esc(caption)}</p>' if caption else ""
    st.markdown(
        dedent(
            f"""
            <div class="kpi-card">
                <div class="kpi-icon" style="background:{bg};color:{fg};">{_esc(icon)}</div>
                <p class="kpi-label">{_esc(label)}</p>
                <p class="kpi-value">{_esc(value)}</p>
                {caption_html}
            </div>
            """
        ),
        unsafe_allow_html=True,
    )


def status_badge(status):
    style = STATUS_STYLES.get(status, {"label": status, "color": COLORS["muted"], "bg": "#F1F5F9"})
    return (
        f'<span class="badge" style="background:{style["bg"]};color:{style["color"]};">'
        f'<span class="dot"></span>{_esc(style["label"])}</span>'
    )


def confidence_badge(level):
    style = CONFIDENCE_STYLES.get(level, CONFIDENCE_STYLES["unknown"])
    return (
        f'<span class="badge" style="background:{style["bg"]};color:{style["color"]};">'
        f'<span class="dot"></span>{_esc(style["label"])}</span>'
    )


def plain_badge(text, tone="muted"):
    palettes = {
        "muted":   ("#F1F5F9", COLORS["muted"]),
        "primary": (COLORS["primary_soft"], COLORS["primary"]),
        "success": (COLORS["success_soft"], COLORS["success"]),
        "warning": (COLORS["warning_soft"], COLORS["warning"]),
        "danger":  (COLORS["danger_soft"],  COLORS["danger"]),
        "accent":  (COLORS["accent_soft"],  COLORS["accent"]),
    }
    bg, fg = palettes.get(tone, palettes["muted"])
    return f'<span class="badge" style="background:{bg};color:{fg};">{_esc(text)}</span>'


def callout(title, body, tone="info", icon=None):
    icon_map = {"info": "ℹ️", "warning": "⚠️", "success": "✅", "danger": "⛔"}
    icon_char = icon or icon_map.get(tone, "ℹ️")
    st.markdown(
        dedent(
            f"""
            <div class="callout callout-{_esc(tone)}">
                <div class="callout-icon">{_esc(icon_char)}</div>
                <div class="callout-body">
                    <p class="callout-title">{_esc(title)}</p>
                    <p class="callout-text">{_esc(body)}</p>
                </div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )


def citation_card(index, document_name, page_number=None, section=None, score=None):
    meta_bits = []
    if page_number not in (None, "", "N/A"):
        meta_bits.append(f"<span>📄 page {_esc(page_number)}</span>")
    if section:
        meta_bits.append(f"<span>🗂️ {_esc(section)}</span>")
    if score is not None:
        meta_bits.append(f"<span>🎯 score {_esc(score)}</span>")
    meta_html = "".join(meta_bits) or "<span>Source reference</span>"
    st.markdown(
        dedent(
            f"""
            <div class="citation-card">
                <div class="citation-index">{_esc(index)}</div>
                <div class="citation-body">
                    <p class="citation-title">{_esc(document_name)}</p>
                    <div class="citation-meta">{meta_html}</div>
                </div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )


def initials(name):
    parts = [p for p in (name or "").strip().split() if p]
    if not parts:
        return "U"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


def sidebar_identity(name, role_label):
    st.markdown(
        dedent(
            f"""
            <div class="sidebar-identity">
                <div>
                    <span class="avatar">{_esc(initials(name))}</span>
                    <span class="identity-name">{_esc(name)}</span>
                </div>
                <div class="identity-role">{_esc(role_label)}</div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )
