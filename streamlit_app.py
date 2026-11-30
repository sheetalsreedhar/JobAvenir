"""
JobAvenir — MySQL-backed career intelligence dashboard.

Run from the JobAvenir project root:
    python -m pip install -r requirements.txt
    python -m streamlit run streamlit_app.py

The dashboard reads live query results from the existing MySQL database
`jobavenir_db`. It does not create sample job records or invent application
history. Demo profile analysis uses the synthetic app_users/user_skills rows
already stored in the project database.
"""

from __future__ import annotations

import re
import html
from sqlalchemy import text
from pathlib import Path
from typing import Optional

import pandas as pd
import plotly.express as px
import streamlit as st


# =============================================================================
# PAGE CONFIGURATION + DESIGN
# =============================================================================
APP_DIR = Path(__file__).resolve().parent
ASSETS_DIR = APP_DIR / "assets"
LOGO_PATH = ASSETS_DIR / "JobAvenir_Logo.png"       # Full logo shown in the sidebar
ICON_PATH = ASSETS_DIR / "JobAvenir_Icon.png"       # Matching square browser-tab icon

# JobAvenir wordmark palette: navy for "Job" and lavender-purple for "Avenir".
BRAND_NAVY = "#2B2E47"
BRAND_PURPLE = "#8A79FC"
BRAND_PURPLE_DARK = "#6658BD"

st.set_page_config(
    page_title="JobAvenir | Career Intelligence",
    page_icon=str(ICON_PATH) if ICON_PATH.exists() else (str(LOGO_PATH) if LOGO_PATH.exists() else "💼"),
    layout="wide",
    initial_sidebar_state="expanded",
)

# Streamlit puts st.logo in stSidebarHeader inside the scrolling sidebar.
# The CSS below makes that header sticky, while the rest scrolls normally.
if LOGO_PATH.is_file():
    st.logo(
        str(LOGO_PATH),
        size="large",
        icon_image=str(ICON_PATH) if ICON_PATH.is_file() else None,
    )

st.markdown(
    """
    <style>
    :root {
        --ja-bg: #f4f3ed;
        --ja-card: #ffffff;
        --ja-ink: #2B2E47;
        --ja-muted: #858796;
        --ja-border: #ececf1;
        --ja-purple: #8A79FC;
        --ja-blue: #77b9ee;
        --ja-teal: #55b9a6;
        --ja-orange: #f2b66d;
        --ja-red: #ed8d91;
    }
    [data-testid="stAppViewContainer"] { background: var(--ja-bg); color: var(--ja-ink); }
    [data-testid="stHeader"] { background: rgba(244,243,237,.92); }
    [data-testid="stSidebar"] {
        background: #ffffff;
        border-right: 1px solid var(--ja-border);
    }
    /* PIN THE BRAND HEADER: st.logo() lives in stSidebarHeader, but that
       header is INSIDE Streamlit's scrollable stSidebarContent.  Setting
       position:sticky on the actual header keeps the logo visible when a
       user scrolls through the long profile/navigation/filter controls. */
    [data-testid="stSidebar"] [data-testid="stSidebarHeader"] {
        position: -webkit-sticky !important;
        position: sticky !important;
        top: 0 !important;
        z-index: 1001 !important;
        background-color: #ffffff !important;
        border-bottom: 1px solid #ececf1;
        box-shadow: 0 5px 12px rgba(43, 46, 71, 0.04);
        margin-bottom: 0.35rem !important;
        min-height: 118px !important;
        padding: 6px 9px 8px !important;
        box-sizing: border-box !important;
    }
    /* Larger JobAvenir wordmark (logo remains fixed with the pinned header).
       The max-width rule prevents overflow on narrower sidebar layouts. */
    [data-testid="stSidebar"] [data-testid="stSidebarHeader"] img {
        width: 310px !important;
        min-width: min(278px, 100%) !important;
        max-width: calc(100% - 10px) !important;
        height: auto !important;
        max-height: 116px !important;
        object-fit: contain !important;
        object-position: left center !important;
    }
    [data-testid="stSidebar"] [data-testid="stSidebarHeader"] [data-testid="stLogo"],
    [data-testid="stSidebar"] [data-testid="stSidebarHeader"] [data-testid="stLogo"] > div {
        width: 100% !important;
        max-width: 315px !important;
        height: auto !important;
        max-height: none !important;
    }
    [data-testid="stSidebar"] [data-testid="stSidebarHeader"] a:has(img) {
        width: 100% !important;
        height: auto !important;
        display: flex !important;
        align-items: center !important;
    }

    /* The sidebar content still scrolls; do not make the entire sidebar fixed.
       The header is sticky only within this one scroll container. */
    [data-testid="stSidebar"] [data-testid="stSidebarContent"] {
        overflow-y: auto !important;
        overflow-x: hidden !important;
        scrollbar-width: thin;
        scrollbar-color: #d9d6f7 #ffffff;
        overscroll-behavior-y: contain;
    }
    [data-testid="stSidebar"] [data-testid="stSidebarUserContent"] {
        padding-top: 0 !important;
    }
    /* Compact profile and navigation spacing: only affects the sidebar. */
    [data-testid="stSidebar"] [data-testid="stSidebarUserContent"]
    [data-testid="stVerticalBlock"] {
        gap: 0.65rem !important;
    }
    [data-testid="stSidebar"] hr {
        margin-top: 0.65rem !important;
        margin-bottom: 0.65rem !important;
    }
    [data-testid="stSidebar"] [data-testid="stRadio"] label {
        padding: 0.20rem 0.1rem !important;
    }
    [data-testid="stSidebar"] [data-testid="stSelectbox"] {
        margin-bottom: 0.05rem !important;
    }

    /* ======================================================================
       JOBAVENIR TOP NAVIGATION — embedded visually in the existing Streamlit
       top bar, not a floating card below the bar. The Dashboard and account
       buttons share one fixed row. Right padding leaves Deploy/menu accessible.
       ====================================================================== */
    [data-testid="stHeader"] {
        height: 4.15rem !important;
        background: #ffffff !important;
        border-bottom: 1px solid #e8e7ef !important;
        box-shadow: 0 1px 10px rgba(43,46,71,.035) !important;
        z-index: 20 !important;
    }
    .st-key-ja_pinned_main_header {
        position: fixed !important;
        inset: auto !important;
        top: 0 !important;
        left: 23.5rem !important;
        right: 10.5rem !important;
        /* Streamlit assigns width:100% to container elements. Without
           overriding that rule, the fixed nav overflows off the right edge,
           clipping the Log in and Sign up buttons. */
        width: auto !important;
        max-width: none !important;
        min-width: 0 !important;
        height: 4.05rem !important;
        min-height: 4.05rem !important;
        max-height: 4.05rem !important;
        margin: 0 !important;
        padding: .48rem .9rem !important;
        border: 0 !important;
        border-radius: 0 !important;
        box-shadow: none !important;
        background: #ffffff !important;
        opacity: 1 !important;
        visibility: visible !important;
        transform: none !important;
        z-index: 10000 !important;
        box-sizing: border-box !important;
        pointer-events: auto !important;
        display: flex !important;
        align-items: center !important;
        overflow: visible !important;
    }
    .st-key-ja_pinned_main_header > div,
    .st-key-ja_pinned_main_header [data-testid="stVerticalBlock"] {
        width: 100% !important;
        min-width: 0 !important;
    }
    .st-key-ja_pinned_main_header [data-testid="stHorizontalBlock"] {
        width: 100% !important;
        max-width: 100% !important;
        min-width: 0 !important;
        align-items: center !important;
        gap: .65rem !important;
    }
    .st-key-ja_pinned_main_header [data-testid="stColumn"] {
        min-width: 0 !important;
        max-width: 100% !important;
    }
    .st-key-ja_pinned_main_header [data-testid="stButton"] button {
        font-size: .86rem !important;
        font-weight: 700 !important;
        min-height: 2.45rem !important;
        padding: .40rem 1rem !important;
        border-radius: 10px !important;
        white-space: nowrap !important;
        box-shadow: none !important;
    }
    /* Dashboard is the left-hand navigation control rather than a heading. */
    .st-key-ja_pinned_main_header .st-key-ja_nav_dashboard button {
        font-weight: 760 !important;
        min-width: 8rem !important;
    }
    /* Account actions remain on the right without covering Deploy/menu. */
    .st-key-ja_pinned_main_header .st-key-ja_header_login button,
    .st-key-ja_pinned_main_header .st-key-ja_header_signup button {
        width: 100% !important;
    }
    /* Navbar controls: use JobAvenir's navy/lavender palette. Keep the
       typography white on primary buttons (including Streamlit's nested p),
       and preserve strong contrast on the white outlined Log in button. */
    .st-key-ja_pinned_main_header .st-key-ja_nav_dashboard button,
    .st-key-ja_pinned_main_header .st-key-ja_header_signup button,
    .st-key-ja_pinned_main_header .st-key-ja_header_profile button {
        background: #8A79FC !important;
        color: #ffffff !important;
        border: 1px solid #8A79FC !important;
        box-shadow: 0 2px 5px rgba(102, 88, 189, .10) !important;
    }
    .st-key-ja_pinned_main_header .st-key-ja_nav_dashboard button *,
    .st-key-ja_pinned_main_header .st-key-ja_header_signup button *,
    .st-key-ja_pinned_main_header .st-key-ja_header_profile button * {
        color: #ffffff !important;
        opacity: 1 !important;
    }
    .st-key-ja_pinned_main_header .st-key-ja_nav_dashboard button:hover,
    .st-key-ja_pinned_main_header .st-key-ja_header_signup button:hover,
    .st-key-ja_pinned_main_header .st-key-ja_header_profile button:hover {
        background: #6658BD !important;
        border-color: #6658BD !important;
        color: #ffffff !important;
    }
    .st-key-ja_pinned_main_header .st-key-ja_header_login button,
    .st-key-ja_pinned_main_header .st-key-ja_header_logout button {
        background: #ffffff !important;
        color: #2B2E47 !important;
        border: 1px solid #d9d7e6 !important;
    }
    .st-key-ja_pinned_main_header .st-key-ja_header_login button *,
    .st-key-ja_pinned_main_header .st-key-ja_header_logout button * {
        color: #2B2E47 !important;
        opacity: 1 !important;
    }
    .st-key-ja_pinned_main_header .st-key-ja_header_login button:hover,
    .st-key-ja_pinned_main_header .st-key-ja_header_logout button:hover {
        background: #f4f1ff !important;
        border-color: #8A79FC !important;
        color: #2B2E47 !important;
    }
    /* Navbar alignment adjustment: move Dashboard a little left and
       vertically center all three controls in Streamlit's top toolbar.
       These are visual-only changes; click handlers remain unchanged. */
    .st-key-ja_pinned_main_header .st-key-ja_nav_dashboard button {
        transform: translate(-5rem, .38rem) !important;
    }
    .st-key-ja_pinned_main_header .st-key-ja_header_login button,
    .st-key-ja_pinned_main_header .st-key-ja_header_signup button,
    .st-key-ja_pinned_main_header .st-key-ja_header_profile button,
    .st-key-ja_pinned_main_header .st-key-ja_header_logout button {
        transform: translateY(.38rem) !important;
    }
    /* Keep buttons centered and avoid crowding on smaller displays. */
    @media (max-width: 1150px) {
        .st-key-ja_pinned_main_header .st-key-ja_nav_dashboard button {
            transform: translate(-.70rem, .26rem) !important;
        }
        .st-key-ja_pinned_main_header .st-key-ja_header_login button,
        .st-key-ja_pinned_main_header .st-key-ja_header_signup button,
        .st-key-ja_pinned_main_header .st-key-ja_header_profile button,
        .st-key-ja_pinned_main_header .st-key-ja_header_logout button {
            transform: translateY(.26rem) !important;
        }
    }
    @media (max-width: 780px) {
        .st-key-ja_pinned_main_header .st-key-ja_nav_dashboard button {
            transform: translate(-.18rem, .15rem) !important;
        }
        .st-key-ja_pinned_main_header .st-key-ja_header_login button,
        .st-key-ja_pinned_main_header .st-key-ja_header_signup button,
        .st-key-ja_pinned_main_header .st-key-ja_header_profile button,
        .st-key-ja_pinned_main_header .st-key-ja_header_logout button {
            transform: translateY(.15rem) !important;
        }
    }

    .st-key-ja_pinned_main_header .st-key-ja_nav_dashboard button:focus-visible,
    .st-key-ja_pinned_main_header .st-key-ja_header_login button:focus-visible,
    .st-key-ja_pinned_main_header .st-key-ja_header_signup button:focus-visible,
    .st-key-ja_pinned_main_header .st-key-ja_header_profile button:focus-visible,
    .st-key-ja_pinned_main_header .st-key-ja_header_logout button:focus-visible {
        outline: 3px solid #c6baff !important;
        outline-offset: 2px !important;
    }

    /* The earlier 148px spacer created a second blank header area. */
    .st-key-ja_topbar_spacer { display: none !important; }
    /* Collapsed sidebar (Streamlit 1.67+ uses data-collapsed on the sidebar).
       Leave room on the left for BOTH the small JobAvenir icon and the
       built-in 'Expand sidebar' arrow. Never cover the expand control with
       the fixed navigation bar. Old aria-expanded fallback included. */
    body:has([data-testid="stSidebar"][data-collapsed="true"])
      .st-key-ja_pinned_main_header,
    body:has([data-testid="stSidebar"][aria-expanded="false"])
      .st-key-ja_pinned_main_header {
        left: 7.65rem !important;
    }

    /* The Dashboard button should never slide off-screen when collapsed. */
    body:has([data-testid="stSidebar"][data-collapsed="true"])
      .st-key-ja_pinned_main_header .st-key-ja_nav_dashboard button,
    body:has([data-testid="stSidebar"][aria-expanded="false"])
      .st-key-ja_pinned_main_header .st-key-ja_nav_dashboard button {
        transform: translate(0rem, .38rem) !important;
    }

    /* Keep Streamlit's built-in show-sidebar control usable. */
    [data-testid="stSidebarCollapsedControl"] {
        position: relative !important;
        z-index: 10020 !important;
        visibility: visible !important;
        pointer-events: auto !important;
    }
    @media (max-width: 1150px) {
        .st-key-ja_pinned_main_header {
            left: 21rem !important;
            right: 8.5rem !important;
            padding: .42rem .45rem !important;
        }
        .st-key-ja_pinned_main_header [data-testid="stButton"] button {
            font-size: .77rem !important;
            padding: .35rem .55rem !important;
        }
        body:has([data-testid="stSidebar"][data-collapsed="true"])
          .st-key-ja_pinned_main_header,
        body:has([data-testid="stSidebar"][aria-expanded="false"])
          .st-key-ja_pinned_main_header {
            left: 7.0rem !important;
        }
    }
    @media (max-width: 780px) {
        /* The sidebar is an overlay in narrow Streamlit layouts. */
        .st-key-ja_pinned_main_header {
            left: 3.4rem !important;
            right: 7.0rem !important;
            padding: .32rem .25rem !important;
        }
        .st-key-ja_pinned_main_header [data-testid="stHorizontalBlock"] {
            gap: .30rem !important;
        }
        .st-key-ja_pinned_main_header [data-testid="stButton"] button {
            font-size: .70rem !important;
            min-height: 2.1rem !important;
            padding: .22rem .35rem !important;
        }
        .st-key-ja_pinned_main_header .st-key-ja_nav_dashboard button {
            min-width: 5.4rem !important;
        }
    }

    /* Reduced the blank area below the fixed navigation bar. The dashboard
       introduction card now sits closer to the top without changing the
       fixed navigation, sidebar, or any application logic. */
    [data-testid="stMain"] .block-container {
        max-width: 1600px;
        padding-top: 3.00rem !important;
        padding-bottom: 2.5rem;
    }
    h1, h2, h3, h4 { color: var(--ja-ink); letter-spacing: -.025em; }
    h1 { font-size: 2.05rem !important; font-weight: 760 !important; }
    h2 { font-size: 1.45rem !important; font-weight: 720 !important; }
    h3 { font-size: 1.08rem !important; font-weight: 700 !important; }
    p, label, .stCaption { color: var(--ja-muted); }
    [data-testid="stMetric"] {
        background: var(--ja-card);
        border: 1px solid var(--ja-border);
        border-radius: 16px;
        padding: 15px 17px;
        box-shadow: 0 3px 14px rgba(32, 35, 55, .035);
        min-height: 124px;
    }
    [data-testid="stMetricLabel"] {
        color: #727484 !important;
        font-size: .80rem !important;
        line-height: 1.3 !important;
        min-height: 2.15rem;
        width: 100% !important;
        overflow: visible !important;
        white-space: normal !important;
    }
    [data-testid="stMetricLabel"] > div,
    [data-testid="stMetricLabel"] p,
    [data-testid="stMetricLabel"] [data-testid="stMarkdownContainer"] {
        overflow: visible !important;
        white-space: normal !important;
        text-overflow: clip !important;
        overflow-wrap: break-word !important;
        line-height: 1.3 !important;
    }
    [data-testid="stMetricValue"] { color: #272837 !important; font-weight: 760 !important; }
    [data-testid="stMetricDelta"] { font-size: .76rem !important; }
    div[data-testid="stVerticalBlockBorderWrapper"] {
        background: var(--ja-card);
        border: 1px solid var(--ja-border);
        border-radius: 16px;
        box-shadow: 0 3px 14px rgba(32, 35, 55, .035);
    }
    /* Equal-height cards for the Geographic eligibility and Annual salary
       charts. Both charts are 380 px high; the matched card minimum prevents
       an uneven bottom edge when labels wrap or filters change. */
    .st-key-ja_geo_overview,
    .st-key-ja_salary_overview {
        min-height: 475px !important;
        box-sizing: border-box !important;
    }
    div[data-testid="stDataFrame"] { border: 1px solid var(--ja-border); border-radius: 12px; overflow: hidden; }
    div[data-testid="stTabs"] button { font-weight: 650; }
    .ja-brand {
        font-size: 1.42rem; font-weight: 850; letter-spacing: -.04em;
        color: var(--ja-ink); margin: 0 0 .15rem 0;
    }
    .ja-brand span { color: var(--ja-purple); }
    .ja-subbrand { color: #9697a4; font-size: .76rem; margin-bottom: 1rem; }
    .ja-avatar {
        width: 66px; height: 66px; border-radius: 50%;
        display: flex; align-items: center; justify-content: center;
        margin: .10rem auto .35rem auto;
        background: linear-gradient(135deg, #eeeaff, #e4f5f1);
        color: #6658BD; font-size: 1.35rem; font-weight: 800;
        border: 3px solid #fff; box-shadow: 0 3px 14px rgba(30,30,50,.09);
    }
    .ja-profile-name { text-align: center; font-size: 1rem; font-weight: 760; color: var(--ja-ink); }
    .ja-welcome-caption {
        text-align: center;
        color: #a0a1b0;
        font-size: 0.86rem;
        line-height: 1.6;
        max-width: 260px;
        margin: 0.25rem auto 0.45rem;
    }
    .ja-profile-role { text-align: center; font-size: .76rem; color: #898a98; margin-top: .15rem; }
    .ja-nav-label {
        font-size: .7rem; font-weight: 800; color: #a0a1ad;
        letter-spacing: .12em; text-transform: uppercase; margin: .45rem 0 .15rem 0;
    }
    .ja-hero {
        background: linear-gradient(110deg, #ffffff 0%, #f4f0ff 65%, #edf8f6 100%);
        border: 1px solid #ebe8f5; border-radius: 20px;
        padding: 22px 25px; margin-bottom: 1.1rem;
        box-shadow: 0 4px 18px rgba(40,40,70,.035);
    }
    .ja-eyebrow { color: var(--ja-purple); font-size: .72rem; font-weight: 800; letter-spacing: .13em; text-transform: uppercase; }
    .ja-hero-title { color: var(--ja-ink); font-size: 1.85rem; line-height: 1.15; font-weight: 850; margin: .3rem 0 .45rem 0; }
    .ja-hero-copy { color: #777988; font-size: .93rem; margin: 0; }
    .ja-section-note {
        border-left: 3px solid var(--ja-purple); background: #f8f7ff;
        color: #777889; padding: .65rem .85rem; border-radius: 0 10px 10px 0;
        font-size: .82rem; margin: .45rem 0 1rem 0;
    }
    .ja-job-title { font-size: .94rem; font-weight: 760; color: #292a38; line-height: 1.3; }
    /* JobAvenir recent-posting cards: compact lavender surfaces that lift on hover.
       One CSS grid contains all three cards, so they automatically have equal
       height without imposing a tall fixed-size blank area. */
    .ja-latest-job-grid {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        align-items: stretch;
        gap: 20px;
        padding: 7px 4px 14px;
    }
    .ja-latest-job-card {
        min-width: 0;
        padding: 21px 21px 19px;
        display: flex;
        flex-direction: column;
        gap: 16px;
        border: 1px solid #ddd7ff;
        border-radius: 20px;
        background: linear-gradient(148deg, #fdfcff 0%, #f8f6ff 100%);
        box-shadow: 0 5px 17px rgba(75, 61, 151, .08);
        box-sizing: border-box;
        position: relative;
        isolation: isolate;
        transition: transform .22s ease, box-shadow .22s ease,
                    border-color .22s ease, background .22s ease;
    }
    .ja-latest-job-card:hover,
    .ja-latest-job-card:focus-within {
        transform: translateY(-8px) scale(1.012);
        border-color: #a79aff;
        background: linear-gradient(148deg, #faf9ff 0%, #f3f0ff 100%);
        box-shadow: 0 19px 38px rgba(92, 76, 175, .21);
        z-index: 2;
    }
    .ja-latest-job-content {
        display: flex;
        flex-direction: column;
        align-items: flex-start;
        gap: .53rem;
        min-width: 0;
    }
    .ja-latest-job-card .ja-job-title {
        color: #2B2E47;
        font-size: 1.05rem;
        line-height: 1.34;
        font-weight: 790;
        overflow-wrap: anywhere;
    }
    .ja-latest-job-card .ja-company {
        margin-top: 0;
        color: #6a6783;
        font-size: .88rem;
        overflow-wrap: anywhere;
    }
    .ja-latest-job-card .ja-latest-role { margin-top: .1rem; }
    .ja-latest-job-card .ja-chip {
        margin: 0;
        background: #e5deff;
        color: #6658BD;
        padding: .28rem .65rem;
    }
    .ja-latest-job-card .ja-latest-geo,
    .ja-latest-job-card .ja-latest-salary {
        color: #676b80;
        font-size: .84rem;
        line-height: 1.48;
        overflow-wrap: anywhere;
    }
    .ja-latest-apply {
        margin-top: auto;
        flex: 0 0 auto;
        min-height: 47px;
        display: flex;
        align-items: center;
        justify-content: center;
        padding: 11px 12px;
        border: 1px solid #c9bfff;
        border-radius: 12px;
        background: #ffffff;
        color: #5848bc !important;
        font-size: .93rem;
        font-weight: 750;
        text-decoration: none !important;
        box-sizing: border-box;
        text-align: center;
        transition: background .2s ease, border-color .2s ease,
                    color .2s ease, box-shadow .2s ease;
    }
    .ja-latest-job-card:hover .ja-latest-apply:not(.ja-latest-apply-disabled),
    .ja-latest-apply:hover,
    .ja-latest-apply:focus-visible {
        background: #8A79FC;
        border-color: #8A79FC;
        color: #ffffff !important;
        box-shadow: 0 5px 14px rgba(138, 121, 252, .26);
    }
    .ja-latest-apply:focus-visible { outline: 3px solid #5446b7; outline-offset: 3px; }
    .ja-latest-apply-disabled,
    .ja-latest-job-card:hover .ja-latest-apply-disabled {
        color: #9793ac !important;
        background: #f5f3fa !important;
        border-color: #e2deeb !important;
        box-shadow: none !important;
        cursor: not-allowed;
    }
    @media (max-width: 1100px) {
        .ja-latest-job-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    }
    @media (max-width: 680px) {
        .ja-latest-job-grid { grid-template-columns: minmax(0, 1fr); gap: 14px; }
        .ja-latest-job-card { padding: 18px; }
    }
    @media (prefers-reduced-motion: reduce) {
        .ja-latest-job-card, .ja-latest-apply { transition: none !important; }
        .ja-latest-job-card:hover, .ja-latest-job-card:focus-within {
            transform: none !important;
        }
    }
    .ja-company { font-size: .79rem; color: #777989; margin-top: .22rem; }
    .ja-chip {
        display: inline-block; border-radius: 999px; padding: .2rem .55rem;
        background: #f0edff; color: #6658BD; font-size: .68rem; font-weight: 700;
        margin: .35rem .18rem .1rem 0;
    }
    .ja-pill {
        display: inline-block; border-radius: 999px; padding: .25rem .65rem;
        background: #edf8f4; color: #318c78; font-size: .72rem; font-weight: 750;
    }
    .ja-right-title { font-size: .95rem; font-weight: 800; color: #292a38; margin-bottom: .35rem; }
    .ja-muted { color: #898a98; font-size: .76rem; }
    .ja-source {
        color: #858695; font-size: .75rem; line-height: 1.55;
        border-top: 1px solid #e7e6ed; padding-top: 1rem; margin-top: 2rem;
    }
    .stButton button, .stDownloadButton button, .stLinkButton a {
        border-radius: 10px !important; font-weight: 650 !important;
    }
    /* Contrast fixes: earlier screenshots showed almost-white headings on a
       light background when a dark user theme was active. */
    [data-testid="stMain"] h1,
    [data-testid="stMain"] h2,
    [data-testid="stMain"] h3,
    [data-testid="stMain"] h4,
    [data-testid="stMain"] [data-testid="stMarkdownContainer"] h1,
    [data-testid="stMain"] [data-testid="stMarkdownContainer"] h2,
    [data-testid="stMain"] [data-testid="stMarkdownContainer"] h3,
    [data-testid="stMain"] [data-testid="stMarkdownContainer"] h4 {
        color: #2B2E47 !important;
    }
    [data-testid="stMain"] [data-testid="stCaptionContainer"] {
        color: #697084 !important;
    }
    [data-testid="stMain"] p,
    [data-testid="stMain"] label,
    [data-testid="stMain"] .stMarkdown {
        color: #414657;
    }
    /* A clear card for the chart canvas in each of the four overview panels. */
    [data-testid="stPlotlyChart"] {
        background: #ffffff;
        border-radius: 12px;
        overflow: hidden;
    }
    [data-testid="stSidebar"] [data-testid="stRadio"] label {
        padding: .36rem .15rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# =============================================================================
# MYSQL CONNECTION
# =============================================================================
def get_mysql_connection():
    """Connect using the existing .streamlit/secrets.toml configuration."""
    try:
        _settings = st.secrets["connections"]["mysql"]
    except Exception:
        st.error("MySQL settings were not found.")
        st.markdown(
            "Create **`.streamlit/secrets.toml`** inside the JobAvenir project folder "
            "and add your own local MySQL credentials."
        )
        st.code(
            '[connections.mysql]\n'
            'dialect = "mysql"\n'
            'driver = "pymysql"\n'
            'host = "127.0.0.1"\n'
            'port = 3306\n'
            'database = "jobavenir_db"\n'
            'username = "YOUR_MYSQL_USERNAME"\n'
            'password = "YOUR_MYSQL_PASSWORD"',
            language="toml",
        )
        st.info("Do not put your password in this Python file or commit secrets.toml to GitHub.")
        st.stop()

    try:
        return st.connection("mysql", type="sql")
    except Exception as exc:
        st.error(
            "Could not connect to MySQL. Check that MySQL Server is running, "
            "the port is correct (3306 for standard MySQL; MAMP may use 8889), "
            "and the credentials point to jobavenir_db."
        )
        st.caption(f"Connection error: {type(exc).__name__}")
        st.stop()


connection = get_mysql_connection()


# =============================================================================
# TEAMMATE LOGIN INTEGRATION HOOKS
# The temporary Sign In / Register page and standalone password-form code have
# been removed. The teammate responsible for authentication can populate the
# session-state key below ONLY after validating the signed-in user. Until then,
# JobAvenir remains in public/anonymous browsing mode.
# =============================================================================
current_user = st.session_state.get("ja_current_user")
if not isinstance(current_user, dict) or not current_user.get("user_id"):
    current_user = None


def logout() -> None:
    # Used only once the teammate integrates a verified account session.
    st.session_state.pop("ja_current_user", None)
    st.session_state.pop("ja_authenticated_user_id", None)
    st.session_state.pop("ja_page", None)
    st.cache_data.clear()
    st.rerun()


def clear_profile_cache() -> None:
    load_profile_data.clear()
    st.cache_data.clear()


def query_df(sql: str, params: Optional[dict] = None) -> pd.DataFrame:
    """Read a dataframe from MySQL through Streamlit's SQL connection."""
    if params:
        return connection.query(sql, params=params, ttl=300)
    return connection.query(sql, ttl=300)


# =============================================================================
# DATA HELPERS
# =============================================================================
def classify_geo(value: object) -> str:
    geo = str(value or "").strip()
    if not geo or geo.lower() in {"nan", "none", "not specified"}:
        return "Not specified"
    if geo.lower() == "anywhere":
        return "Anywhere"
    has_usa = bool(re.search(r"\bUSA\b", geo, flags=re.IGNORECASE))
    if has_usa and geo.upper() == "USA":
        return "USA"
    if has_usa:
        return "USA + other regions"
    return "Other eligibility"


def is_us_eligible(value: object) -> bool:
    geo = str(value or "").strip()
    return bool(re.search(r"\bUSA\b", geo, flags=re.IGNORECASE)) or geo.lower() == "anywhere"


def format_salary(row: pd.Series) -> str:
    low = row.get("salary_min")
    high = row.get("salary_max")
    currency = str(row.get("salary_currency") or "").strip()
    period = str(row.get("salary_period") or "").strip()

    if pd.isna(low) and pd.isna(high):
        return "Not listed"
    if pd.isna(low):
        amount = f"Up to {float(high):,.0f}"
    elif pd.isna(high):
        amount = f"From {float(low):,.0f}"
    else:
        amount = f"{float(low):,.0f}–{float(high):,.0f}"

    suffix = f" {currency}" if currency and currency.lower() != "nan" else ""
    suffix += f" / {period}" if period and period.lower() != "nan" else ""
    return amount + suffix


def initials(name: object) -> str:
    words = [part for part in str(name or "").split() if part]
    if not words:
        return "JA"
    return "".join(word[0].upper() for word in words[:2])


def style_figure(fig, height: int = 390):
    """Keep all MySQL-backed charts legible against the light dashboard."""
    fig.update_layout(
        template="plotly_white",
        height=height,
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        font=dict(family="Arial, sans-serif", color="#414657", size=13),
        margin=dict(l=24, r=26, t=28, b=48),
        legend_title_text="",
        hoverlabel=dict(font_size=13),
    )
    fig.update_xaxes(showgrid=True, gridcolor="#eff0f6", zeroline=False,
                     tickfont=dict(size=12, color="#414657"), automargin=True)
    fig.update_yaxes(showgrid=False, zeroline=False,
                     tickfont=dict(size=12, color="#414657"), automargin=True)
    return fig


# =============================================================================
# LOAD DATABASE CONTENT
# =============================================================================
@st.cache_data(ttl=300, show_spinner="Loading JobAvenir data from MySQL...")
def load_database():
    counts = query_df(
        """
        SELECT
            DATABASE() AS database_name,
            (SELECT COUNT(*) FROM job_postings) AS total_jobs,
            (SELECT COUNT(DISTINCT company_id)
               FROM job_postings WHERE company_id IS NOT NULL) AS total_companies,
            (SELECT COUNT(DISTINCT skill_id) FROM job_skills) AS unique_job_skills,
            (SELECT COUNT(*) FROM skills) AS total_skill_catalog,
            (SELECT COUNT(*) FROM occupations) AS total_occupations,
            (SELECT COUNT(*) FROM job_skills) AS job_skill_links,
            (SELECT COUNT(*) FROM job_postings
               WHERE job_url IS NOT NULL AND TRIM(job_url) <> '') AS postings_with_url,
            (SELECT COUNT(*) FROM job_postings
               WHERE job_geo LIKE '%USA%' OR LOWER(TRIM(job_geo)) = 'anywhere') AS us_eligible_jobs,
            (SELECT MAX(published_at) FROM job_postings) AS latest_published,
            YEAR(CURDATE()) AS report_year,
            MONTHNAME(CURDATE()) AS report_month,
            (SELECT COUNT(*) FROM job_postings
               WHERE published_at >= MAKEDATE(YEAR(CURDATE()), 1)
                 AND published_at < MAKEDATE(YEAR(CURDATE()) + 1, 1)
            ) AS postings_published_this_year,
            (SELECT COUNT(*) FROM job_postings
               WHERE published_at >= DATE_SUB(CURDATE(), INTERVAL (DAYOFMONTH(CURDATE()) - 1) DAY)
                 AND published_at < DATE_ADD(LAST_DAY(CURDATE()), INTERVAL 1 DAY)
            ) AS postings_published_this_month
        """
    )

    jobs = query_df(
        """
        SELECT
            p.job_id,
            p.job_title,
            COALESCE(c.company_name, 'Company not listed') AS company_name,
            p.role_category,
            p.job_geo,
            p.job_level,
            p.job_industry,
            p.published_at,
            p.job_url,
            p.salary_min,
            p.salary_max,
            p.salary_currency,
            p.salary_period,
            p.searched_role,
            p.job_description,
            p.last_seen_at
        FROM job_postings p
        LEFT JOIN companies c ON c.company_id = p.company_id
        ORDER BY COALESCE(p.published_at, p.last_seen_at) DESC
        """
    )

    job_skill_links = query_df(
        """
        SELECT js.job_id, js.skill_id, s.skill_name, s.skill_category
        FROM job_skills js
        JOIN skills s ON s.skill_id = js.skill_id
        ORDER BY s.skill_name
        """
    )

    market_demand = query_df(
        """
        SELECT role_category, skill_name, postings_with_skill,
               total_role_postings, demand_percentage
        FROM market_skill_demand
        ORDER BY role_category, postings_with_skill DESC
        """
    )

    occupations = query_df(
        """
        SELECT occupation_id, occupation_title
        FROM occupations
        ORDER BY occupation_title, occupation_id
        """
    )

    demo_users = query_df(
        """
        SELECT u.user_id, u.display_name, u.target_occupation_id,
               o.occupation_title AS target_occupation
        FROM app_users u
        LEFT JOIN occupations o ON o.occupation_id = u.target_occupation_id
        WHERE u.is_demo = 1
        ORDER BY u.display_name
        """
    )

    companies = query_df(
        """
        SELECT c.company_id, c.company_name,
               COUNT(p.job_id) AS posting_count,
               SUM(CASE WHEN p.job_url IS NOT NULL AND TRIM(p.job_url) <> ''
                        THEN 1 ELSE 0 END) AS postings_with_links,
               SUM(CASE WHEN p.published_at >= MAKEDATE(YEAR(CURDATE()), 1)
                          AND p.published_at < MAKEDATE(YEAR(CURDATE()) + 1, 1)
                        THEN 1 ELSE 0 END) AS postings_published_this_year,
               SUM(CASE WHEN p.published_at >= DATE_SUB(CURDATE(), INTERVAL (DAYOFMONTH(CURDATE()) - 1) DAY)
                          AND p.published_at < DATE_ADD(LAST_DAY(CURDATE()), INTERVAL 1 DAY)
                        THEN 1 ELSE 0 END) AS postings_published_this_month
        FROM companies c
        LEFT JOIN job_postings p ON p.company_id = c.company_id
        GROUP BY c.company_id, c.company_name
        ORDER BY posting_count DESC, c.company_name
        """
    )

    if not jobs.empty:
        jobs["job_geo"] = jobs["job_geo"].fillna("Not specified").astype(str).str.strip()
        jobs["job_url"] = jobs["job_url"].fillna("").astype(str).str.strip()
        jobs["job_url"] = jobs["job_url"].apply(
            lambda value: value if value.lower().startswith(("https://", "http://")) else ""
        )
        jobs["job_level"] = jobs["job_level"].fillna("Not specified").astype(str)
        jobs["salary_min"] = pd.to_numeric(jobs["salary_min"], errors="coerce")
        jobs["salary_max"] = pd.to_numeric(jobs["salary_max"], errors="coerce")
        jobs["salary_midpoint"] = jobs[["salary_min", "salary_max"]].mean(axis=1)
        jobs["published_at"] = pd.to_datetime(jobs["published_at"], errors="coerce")
        jobs["last_seen_at"] = pd.to_datetime(jobs["last_seen_at"], errors="coerce")
        jobs["geo_group"] = jobs["job_geo"].apply(classify_geo)
        jobs["us_eligible"] = jobs["job_geo"].apply(is_us_eligible)
        jobs["salary_display"] = jobs.apply(format_salary, axis=1)
    else:
        empty_columns = {
            "job_geo": "object",
            "job_url": "object",
            "job_level": "object",
            "salary_min": "float64",
            "salary_max": "float64",
            "salary_midpoint": "float64",
            "published_at": "datetime64[ns]",
            "last_seen_at": "datetime64[ns]",
            "geo_group": "object",
            "us_eligible": "bool",
            "salary_display": "object",
            "skills": "object",
        }
        for column, dtype in empty_columns.items():
            if column not in jobs.columns:
                jobs[column] = pd.Series(dtype=dtype)

    if not job_skill_links.empty and not jobs.empty:
        skills_per_job = (
            job_skill_links.groupby("job_id")["skill_name"]
            .apply(lambda values: ", ".join(sorted(set(values.dropna().astype(str)))))
            .rename("skills")
            .reset_index()
        )
        jobs = jobs.merge(skills_per_job, on="job_id", how="left")
    if "skills" not in jobs.columns:
        jobs["skills"] = ""
    jobs["skills"] = jobs["skills"].fillna("")

    return counts, jobs, job_skill_links, market_demand, occupations, demo_users, companies


@st.cache_data(ttl=300, show_spinner=False)
def load_profile_data(user_id: int, occupation_id: str):
    user_skills = query_df(
        """
        SELECT us.skill_id, s.skill_name, s.skill_category, us.proficiency, us.added_at
        FROM user_skills us
        JOIN skills s ON s.skill_id = us.skill_id
        WHERE us.user_id = :user_id
        ORDER BY s.skill_category, s.skill_name
        """,
        params={"user_id": int(user_id)},
    )

    target_skills = query_df(
        """
        SELECT os.skill_id, os.skill_name, os.skill_category,
               os.importance, os.skill_level, os.hot_technology, os.in_demand,
               us.proficiency,
               COALESCE(market.postings_mentioning, 0) AS postings_mentioning
        FROM occupation_skills os
        LEFT JOIN user_skills us
          ON us.user_id = :user_id AND us.skill_id = os.skill_id
        LEFT JOIN (
            SELECT skill_id, COUNT(DISTINCT job_id) AS postings_mentioning
            FROM job_skills
            GROUP BY skill_id
        ) market ON market.skill_id = os.skill_id
        WHERE os.occupation_id = :occupation_id
          AND (
              (os.skill_category = 'Technology' AND COALESCE(os.in_demand, 0) = 1)
              OR (os.skill_category IN ('Essential', 'Transferable') AND os.importance >= 3.5)
          )
        ORDER BY (us.skill_id IS NULL) DESC,
                 postings_mentioning DESC,
                 os.importance DESC,
                 os.skill_name
        """,
        params={"user_id": int(user_id), "occupation_id": str(occupation_id)},
    )
    return user_skills, target_skills


try:
    counts, jobs, job_skill_links, market_demand, occupations, demo_users, companies = load_database()
except Exception as exc:
    st.error(
        "The app connected to MySQL, but one of the expected JobAvenir tables or views "
        "could not be read. Confirm that the latest database scripts have been executed "
        "and that market_skill_demand and occupation_skills exist."
    )
    st.caption(f"Database query error: {type(exc).__name__}")
    st.stop()


# =============================================================================
# SIDEBAR — PROFILE, NAVIGATION, FILTERS
# =============================================================================
page_names = [
    "Dashboard",
    "Explore Jobs",
    "Skill Insights",
    "Companies",
    "Profile Analysis",
]
if current_user is not None:
    page_names.append("My Profile")
if st.session_state.get("ja_page") not in page_names:
    st.session_state.pop("ja_page", None)

all_roles = sorted(jobs["role_category"].dropna().astype(str).unique().tolist()) if not jobs.empty else []
default_roles = [role for role in all_roles if role.lower() not in {"non-tech", "other"}]
if not default_roles:
    default_roles = all_roles

with st.sidebar:
    # Show the authenticated account automatically; there is no user switcher.
    if current_user is not None:
        selected_profile = pd.Series(current_user)
        selected_user_id = int(current_user["user_id"])
        profile_name = str(current_user["display_name"])
        profile_role = str(current_user["target_occupation"] or "Choose a career goal")
        st.markdown('<div class="ja-nav-label">Signed in</div>', unsafe_allow_html=True)
        st.markdown(
            f'<div class="ja-avatar">{html.escape(initials(profile_name))}</div>'
            f'<div class="ja-profile-name">{html.escape(profile_name)}</div>'
            f'<div class="ja-profile-role">{html.escape(profile_role)}</div>',
            unsafe_allow_html=True,
        )
        if st.button("Sign out", use_container_width=True):
            logout()
    else:
        selected_profile = None
        selected_user_id = None
        st.markdown('<div class="ja-avatar">JA</div><div class="ja-profile-name">Welcome to JobAvenir</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="ja-welcome-caption">'
            'Browse jobs and career insights.<br>'
            'Sign in to save your personal career profile and skills.'
            '</div>',
            unsafe_allow_html=True,
        )
        # Log in / Sign up are reserved for the top navigation bar only.

    st.markdown("---")
    st.markdown('<div class="ja-nav-label">Workspace</div>', unsafe_allow_html=True)
    selected_page = st.radio(
        "Navigation",
        page_names,
        label_visibility="collapsed",
        key="ja_page",
    )

    st.markdown("---")
    st.markdown('<div class="ja-nav-label">Explore the jobs</div>', unsafe_allow_html=True)
    selected_roles = st.multiselect(
        "Job role",
        options=all_roles,
        default=default_roles,
        help="Choose one or more role categories from job_postings.",
    )
    geo_options = [
        "All saved eligibility",
        "U.S.-eligible (USA or Anywhere)",
        "USA explicitly listed",
        "Anywhere",
        "Other regions",
        "Not specified",
    ]
    selected_geo = st.selectbox("Geographic eligibility", geo_options, index=1)
    level_options = sorted(jobs["job_level"].dropna().astype(str).unique().tolist()) if not jobs.empty else []
    selected_levels = st.multiselect("Seniority", level_options, default=level_options)
    keyword = st.text_input("Skill keyword", placeholder="e.g. SQL, Python, AWS")
    search_text = st.text_input("Search job or company", placeholder="e.g. Data Analyst")

    st.markdown("---")
    if st.button("↻ Refresh database data", use_container_width=True):
        st.cache_data.clear()
        st.rerun()
    st.caption("Source: MySQL • jobavenir_db")


# =============================================================================
# GLOBAL FILTERED DATA
# =============================================================================
filtered_jobs = jobs.copy()

if selected_roles:
    filtered_jobs = filtered_jobs[filtered_jobs["role_category"].isin(selected_roles)]
else:
    filtered_jobs = filtered_jobs.iloc[0:0]

if selected_geo == "U.S.-eligible (USA or Anywhere)":
    filtered_jobs = filtered_jobs[filtered_jobs["us_eligible"]]
elif selected_geo == "USA explicitly listed":
    filtered_jobs = filtered_jobs[
        filtered_jobs["job_geo"].str.contains(r"\bUSA\b", case=False, na=False, regex=True)
    ]
elif selected_geo == "Anywhere":
    filtered_jobs = filtered_jobs[filtered_jobs["job_geo"].str.lower().eq("anywhere")]
elif selected_geo == "Other regions":
    filtered_jobs = filtered_jobs[~filtered_jobs["us_eligible"] & filtered_jobs["geo_group"].eq("Other eligibility")]
elif selected_geo == "Not specified":
    filtered_jobs = filtered_jobs[filtered_jobs["geo_group"].eq("Not specified")]

if selected_levels:
    filtered_jobs = filtered_jobs[filtered_jobs["job_level"].isin(selected_levels)]
elif level_options:
    filtered_jobs = filtered_jobs.iloc[0:0]

if keyword.strip():
    filtered_jobs = filtered_jobs[
        filtered_jobs["skills"].str.contains(re.escape(keyword.strip()), case=False, na=False)
    ]

if search_text.strip():
    term = re.escape(search_text.strip())
    mask = (
        filtered_jobs["job_title"].fillna("").str.contains(term, case=False, na=False)
        | filtered_jobs["company_name"].fillna("").str.contains(term, case=False, na=False)
    )
    filtered_jobs = filtered_jobs[mask]

filtered_job_ids = set(filtered_jobs["job_id"].astype(str).tolist()) if not filtered_jobs.empty else set()
filtered_skill_links = (
    job_skill_links[job_skill_links["job_id"].astype(str).isin(filtered_job_ids)].copy()
    if not job_skill_links.empty else job_skill_links.copy()
)

# Selected synthetic profile's skill data
profile_skills = pd.DataFrame()
target_skills = pd.DataFrame()
if selected_user_id is not None and selected_profile is not None and pd.notna(selected_profile["target_occupation_id"]):
    try:
        profile_skills, target_skills = load_profile_data(
            int(selected_user_id), str(selected_profile["target_occupation_id"])
        )
    except Exception as exc:
        st.warning("Profile data could not be loaded. The main job dashboard is still available.")
        st.caption(f"Profile query error: {type(exc).__name__}")


# =============================================================================
# COMMON PRESENTATION HELPERS
# =============================================================================
def show_job_card(job: pd.Series) -> str:
    """Build one safe job-card HTML fragment from the existing MySQL record.

    Cards are returned and placed in ONE CSS grid so all three stretch to the
    tallest card, without a large fixed-height gap. The original listing
    URL is included only when it uses the http(s) scheme.
    """
    title = html.escape(str(job.get("job_title") or "Untitled posting"))
    company = html.escape(str(job.get("company_name") or "Company not listed"))
    role = html.escape(str(job.get("role_category") or "Role not specified"))
    geo = html.escape(str(job.get("job_geo") or "Eligibility not specified"))
    salary = html.escape(str(job.get("salary_display") or "Not listed"))

    original_url = str(job.get("job_url") or "").strip()
    if original_url.startswith(("https://", "http://")):
        safe_url = html.escape(original_url, quote=True)
        action = (
            f'<a class="ja-latest-apply" href="{safe_url}" '
            'target="_blank" rel="noopener noreferrer" '
            'aria-label="View original job posting">View / Apply ↗</a>'
        )
    else:
        action = '<span class="ja-latest-apply ja-latest-apply-disabled">Link not available</span>'

    return (
        '<article class="ja-latest-job-card">'
        '<div class="ja-latest-job-content">'
        f'<div class="ja-job-title" title="{html.escape(title, quote=True)}">{title}</div>'
        f'<div class="ja-company">{company}</div>'
        f'<div class="ja-latest-role"><span class="ja-chip">{role}</span></div>'
        f'<div class="ja-muted ja-latest-geo">🌐 {geo}</div>'
        f'<div class="ja-muted ja-latest-salary">Salary: {salary}</div>'
        '</div>'
        f'{action}'
        '</article>'
    )


def profile_summary():
    if selected_user_id is None or selected_profile is None:
        st.info("Sign in to see your personal career skill analysis.")
        return

    profile_name = str(selected_profile["display_name"])
    target_role = (
        str(selected_profile["target_occupation"])
        if pd.notna(selected_profile["target_occupation"])
        else "No target occupation assigned"
    )
    skill_count = len(profile_skills)
    st.markdown(
        f'<div class="ja-right-title">Profile Analysis</div>'
        f'<div class="ja-muted">Signed-in account · {html.escape(profile_name)}</div>'
        f'<div style="font-size:.85rem;font-weight:750;color:#343545;margin:.5rem 0 .7rem 0">'
        f'{html.escape(target_role)}</div>',
        unsafe_allow_html=True,
    )
    if target_skills.empty:
        st.metric("Skills recorded in profile", f"{skill_count:,}")
        st.info("Choose a target occupation in My Profile to see skill-gap analysis.")
        return

    needed = len(target_skills)
    held = int(target_skills["proficiency"].notna().sum())
    missing = needed - held
    readiness = (held / needed * 100) if needed else 0
    st.metric("Skill coverage", f"{readiness:.0f}%")
    st.progress(min(max(int(round(readiness)), 0), 100), text=f"{held} of {needed} target skills found in profile")
    a, b = st.columns(2)
    a.metric("Skills listed", f"{skill_count:,}")
    b.metric("Target gaps", f"{missing:,}")
    missing_skills = target_skills[target_skills["proficiency"].isna()].copy()
    if not missing_skills.empty:
        st.markdown("**Skills to explore next**")
        for _, row in missing_skills.head(5).iterrows():
            skill = html.escape(str(row["skill_name"]))
            mentions = int(row["postings_mentioning"] or 0)
            st.markdown(
                f'<div style="padding:.35rem 0;border-bottom:1px solid #f0eff4">'
                f'<span style="font-size:.8rem;font-weight:650;color:#383949">{skill}</span>'
                f'<span style="float:right;color:#898a98;font-size:.72rem">{mentions} postings</span></div>',
                unsafe_allow_html=True,
            )
    st.caption("Coverage uses the project rule: In-Demand Technology, or Essential/Transferable importance ≥ 3.5.")


def recommended_jobs() -> pd.DataFrame:
    if filtered_jobs.empty:
        return pd.DataFrame()
    base = filtered_jobs.copy()
    if profile_skills.empty or job_skill_links.empty:
        base["matched_skill_count"] = 0
        base["matched_skills"] = ""
        base["profile_skill_match"] = 0.0
        return base.sort_values("published_at", ascending=False, na_position="last")

    profile_ids = set(profile_skills["skill_id"].astype(int).tolist())
    matches = job_skill_links[
        job_skill_links["job_id"].astype(str).isin(set(base["job_id"].astype(str)))
        & job_skill_links["skill_id"].astype(int).isin(profile_ids)
    ].copy()
    if matches.empty:
        base["matched_skill_count"] = 0
        base["matched_skills"] = ""
    else:
        grouped = matches.groupby("job_id").agg(
            matched_skill_count=("skill_id", "nunique"),
            matched_skills=("skill_name", lambda values: ", ".join(sorted(set(values.astype(str))))),
        ).reset_index()
        base = base.merge(grouped, on="job_id", how="left")
        base["matched_skill_count"] = base["matched_skill_count"].fillna(0).astype(int)
        base["matched_skills"] = base["matched_skills"].fillna("")
    base["profile_skill_match"] = (
        base["matched_skill_count"] / max(len(profile_ids), 1) * 100
    ).round(1)
    return base.sort_values(
        ["matched_skill_count", "published_at"],
        ascending=[False, False],
        na_position="last",
    )


# =============================================================================
# STICKY MAIN HEADER — PAGE TITLE, SIGN-IN, SIGN-UP
# =============================================================================
def navigate_to_auth(mode: str) -> None:
    """Expose top-bar button intent for the teammate's authentication module.

    This intentionally does not open the removed Sign In / Register page.
    Once integrated, the teammate can read ja_auth_request and open their
    sign-in/sign-up modal or separate authentication component.
    """
    st.session_state["ja_auth_request"] = "signup" if mode == "register" else "login"
    st.toast("Account access will be connected by the login team.", icon="🔒")


def navigate_to_profile() -> None:
    st.session_state["ja_page"] = "My Profile"


# One compact navigation bar occupying Streamlit's built-in top header region.
# Only navigation callbacks are handled here; authentication is unchanged and
# can be integrated separately by the teammate responsible for login/sign-up.
def navigate_to_dashboard() -> None:
    st.session_state["ja_page"] = "Dashboard"


with st.container(key="ja_pinned_main_header"):
    nav_left, nav_right = st.columns([2.6, 1.4], gap="small", vertical_alignment="center")
    with nav_left:
        st.button(
            "Dashboard",
            key="ja_nav_dashboard",
            type="primary" if selected_page == "Dashboard" else "secondary",
            on_click=navigate_to_dashboard,
        )
    with nav_right:
        if current_user is None:
            login_col, signup_col = st.columns(2, gap="small", vertical_alignment="center")
            with login_col:
                st.button(
                    "Log in", key="ja_header_login", use_container_width=True,
                    on_click=navigate_to_auth, args=("signin",),
                )
            with signup_col:
                st.button(
                    "Sign up", key="ja_header_signup", type="primary",
                    use_container_width=True,
                    on_click=navigate_to_auth, args=("register",),
                )
        else:
            profile_col, logout_col = st.columns(2, gap="small", vertical_alignment="center")
            with profile_col:
                st.button(
                    "My profile", key="ja_header_profile", use_container_width=True,
                    on_click=navigate_to_profile,
                )
            with logout_col:
                st.button(
                    "Sign out", key="ja_header_logout", use_container_width=True,
                    on_click=logout,
                )

# With navigation in Streamlit's existing top bar, the old oversized spacer
# and floating Dashboard heading are not needed. All page content and queries
# below this point remain unchanged.

total_jobs = int(counts.iloc[0]["total_jobs"] or 0)
total_companies = int(counts.iloc[0]["total_companies"] or 0)
unique_job_skills = int(counts.iloc[0]["unique_job_skills"] or 0)
us_eligible_jobs = int(counts.iloc[0]["us_eligible_jobs"] or 0)
with_links = int(counts.iloc[0]["postings_with_url"] or 0)
latest_published = pd.to_datetime(counts.iloc[0]["latest_published"], errors="coerce")
latest_published_text = latest_published.strftime("%b %d, %Y") if pd.notna(latest_published) else "Not recorded"


# =============================================================================
# DASHBOARD PAGE
# =============================================================================
if selected_page == "Dashboard":
    st.markdown(
        """
        <div class="ja-hero">
          <div class="ja-eyebrow">Career intelligence dashboard</div>
          <div class="ja-hero-title">Explore the U.S. tech job market</div>
          <p class="ja-hero-copy">Your next opportunity starts here. Explore jobs, discover the skills employers value, and take a confident step toward the career you want.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Compact headings avoid truncation in five-column layouts.
    # Help tooltips preserve the precise meaning of each database metric.
    metric_cols = st.columns(5, gap="small")
    metric_cols[0].metric(
        "Job postings", f"{total_jobs:,}",
        help="Total collected Jobicy job postings stored in job_postings.",
    )
    metric_cols[1].metric(
        "Companies", f"{total_companies:,}",
        help="Companies represented in the companies table.",
    )
    metric_cols[2].metric(
        "Extracted skills", f"{unique_job_skills:,}",
        help="Distinct skills linked to collected job postings, not the entire O*NET catalog.",
    )
    metric_cols[3].metric(
        "U.S.-eligible jobs", f"{us_eligible_jobs:,}",
        help="Saved postings tagged USA or Anywhere in the geographic-eligibility field.",
    )
    metric_cols[4].metric(
        "Posting links", f"{with_links:,}",
        help="Collected postings with an original listing URL; the link may have expired.",
    )

    # Give the latest postings the full dashboard width. The old right-hand
    # profile prompt and database snapshot panels were removed to save space.
    # User skill analysis remains accessible from the Profile Analysis page.
    st.markdown("## Latest job postings")
    st.caption("The most recently published jobs")
    recent = filtered_jobs.sort_values("published_at", ascending=False, na_position="last").head(3)
    if recent.empty:
        st.info("No job postings match the current sidebar filters.")
    else:
        # One HTML grid keeps all three cards at the same natural height,
        # and the layout adapts to two/one columns on smaller screens.
        cards_html = "".join(show_job_card(job) for _, job in recent.iterrows())
        st.markdown(
            f'<div class="ja-latest-job-grid">{cards_html}</div>',
            unsafe_allow_html=True,
        )

    st.markdown("## Market overview")
    chart_left, chart_right = st.columns(2, gap="large")
    with chart_left, st.container(border=True):
        st.markdown("#### Postings by role")
        if not filtered_jobs.empty:
            role_counts = (
                filtered_jobs["role_category"].value_counts()
                .rename_axis("Role").reset_index(name="Postings")
            )
            fig = px.pie(
                role_counts,
                names="Role",
                values="Postings",
                hole=.62,
                color_discrete_sequence=["#8A79FC", "#67b8a7", "#f1b76f", "#78b7e9", "#e98f9a", "#b4a2e8"],
            )
            fig.update_traces(
                textposition="inside", textinfo="percent",
                hovertemplate="%{label}: %{value} postings (%{percent})<extra></extra>",
            )
            fig.update_layout(
                legend=dict(orientation="h", yanchor="top", y=-0.06,
                            xanchor="center", x=0.5, font=dict(size=11)),
                margin=dict(l=16, r=16, t=16, b=102),
            )
            style_figure(fig, 395)
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("No role data for the current filters.")

    with chart_right, st.container(border=True):
        st.markdown("#### Most-mentioned skills")
        if not filtered_skill_links.empty:
            top_skills = (
                filtered_skill_links.groupby("skill_name")["job_id"].nunique()
                .sort_values(ascending=True).tail(10).reset_index(name="Postings")
            )
            fig = px.bar(
                top_skills,
                x="Postings",
                y="skill_name",
                orientation="h",
                text="Postings",
                color="Postings",
                color_continuous_scale=["#dcd8fb", "#8A79FC"],
            )
            fig.update_traces(textposition="outside")
            fig.update_layout(coloraxis_showscale=False, yaxis_title="", xaxis_title="Postings mentioning skill")
            style_figure(fig, 395)
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("No extracted job-skill links match the current filters.")

    geo_col, salary_col = st.columns(2, gap="large")
    with geo_col, st.container(border=True, key="ja_geo_overview"):
        st.markdown("#### Geographic eligibility")
        if not filtered_jobs.empty:
            geo_counts = (
                filtered_jobs["geo_group"].value_counts()
                .rename_axis("Eligibility").reset_index(name="Postings")
            )
            geo_counts = geo_counts.sort_values("Postings", ascending=True)
            fig = px.bar(
                geo_counts,
                x="Postings",
                y="Eligibility",
                orientation="h",
                text="Postings",
                color="Eligibility",
                color_discrete_sequence=["#8A79FC", "#67b8a7", "#f1b76f", "#78b7e9"],
            )
            fig.update_traces(textposition="outside", cliponaxis=False)
            fig.update_layout(showlegend=False, xaxis_title="Saved postings", yaxis_title="")
            style_figure(fig, 380)
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("No geographic eligibility data.")

    with salary_col, st.container(border=True, key="ja_salary_overview"):
        st.markdown("#### Annual salary by role")
        salary_data = filtered_jobs[
            filtered_jobs["salary_currency"].fillna("").str.upper().eq("USD")
            & filtered_jobs["salary_period"].fillna("").str.lower().eq("yearly")
            & filtered_jobs["salary_midpoint"].notna()
        ].copy()
        if not salary_data.empty:
            fig = px.box(
                salary_data,
                x="salary_midpoint",
                y="role_category",
                orientation="h",
                color="role_category",
                points="all",
                hover_data=["job_title", "company_name", "salary_min", "salary_max"],
                labels={"role_category": "Role", "salary_midpoint": "Annual salary midpoint (USD)"},
                color_discrete_sequence=["#8A79FC", "#67b8a7", "#f1b76f", "#78b7e9", "#e98f9a"],
            )
            fig.update_xaxes(tickprefix="$", tickformat=",.0f")
            fig.update_layout(showlegend=False, yaxis_title="")
            style_figure(fig, 380)
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("No USD yearly salary records match these filters.")


    st.markdown("## Job suggestions based on profile skills")
    if not profile_skills.empty:
        st.caption("Ranked by the number of selected demo-profile skills found in each posting. This is a transparent skill-overlap score, not a machine-learning recommendation.")
    recs = recommended_jobs()
    if recs.empty:
        st.info("No postings match the current filters.")
    else:
        rec_table = recs.head(8).copy()
        rec_table = rec_table[
            ["job_title", "company_name", "role_category", "job_geo", "matched_skills",
             "matched_skill_count", "profile_skill_match", "salary_display", "job_url"]
        ].rename(
            columns={
                "job_title": "Job title",
                "company_name": "Company",
                "role_category": "Role",
                "job_geo": "Geographic eligibility",
                "matched_skills": "Profile skills matched",
                "matched_skill_count": "Match count",
                "profile_skill_match": "Profile skill overlap (%)",
                "salary_display": "Salary",
                "job_url": "Apply / original posting",
            }
        )
        st.dataframe(
            rec_table,
            use_container_width=True,
            hide_index=True,
            column_config={
                "Apply / original posting": st.column_config.LinkColumn(
                    "Apply / original posting", display_text="View / Apply ↗"
                ),
                "Profile skill overlap (%)": st.column_config.ProgressColumn(
                    "Profile skill overlap (%)", min_value=0, max_value=100, format="%.1f%%"
                ),
            },
        )


# =============================================================================
# EXPLORE JOBS PAGE
# =============================================================================
elif selected_page == "Explore Jobs":
    st.markdown(
        "## Explore latest jobs",
    )
    if filtered_jobs.empty:
        st.warning("No postings match the selected filters. Adjust the role, location, seniority, or keyword filters in the sidebar.")
    else:
        display = filtered_jobs.copy()
        display = display[
            ["job_title", "company_name", "role_category", "job_level", "job_geo",
             "skills", "salary_display", "published_at", "job_url"]
        ].rename(
            columns={
                "job_title": "Job title",
                "company_name": "Company",
                "role_category": "Role",
                "job_level": "Seniority",
                "job_geo": "Geographic eligibility",
                "skills": "Extracted skills",
                "salary_display": "Salary",
                "published_at": "Published",
                "job_url": "Apply / original posting",
            }
        )
        display["Published"] = pd.to_datetime(display["Published"], errors="coerce").dt.strftime("%Y-%m-%d")
        st.dataframe(
            display,
            use_container_width=True,
            hide_index=True,
            height=620,
            column_config={
                "Job title": st.column_config.TextColumn("Job title", width="large"),
                "Company": st.column_config.TextColumn("Company", width="medium"),
                "Extracted skills": st.column_config.TextColumn("Extracted skills", width="large"),
                "Apply / original posting": st.column_config.LinkColumn(
                    "Apply / original posting", display_text="View / Apply ↗"
                ),
            },
        )
        st.markdown("### Posting details")
        job_options = filtered_jobs["job_id"].astype(str).tolist()
        job_lookup = filtered_jobs.set_index(filtered_jobs["job_id"].astype(str))
        chosen_job_id = st.selectbox(
            "Choose a posting",
            options=job_options,
            format_func=lambda value: (
                f"{job_lookup.loc[value, 'job_title']} — {job_lookup.loc[value, 'company_name']}"
            ),
        )
        chosen_job = job_lookup.loc[chosen_job_id]
        st.markdown(f"#### {chosen_job['job_title']}")
        st.write(f"**Company:** {chosen_job['company_name']}  |  **Role:** {chosen_job['role_category']}")
        st.write(f"**Eligibility:** {chosen_job['job_geo']}  |  **Salary:** {chosen_job['salary_display']}")
        st.write(f"**Skills:** {chosen_job['skills'] or 'No extracted skill links saved'}")
        if str(chosen_job.get("job_url") or "").startswith(("https://", "http://")):
            st.link_button("Open original posting / application instructions ↗", chosen_job["job_url"])
        description = chosen_job.get("job_description")
        with st.expander("Read saved job description"):
            if isinstance(description, str) and description.strip():
                st.write(description)
            else:
                st.info("No job description was saved for this posting.")



# =============================================================================
# SKILL INSIGHTS PAGE
# =============================================================================
elif selected_page == "Skill Insights":
    st.markdown("## MOST IN-DEMAND SKILLS")
    demand = market_demand.copy()
    if not demand.empty:
        demand["postings_with_skill"] = pd.to_numeric(demand["postings_with_skill"], errors="coerce").fillna(0)
        demand["demand_percentage"] = pd.to_numeric(demand["demand_percentage"], errors="coerce").fillna(0)
        demand["total_role_postings"] = pd.to_numeric(demand["total_role_postings"], errors="coerce").fillna(0)
        demand = demand[demand["role_category"].isin(selected_roles)] if selected_roles else demand.iloc[0:0]

    if demand.empty:
        st.info("No skill-demand rows match the selected role categories.")
    else:
        totals = (
            demand.groupby("skill_name", as_index=False)
            .agg(postings_with_skill=("postings_with_skill", "sum"))
            .sort_values("postings_with_skill", ascending=False)
        )
        top_skill_names = totals.head(14)["skill_name"].tolist()
        heat = demand[demand["skill_name"].isin(top_skill_names)].pivot_table(
            index="role_category",
            columns="skill_name",
            values="demand_percentage",
            aggfunc="max",
            fill_value=0,
        )
        if not heat.empty:
            st.markdown("### Skill demand by role")
            fig = px.imshow(
                heat,
                aspect="auto",
                text_auto=".0f",
                color_continuous_scale=["#f5f3ff", "#b8b1f4", "#6658BD"],
                labels={"x": "Skill", "y": "Role category", "color": "Mention rate (%)"},
            )
            style_figure(fig, max(340, 55 * len(heat.index) + 150))
            st.plotly_chart(fig, use_container_width=True)

        # Place the role selector ABOVE the paired charts instead of inside the
        # right-hand chart column. Both chart panels now begin on the same row
        # and finish at the same height on desktop and other wide layouts.
        role_choices = sorted(demand["role_category"].dropna().unique().tolist())
        _, filter_col = st.columns(2, gap="large")
        with filter_col:
            chosen_role = st.selectbox(
                "Role category",
                role_choices,
                key="ja_skill_demand_role",
            )

        left, right = st.columns(2, gap="large")
        with left:
            st.markdown("### Highest-volume skill mentions")
            top = totals.head(12).sort_values("postings_with_skill", ascending=True)
            fig = px.bar(
                top,
                x="postings_with_skill",
                y="skill_name",
                orientation="h",
                text="postings_with_skill",
                color="postings_with_skill",
                color_continuous_scale=["#dcd8fb", "#8A79FC"],
                labels={"postings_with_skill": "Postings mentioning skill", "skill_name": "Skill"},
            )
            fig.update_traces(textposition="outside")
            fig.update_layout(coloraxis_showscale=False, yaxis_title="")
            style_figure(fig, 430)
            st.plotly_chart(fig, use_container_width=True)

        with right:
            st.markdown("### Skill demand within one role")
            one_role = demand[demand["role_category"] == chosen_role].nlargest(12, "demand_percentage").sort_values("demand_percentage")
            fig = px.bar(
                one_role,
                x="demand_percentage",
                y="skill_name",
                orientation="h",
                text=one_role["demand_percentage"].map(lambda value: f"{value:.1f}%"),
                color="demand_percentage",
                color_continuous_scale=["#d8f1ec", "#55b9a6"],
                labels={"demand_percentage": "Share of role postings (%)", "skill_name": "Skill"},
            )
            fig.update_traces(textposition="outside")
            fig.update_layout(coloraxis_showscale=False, yaxis_title="")
            style_figure(fig, 430)
            st.plotly_chart(fig, use_container_width=True)

        st.markdown("### Full market-skill-demand results")
        detail = demand.sort_values(["role_category", "demand_percentage"], ascending=[True, False]).copy()
        detail["demand_percentage"] = detail["demand_percentage"].map(lambda value: f"{value:.2f}%")
        st.dataframe(
            detail.rename(
                columns={
                    "role_category": "Role",
                    "skill_name": "Skill",
                    "postings_with_skill": "Postings mentioning skill",
                    "total_role_postings": "Total postings in role",
                    "demand_percentage": "Mention rate",
                }
            ),
            use_container_width=True,
            hide_index=True,
        )


# =============================================================================
# COMPANY DIRECTORY PAGE
# =============================================================================
elif selected_page == "Companies":
    st.markdown("## Job postings by company")
    st.caption("Total number of job postings by company")
    if companies.empty:
        st.info("No companies are stored in the companies table.")
    else:
        company_search = st.text_input("Find a company", placeholder="Enter company name")
        company_view = companies.copy()
        if company_search.strip():
            company_view = company_view[
                company_view["company_name"].str.contains(re.escape(company_search.strip()), case=False, na=False)
            ]
        # Use the MySQL server calendar so the cards automatically roll over
        # to the next month and year without hard-coding dates in the app.
        report_year = int(counts.iloc[0]["report_year"])
        report_month = str(counts.iloc[0]["report_month"])
        is_searching_company = bool(company_search.strip())

        if is_searching_company:
            # company_view contains only the companies matched by the search;
            # SUM of their dated posting counts drives BOTH cards.
            year_postings = int(company_view["postings_published_this_year"].sum())
            month_postings = int(company_view["postings_published_this_month"].sum())
            if len(company_view) == 1:
                selected_company_name = str(company_view.iloc[0]["company_name"])
                period_scope = f" for {selected_company_name}"
            else:
                period_scope = " for matching companies"
        else:
            # With no company search, show counts for every saved job posting.
            year_postings = int(counts.iloc[0]["postings_published_this_year"] or 0)
            month_postings = int(counts.iloc[0]["postings_published_this_month"] or 0)
            period_scope = ""

        c1, c2 = st.columns(2)
        c1.metric(
            f"Job postings in {report_year}{period_scope}",
            f"{year_postings:,}",
            help=(f"Number of saved Jobicy postings published during {report_year}{period_scope}. "
                  "This is not a verified count of currently open jobs."),
        )
        c2.metric(
            f"New job postings in {report_month} {report_year}{period_scope}",
            f"{month_postings:,}",
            help=(f"Number of saved Jobicy postings published in {report_month} {report_year}{period_scope}. "
                  "The count changes when new data is loaded and the app refreshes."),
        )
        top_companies = company_view.head(15).sort_values("posting_count", ascending=True)
        if not top_companies.empty:
            st.markdown("### Companies with the most collected postings")
            fig = px.bar(
                top_companies,
                x="posting_count",
                y="company_name",
                orientation="h",
                text="posting_count",
                color="posting_count",
                color_continuous_scale=["#dcd8fb", "#8A79FC"],
                labels={"posting_count": "Collected postings", "company_name": "Company"},
            )
            fig.update_traces(textposition="outside")
            fig.update_layout(coloraxis_showscale=False, yaxis_title="")
            style_figure(fig, 430)
            st.plotly_chart(fig, use_container_width=True)
        st.dataframe(
            company_view.rename(
                columns={
                    "company_name": "Company",
                    "posting_count": "Collected postings",
                    "postings_with_links": "Postings with original links",
                }
            )[["Company", "Collected postings", "Postings with original links"]],
            use_container_width=True,
            hide_index=True,
        )


# =============================================================================
# PROFILE ANALYSIS PAGE
# =============================================================================
elif selected_page == "Profile Analysis":
    st.markdown("## Career profile and skill-gap analysis")
    st.caption(
        "This feature compares your own saved skills with your selected O*NET target occupation. "
        "Skill coverage is an exploratory project metric, not a verified professional qualification."
    )
    if selected_user_id is None or selected_profile is None:
        st.info("Sign in or register to view your own career profile. Demo profiles are not used as login accounts.")
    else:
        st.markdown(f"### {selected_profile['display_name']}")
        target_label = (
            str(selected_profile["target_occupation"])
            if pd.notna(selected_profile["target_occupation"])
            else "Not assigned"
        )
        st.write(f"**Target occupation:** {target_label}")
        st.metric("Skills recorded in this profile", f"{len(profile_skills):,}")
        if not profile_skills.empty:
            st.markdown("### Skills already in the profile")
            skill_view = profile_skills.copy()
            skill_view["proficiency"] = pd.to_numeric(skill_view["proficiency"], errors="coerce")
            st.dataframe(
                skill_view.rename(
                    columns={
                        "skill_name": "Skill",
                        "skill_category": "Category",
                        "proficiency": "Self-rated proficiency (1–5)",
                        "added_at": "Added",
                    }
                )[["Skill", "Category", "Self-rated proficiency (1–5)", "Added"]],
                use_container_width=True,
                hide_index=True,
            )
        if not target_skills.empty:
            needed = len(target_skills)
            held = int(target_skills["proficiency"].notna().sum())
            missing = needed - held
            coverage = held / needed * 100 if needed else 0
            a, b, c = st.columns(3)
            a.metric("Target skills", f"{needed:,}")
            b.metric("Skills already listed", f"{held:,}")
            c.metric("Skills to develop", f"{missing:,}")
            st.progress(min(max(int(round(coverage)), 0), 100), text=f"Target-skill coverage: {coverage:.1f}%")

            status_data = target_skills.copy()
            status_data["Profile status"] = status_data["proficiency"].apply(
                lambda value: f"In profile (level {int(value)}/5)" if pd.notna(value) else "Missing"
            )
            status_data["importance"] = pd.to_numeric(status_data["importance"], errors="coerce")
            st.markdown("### Target occupation skill checklist")
            st.dataframe(
                status_data.rename(
                    columns={
                        "skill_name": "Target skill",
                        "skill_category": "Category",
                        "importance": "O*NET importance",
                        "skill_level": "O*NET level",
                        "in_demand": "In-demand technology flag",
                        "proficiency": "Profile proficiency (1–5)",
                        "postings_mentioning": "Collected postings mentioning skill",
                    }
                )[
                    ["Target skill", "Category", "O*NET importance", "O*NET level",
                     "In-demand technology flag", "Profile proficiency (1–5)",
                     "Profile status", "Collected postings mentioning skill"]
                ],
                use_container_width=True,
                hide_index=True,
            )
            missing_skills = status_data[status_data["Profile status"].eq("Missing")].copy()
            if not missing_skills.empty:
                st.markdown("### Skills to prioritize")
                missing_skills = missing_skills.sort_values(
                    ["postings_mentioning", "importance"], ascending=False
                ).head(12)
                fig = px.bar(
                    missing_skills.sort_values("postings_mentioning", ascending=True),
                    x="postings_mentioning",
                    y="skill_name",
                    orientation="h",
                    color="skill_category",
                    color_discrete_sequence=["#8A79FC", "#55b9a6", "#f1b76f"],
                    labels={"postings_mentioning": "Collected postings mentioning skill", "skill_name": "Missing skill"},
                )
                fig.update_layout(yaxis_title="")
                style_figure(fig, 390)
                st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("No target skills met the project's skill-gap rule for your career goal.")

    with st.expander("Skill-gap calculation"):
        st.markdown(
            """
            - A target skill is included when O*NET marks a Technology skill as **In Demand**, or when an Essential/Transferable skill has an importance rating of at least **3.5**.
            - A skill is counted as already in the profile when a matching user_skills row exists. Its proficiency (1–5) is displayed but does not weight the coverage percentage.
            - Job-mention counts come from distinct job_skills links in the collected Jobicy sample.
            """
        )


# =============================================================================
# MY PROFILE: VIEW / EDIT ONLY THE VERIFIED SIGNED-IN ACCOUNT
# =============================================================================
elif selected_page == "My Profile":
    if current_user is None:
        st.warning("Sign in to edit your profile.")
    else:
        st.markdown("## My career profile")
        st.caption("Your display name and target occupation are saved in app_users. Your personal skills are saved in user_skills.")
        st.write(f"**Email:** {current_user['email']}  ·  **Account ID:** {int(current_user['user_id'])}")
        occupation_titles = dict(zip(
            occupations["occupation_id"].astype(str),
            occupations["occupation_title"].astype(str),
        ))
        occupation_choices = [""] + list(occupation_titles)
        current_goal = str(current_user.get("target_occupation_id") or "")
        with st.form("ja_update_profile_form"):
            display_name = st.text_input("Display name", value=str(current_user["display_name"]), max_chars=100)
            chosen_goal = st.selectbox(
                "My target occupation",
                options=occupation_choices,
                index=occupation_choices.index(current_goal) if current_goal in occupation_choices else 0,
                format_func=lambda key: "Choose later" if key == "" else occupation_titles[key],
            )
            save_profile = st.form_submit_button("Save profile", use_container_width=True)
        if save_profile:
            if not 2 <= len(display_name.strip()) <= 100:
                st.error("Please enter a display name between 2 and 100 characters.")
            else:
                try:
                    with connection.session as session:
                        session.execute(text("""
                            UPDATE app_users
                            SET display_name = :name, target_occupation_id = :goal
                            WHERE user_id = :user_id AND is_demo = 0
                        """), {
                            "name": display_name.strip(),
                            "goal": chosen_goal or None,
                            "user_id": int(current_user["user_id"]),
                        })
                        session.commit()
                    clear_profile_cache()
                    st.rerun()
                except Exception:
                    st.error("Could not save your profile. Try again after checking MySQL.")

        st.markdown("### My saved skills")
        if profile_skills.empty:
            st.info("You have not added any skills yet.")
        else:
            st.dataframe(
                profile_skills[["skill_name", "skill_category", "proficiency"]].rename(
                    columns={"skill_name": "Skill", "skill_category": "Category", "proficiency": "Self-rated proficiency (1–5)"}
                ), use_container_width=True, hide_index=True
            )

        st.markdown("### Add or update a skill")
        lookup = st.text_input("Search available skills", placeholder="e.g. Python, SQL, Tableau")
        if len(lookup.strip()) < 2:
            st.caption("Enter at least 2 letters to search the skill catalog.")
        else:
            available = query_df("""
                SELECT skill_id, skill_name, skill_category
                FROM skills
                WHERE LOWER(skill_name) LIKE :search
                ORDER BY skill_name
                LIMIT 60
            """, {"search": f"%{lookup.strip().lower()}%"})
            if available.empty:
                st.info("No matching skills found.")
            else:
                choices = {
                    int(item["skill_id"]): f"{item['skill_name']} ({item['skill_category']})"
                    for _, item in available.iterrows()
                }
                with st.form("ja_save_skill_form"):
                    skill_id = st.selectbox("Select skill", list(choices), format_func=lambda key: choices[key])
                    proficiency = st.slider("Self-rated proficiency", min_value=1, max_value=5, value=3)
                    save_skill = st.form_submit_button("Save skill")
                if save_skill:
                    try:
                        with connection.session as session:
                            session.execute(text("""
                                INSERT INTO user_skills (user_id, skill_id, proficiency)
                                VALUES (:user_id, :skill_id, :proficiency)
                                ON DUPLICATE KEY UPDATE proficiency = VALUES(proficiency)
                            """), {"user_id": int(current_user["user_id"]), "skill_id": int(skill_id), "proficiency": int(proficiency)})
                            session.commit()
                        clear_profile_cache()
                        st.rerun()
                    except Exception:
                        st.error("Could not save this skill. Check the database connection.")

        if not profile_skills.empty:
            st.markdown("### Remove a skill")
            remove_options = {
                int(item["skill_id"]): str(item["skill_name"])
                for _, item in profile_skills.iterrows()
            }
            with st.form("ja_remove_skill_form"):
                remove_id = st.selectbox("Skill to remove", list(remove_options), format_func=lambda key: remove_options[key])
                remove_skill = st.form_submit_button("Remove selected skill")
            if remove_skill:
                try:
                    with connection.session as session:
                        session.execute(text("""
                            DELETE FROM user_skills
                            WHERE user_id = :user_id AND skill_id = :skill_id
                        """), {"user_id": int(current_user["user_id"]), "skill_id": int(remove_id)})
                        session.commit()
                    clear_profile_cache()
                    st.rerun()
                except Exception:
                    st.error("Could not remove the skill. Try again.")


