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
from typing import Callable, Optional

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import jobavenir_auth as auth  # Log in / Sign up pages and account checks
import jobavenir_updater as updater  # collects new Jobicy postings every few hours
import jobavenir_roles as roles  # the 25 job roles and their Tech / Non-Tech groups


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

# Page look (December 8, 2026). FRAME = "navy" puts the sidebar in the logo's
# own navy, with the logo on a white plate; FRAME = "light" brings back the
# all-white sidebar of the first version. PAGE_BACKGROUND is the colour
# behind the white cards ("#F4F3ED" was the first version's warm stone).
FRAME = "navy"
PAGE_BACKGROUND = "#F2F2F8"

# Dashboard: how the Top industries and Top 5 hiring companies charts are drawn.
#   "gradient bars"  bars, darker colour for bigger values (the first version)
#   "bars"           bars in one colour, labelled with count and share
#   "lollipop"       a thin line ending in a dot, labelled with the count
#   "meter list"     one row per name: the name, a thin bar, the count and share
# The team chose a meter list and a lollipop chart on December 8, 2026.
DASHBOARD_CHART_STYLE = {
    "top_industries": "meter list",
    "top_companies": "lollipop",
}
DASHBOARD_TRY_STYLES = False  # True: a small "Style" switch above each chart, for trying the others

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
        --ja-bg: __PAGE_BACKGROUND__;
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
        background: #6658BD !important;
        color: #ffffff !important;
        border: 1px solid #6658BD !important;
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
        background: #54479F !important;
        border-color: #54479F !important;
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
        overflow-wrap: normal !important;
        word-break: normal !important;
        line-height: 1.3 !important;
    }
    [data-testid="stMetricValue"] { color: #272837 !important; font-weight: 760 !important; }
    /* Show the whole number ("1,316", not "1,...") and shrink it a little on narrow windows */
    [data-testid="stMetricValue"],
    [data-testid="stMetricValue"] > div {
        overflow: visible !important;
        text-overflow: clip !important;
        white-space: nowrap !important;
    }
    [data-testid="stMetricValue"] { font-size: clamp(1.6rem, 2.4vw, 2.25rem) !important; }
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
    /* Sidebar profile card: Streamlit pulls the next element up by 1rem after
       a markdown block, which pushed Sign out onto the role line. */
    .ja-profile-card { padding-bottom: 1rem; }

    /* BUTTON TEXT. The page-wide "p" colour above also reached the labels
       inside buttons (Streamlit wraps each label in a <p>), so "Add to my
       profile" showed grey text on purple. Filled buttons now use white text
       on the darker brand purple (5.7:1 contrast); outlined buttons use the
       navy ink (13:1). Disabled buttons keep Streamlit's own greyed look. */
    [data-testid="stBaseButton-primary"]:not(:disabled),
    [data-testid="stBaseButton-primaryFormSubmit"]:not(:disabled) {
        background: #6658BD !important;
        border-color: #6658BD !important;
        color: #ffffff !important;
    }
    [data-testid="stBaseButton-primary"]:not(:disabled):hover,
    [data-testid="stBaseButton-primaryFormSubmit"]:not(:disabled):hover {
        background: #54479F !important;
        border-color: #54479F !important;
    }
    [data-testid="stBaseButton-primary"]:not(:disabled) *,
    [data-testid="stBaseButton-primaryFormSubmit"]:not(:disabled) * {
        color: #ffffff !important;
    }
    [data-testid="stBaseButton-secondary"]:not(:disabled),
    [data-testid="stBaseButton-secondaryFormSubmit"]:not(:disabled),
    [data-testid="stBaseButton-secondary"]:not(:disabled) *,
    [data-testid="stBaseButton-secondaryFormSubmit"]:not(:disabled) * {
        color: #2B2E47 !important;
    }
    [data-testid="stBaseButton-tertiary"]:not(:disabled),
    [data-testid="stBaseButton-tertiary"]:not(:disabled) * {
        color: #54479F !important;
    }
    </style>
    """.replace("__PAGE_BACKGROUND__", PAGE_BACKGROUND),
    unsafe_allow_html=True,
)


# The navy frame (FRAME = "navy"): only the sidebar and the page edges change.
# Inputs stay white with navy text; text on the navy is at least 5.8:1 contrast.
NAVY_FRAME_CSS = """
<style>
:root { --ja-border: #E4E3EE; }
[data-testid="stSidebar"],
[data-testid="stSidebar"] [data-testid="stSidebarContent"] {
    background: #2B2E47 !important;
    border-right: 0 !important;
    scrollbar-color: rgba(255,255,255,.22) #2B2E47 !important;
}
/* Logo strip: navy, with the logo on a white plate */
[data-testid="stSidebar"] [data-testid="stSidebarHeader"] {
    background-color: #2B2E47 !important;
    border-bottom: 0 !important;
    box-shadow: none !important;
    padding: 14px 0 16px !important;
    min-height: 0 !important;
}
[data-testid="stSidebar"] [data-testid="stSidebarHeader"] img {
    background: #ffffff;
    border-radius: 12px;
    padding: 3px 8px;
    box-sizing: border-box;
    box-shadow: 0 4px 14px rgba(10, 11, 25, .28);
}
[data-testid="stSidebar"] [data-testid="stSidebarCollapseButton"] * { color: #C9C6E8 !important; }

/* Text on the navy */
[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] p,
[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] label,
[data-testid="stSidebar"] [data-testid="stWidgetLabel"] p {
    color: #E7E6F3 !important;
}
[data-testid="stSidebar"] [data-testid="stCaptionContainer"],
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] p,
[data-testid="stSidebar"] .ja-welcome-caption,
[data-testid="stSidebar"] .ja-profile-role {
    color: #B4B1D3 !important;
}
[data-testid="stSidebar"] .ja-nav-label { color: #ABA2F7 !important; }
[data-testid="stSidebar"] .ja-profile-name { color: #ffffff !important; }
[data-testid="stSidebar"] .ja-avatar { border-color: #3B3F5E; box-shadow: 0 3px 14px rgba(0,0,0,.25); }
[data-testid="stSidebar"] hr {
    border: 0 !important;
    border-top: 1px solid rgba(255,255,255,.13) !important;
    background: transparent !important;
}
[data-testid="stSidebar"] [data-testid="stTooltipIcon"] svg {
    color: #B4B1D3 !important;
    stroke: #B4B1D3 !important;
}

/* Radio circles: outlined in white instead of solid white discs */
[data-testid="stSidebar"] [data-testid="stRadioOption"]:not([data-selected="true"]) > div > div:first-child {
    background: transparent !important;
    border: 1.5px solid rgba(255,255,255,.55) !important;
}
/* Workspace pages read as a menu: no circles, the open page on a lavender pill */
[data-testid="stSidebar"] .st-key-ja_page [data-testid="stRadioOption"] > div > div:first-child {
    display: none !important;
}
[data-testid="stSidebar"] .st-key-ja_page [data-testid="stRadioOption"] {
    width: 100%;
    border-radius: 9px;
    padding: .36rem .7rem !important;
    box-sizing: border-box;
}
[data-testid="stSidebar"] .st-key-ja_page [data-testid="stRadioOption"]:hover {
    background: rgba(255,255,255,.07);
}
[data-testid="stSidebar"] .st-key-ja_page [data-testid="stRadioOption"][data-selected="true"] {
    background: rgba(138,121,252,.30);
    box-shadow: inset 3px 0 0 #ABA2F7;
}
[data-testid="stSidebar"] .st-key-ja_page [data-testid="stRadioOption"][data-selected="true"] p {
    color: #ffffff !important;
    font-weight: 650;
}
[data-testid="stSidebar"] .st-key-ja_page [data-testid="stRadioGroup"] { gap: .1rem; align-items: stretch; }
[data-testid="stSidebar"] .st-key-ja_page,
[data-testid="stSidebar"] .st-key-ja_page [data-testid="stRadio"],
[data-testid="stSidebar"] .st-key-ja_page [data-testid="stRadioGroup"],
[data-testid="stSidebar"] .st-key-ja_page [data-testid="stRadioGroup"] > div { width: 100%; }

/* Sign out and Reset filters: outlined in white on the navy */
[data-testid="stSidebar"] [data-testid="stBaseButton-secondary"]:not(:disabled) {
    background: transparent !important;
    border: 1px solid rgba(255,255,255,.32) !important;
    color: #ffffff !important;
}
[data-testid="stSidebar"] [data-testid="stBaseButton-secondary"]:not(:disabled) * { color: #ffffff !important; }
[data-testid="stSidebar"] [data-testid="stBaseButton-secondary"]:not(:disabled):hover {
    background: rgba(255,255,255,.08) !important;
    border-color: #ABA2F7 !important;
}
[data-testid="stSidebar"] [data-testid="stBaseButton-secondary"]:disabled,
[data-testid="stSidebar"] [data-testid="stBaseButton-secondary"]:disabled * {
    background: transparent !important;
    border-color: rgba(255,255,255,.12) !important;
    color: rgba(255,255,255,.38) !important;
}
[data-testid="stSidebar"] button:focus-visible { outline: 3px solid #ABA2F7 !important; outline-offset: 2px; }
</style>
"""
if FRAME == "navy":
    st.markdown(NAVY_FRAME_CSS, unsafe_allow_html=True)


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

# Collect new Jobicy postings in the background every few hours while the app
# runs (jobavenir_updater.py). One thread per server, so this is safe on every rerun.
updater.start_background_updates(st.secrets["connections"]["mysql"])

# Make sure app_users has the log-in columns (password_hash, last_login_at).
# Adds them once to a database built before 6 Dec 2026; afterwards it does nothing.
auth.ensure_account_columns(connection)

# Give every posting its role under the current rules in jobavenir_roles.py
# (once per start; only rows whose role changes are written).
if roles.ensure_role_categories(connection):
    st.cache_data.clear()


# =============================================================================
# SIGNED-IN USER (Log in / Sign up pages are in jobavenir_auth.py)
# After a successful log in only the user_id is kept in session_state. The
# account row is read again from app_users on every rerun, so profile edits
# show up straight away and a deleted account is signed out. Demo profiles
# (is_demo = 1) have no password and cannot log in.
# =============================================================================
current_user = auth.get_signed_in_user(connection)


def logout() -> None:
    # Used as a button callback: Streamlit reruns the page by itself afterwards.
    auth.sign_out()
    st.cache_data.clear()


def clear_profile_cache() -> None:
    load_profile_data.clear()
    st.cache_data.clear()


def reset_filters() -> None:
    """Reset filters button: put every sidebar filter back to its starting value."""
    # A button callback runs before the widgets are drawn, so setting their
    # keys here is allowed and the new values show on this rerun.
    st.session_state["ja_job_area"] = "Tech"
    for key in list(st.session_state.keys()):
        if str(key).startswith("ja_roles_"):
            st.session_state[key] = []
    st.session_state["ja_levels"] = []
    st.session_state["ja_skills"] = ""
    st.session_state["ja_search"] = ""
    st.session_state["ja_company_search"] = ""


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
# DASHBOARD: RANKED CHARTS (Top industries, Top 5 hiring companies)
# Merged from jobavenir_dashboard_extras.py on December 11, 2026. The two charts
# are placed in the Dashboard section below, after the salary chart; these
# helpers count the names and draw them in the style set in DASHBOARD_CHART_STYLE.
# =============================================================================
DASHBOARD_STYLES = ["gradient bars", "bars", "lollipop", "meter list"]

# Teal for industries, JobAvenir purple for companies
DASHBOARD_COLOURS = {
    "top_industries": {"main": "#3f9e8b", "light": "#d8f1ec", "stem": "#9fd4c8", "track": "#e8f4f1"},
    "top_companies": {"main": "#6658BD", "light": "#dcd8fb", "stem": "#b9b0f2", "track": "#eeebfb"},
}
CHART_INK = "#2B2E47"
CHART_MUTED = "#697084"
RANKED_CHART_HEIGHT = 400


def company_names_of(jobs: pd.DataFrame) -> pd.Series:
    # Some Jobicy company names arrive HTML-encoded ("hims &#038; hers")
    return jobs["company_name"].fillna("Company not listed").astype(str).map(html.unescape)


def industry_names_of(jobs: pd.DataFrame) -> pd.Series:
    # A few postings list two industries ("A; B"); count the first one
    return jobs["job_industry"].fillna("Not listed").astype(str).str.split(";").str[0].str.strip()


def chosen_chart_style(name: str) -> str:
    """The style from the trial switch if it is on, otherwise the one in DASHBOARD_CHART_STYLE."""
    style = DASHBOARD_CHART_STYLE.get(name, "bars")
    if DASHBOARD_TRY_STYLES:
        picked = st.segmented_control(
            "Style", DASHBOARD_STYLES, default=style, key=f"ja_style_{name}",
            label_visibility="collapsed",
        )
        if picked:
            style = picked
    return style


def ranked_count_table(names: pd.Series, how_many: int, label: str, total: int) -> pd.DataFrame:
    """The largest names with their posting count and share of all filtered postings."""
    counts = names.value_counts().head(how_many).rename_axis(label).reset_index(name="Postings")
    counts["Share"] = counts["Postings"] / total * 100 if total else 0.0
    counts["Label"] = counts["Postings"].map(str) + "  ·  " + counts["Share"].map(lambda value: f"{value:.0f}%")
    return counts


def draw_ranked_counts(counts: pd.DataFrame, label: str, style: str, colours: dict) -> None:
    """Draw one ranked count table (largest first) in the chosen style."""
    top_value = float(counts["Postings"].max())

    if style == "meter list":
        rows = ""
        for _, row in counts.iterrows():
            width = row["Postings"] / top_value * 100 if top_value else 0
            rows += (
                '<div style="padding:4px 0">'
                '<div style="display:flex;justify-content:space-between;gap:12px;font-size:.88rem;line-height:1.35">'
                f'<span style="color:{CHART_INK};overflow:hidden;text-overflow:ellipsis;white-space:nowrap">'
                f'{html.escape(str(row[label]))}</span>'
                f'<span style="color:{CHART_INK};white-space:nowrap"><b>{int(row["Postings"])}</b>'
                f'<span style="color:{CHART_MUTED}">&nbsp;&nbsp;{row["Share"]:.0f}%</span></span></div>'
                f'<div style="height:8px;border-radius:4px;background:{colours["track"]};margin-top:4px">'
                f'<div style="height:8px;border-radius:4px;width:{width:.1f}%;background:{colours["main"]}"></div>'
                '</div></div>'
            )
        st.markdown(
            f'<div style="min-height:{RANKED_CHART_HEIGHT}px;display:flex;flex-direction:column;'
            f'justify-content:space-evenly;padding:4px 6px">{rows}</div>',
            unsafe_allow_html=True,
        )
        return

    ordered = counts.sort_values("Postings", ascending=True)   # Plotly draws the first row at the bottom

    if style == "lollipop":
        fig = go.Figure()
        for _, row in ordered.iterrows():
            fig.add_trace(go.Scatter(
                x=[0, row["Postings"]], y=[row[label], row[label]], mode="lines",
                line=dict(color=colours["stem"], width=3), hoverinfo="skip", showlegend=False,
            ))
        fig.add_trace(go.Scatter(
            x=ordered["Postings"], y=ordered[label], mode="markers+text",
            marker=dict(color=colours["main"], size=13, line=dict(color="#ffffff", width=2)),
            text=ordered["Postings"], textposition="middle right", textfont=dict(color=CHART_INK, size=12),
            hovertemplate="%{y}: %{x} postings<extra></extra>", showlegend=False,
        ))
        fig.update_layout(xaxis_title="Postings", yaxis_title="")
        fig.update_xaxes(range=[0, top_value * 1.18])
        style_figure(fig, RANKED_CHART_HEIGHT)
        st.plotly_chart(fig, width="stretch")
        return

    if style == "bars":
        fig = px.bar(ordered, x="Postings", y=label, orientation="h", text="Label",
                     color_discrete_sequence=[colours["main"]], custom_data=["Share"])
        fig.update_traces(textposition="outside", cliponaxis=False, textfont=dict(color=CHART_INK),
                          marker_line_width=0, width=0.62,
                          hovertemplate="%{y}: %{x} postings (%{customdata[0]:.1f}%)<extra></extra>")
        fig.update_xaxes(range=[0, top_value * 1.32])
    else:  # "gradient bars", the first version
        fig = px.bar(ordered, x="Postings", y=label, orientation="h", text="Postings",
                     color="Postings", color_continuous_scale=[colours["light"], colours["main"]])
        fig.update_traces(textposition="outside", cliponaxis=False)
        fig.update_layout(coloraxis_showscale=False)
        fig.update_xaxes(range=[0, top_value * 1.18])
    fig.update_layout(yaxis_title="", xaxis_title="Postings")
    style_figure(fig, RANKED_CHART_HEIGHT)
    st.plotly_chart(fig, width="stretch")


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

with st.sidebar:
    # Show the authenticated account automatically; there is no user switcher.
    if current_user is not None:
        selected_profile = pd.Series(current_user)
        selected_user_id = int(current_user["user_id"])
        profile_name = str(current_user["display_name"])
        profile_role = str(current_user["target_occupation"] or "Choose a career goal")
        st.markdown('<div class="ja-nav-label">Signed in</div>', unsafe_allow_html=True)
        # The wrapper's bottom padding keeps the role line clear of Sign out
        st.markdown(
            '<div class="ja-profile-card">'
            f'<div class="ja-avatar">{html.escape(initials(profile_name))}</div>'
            f'<div class="ja-profile-name">{html.escape(profile_name)}</div>'
            f'<div class="ja-profile-role">{html.escape(profile_role)}</div>'
            '</div>',
            unsafe_allow_html=True,
        )
        st.button("Sign out", key="ja_sidebar_logout", use_container_width=True, on_click=logout)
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
        on_change=auth.close_auth_page,
    )

    st.markdown("---")
    st.markdown('<div class="ja-nav-label">Explore the jobs</div>', unsafe_allow_html=True)
    job_area = st.radio(
        "Job area", ["Tech", "Non-Tech", "All"], horizontal=True, key="ja_job_area",
        help="Tech: engineering, data, AI, security, IT, product and design roles. "
             "Non-Tech: sales, marketing, finance, HR, legal, healthcare and other roles.",
    )
    area_roles = []
    for role in all_roles:
        if job_area == "All" or roles.role_group(role) == job_area:
            area_roles.append(role)
    picked_roles = st.multiselect(
        "Job role",
        options=area_roles,
        key=f"ja_roles_{job_area}",
        placeholder=f"All {len(area_roles)} roles",
        help="Leave empty to include every role in the chosen area.",
    )
    selected_roles = picked_roles if picked_roles else area_roles
    level_options = sorted(jobs["job_level"].dropna().astype(str).unique().tolist()) if not jobs.empty else []
    selected_levels = st.multiselect(
        "Seniority", level_options, key="ja_levels",
        placeholder="All seniority levels",
        help="Leave empty to include every seniority level.",
    )
    keyword = st.text_input(
        "Skills", placeholder="e.g. Python, SQL, JavaScript", key="ja_skills",
        help="Separate skills with commas. Shows jobs whose title, description or "
             "extracted skills mention any of them.",
    )
    search_text = st.text_input(
        "Title or company contains", placeholder="e.g. backend, Canonical", key="ja_search",
        help="Free text: keeps jobs whose title or company name contains these words. "
             "Job role above picks from the 25 fixed role groups instead.",
    )
    # Reset filters: back to Tech, all roles, all levels, no skills, no text.
    # It is greyed out while the filters are already at those starting values.
    filters_changed = (
        job_area != "Tech" or bool(picked_roles) or bool(selected_levels)
        or bool(keyword.strip()) or bool(search_text.strip())
        or bool(str(st.session_state.get("ja_company_search", "")).strip())
    )
    st.button(
        "Reset filters", key="ja_reset_filters", icon=":material/restart_alt:",
        use_container_width=True, on_click=reset_filters, disabled=not filters_changed,
    )

    st.markdown("---")
    # No refresh button: MySQL reads are cached for 5 minutes (ttl=300), and
    # jobavenir_updater.py adds new Jobicy postings every few hours by itself.
    st.caption("Source: MySQL • jobavenir_db")
    st.caption(updater.status_text())


# =============================================================================
# GLOBAL FILTERED DATA
# =============================================================================
filtered_jobs = jobs.copy()

if selected_roles:
    filtered_jobs = filtered_jobs[filtered_jobs["role_category"].isin(selected_roles)]
else:
    filtered_jobs = filtered_jobs.iloc[0:0]

# No geographic filter: every search uses geo=usa, so every posting is open to
# U.S. applicants, and Jobicy gives countries only (no U.S. states).

# Seniority: an empty box means every level (like Job role), not "no level"
if selected_levels:
    filtered_jobs = filtered_jobs[filtered_jobs["job_level"].isin(selected_levels)]

# Skills: "Python, SQL, R" keeps postings whose title, description or extracted
# skills mention ANY of the typed skills, and records which ones they mention.
# One- and two-letter names (R, C, Go) must match in capitals as a separate
# word, so "R&D" or the r in "remote" does not count.
skill_terms = []
for part in re.split(r"[,;]", keyword):
    if part.strip():
        skill_terms.append(part.strip())
if skill_terms and not filtered_jobs.empty:
    searchable = (
        filtered_jobs["job_title"].fillna("").astype(str) + " "
        + filtered_jobs["skills"].fillna("").astype(str) + " "
        + filtered_jobs["job_description"].fillna("").astype(str)
    )
    matched_terms = pd.Series("", index=filtered_jobs.index)
    for term in skill_terms:
        if len(term) <= 2:
            hits = searchable.str.contains(r"(?<![\w&./+-])" + re.escape(term) + r"(?![\w&./+-])", regex=True)
        else:
            hits = searchable.str.contains(r"(?<!\w)" + re.escape(term) + r"(?!\w)", case=False, regex=True)
        matched_terms = matched_terms.where(~hits, matched_terms + ", " + term)
    filtered_jobs = filtered_jobs.assign(
        matched_keywords=matched_terms.str.strip(", "),
        matched_keyword_count=matched_terms.str.count(", "),
    )
    filtered_jobs = filtered_jobs[filtered_jobs["matched_keyword_count"] > 0]
elif skill_terms:
    filtered_jobs = filtered_jobs.iloc[0:0]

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
# MY PROFILE: WORKPLACE SKILLS QUESTIONS
# Merged from jobavenir_workplace_skills.py on December 11, 2026.
# People applying for tech jobs usually list tools (Python, SQL, AWS) and leave
# out the skills O*NET rates for every job: Essential skills (O*NET Basic
# Skills, such as Critical Thinking or Writing) and Transferable skills (O*NET
# Cross-Functional Skills, such as Complex Problem Solving or Coordination).
# This section asks about them as plain questions on My Profile and saves the
# answers in user_skills, like any other skill, so Profile Analysis counts them.
# Answers and what is saved in user_skills.proficiency (1 to 5):
#     Not yet -> no row (the skill is removed if it was there)
#     Beginner -> 1, Comfortable -> 3, Strong -> 4, Expert -> 5
# Only answers that change are written.
# =============================================================================
# Importance (O*NET scale 1 to 5) from which a skill counts as important for
# the target job; the same threshold the skill-gap analysis uses.
WORKPLACE_IMPORTANT_FROM = 3.5

WORKPLACE_ANSWERS = ["Not yet", "Beginner", "Comfortable", "Strong", "Expert"]
WORKPLACE_ANSWER_TO_LEVEL = {"Not yet": None, "Beginner": 1, "Comfortable": 3, "Strong": 4, "Expert": 5}

WORKPLACE_THEMES = [
    "Communication",
    "Thinking and learning",
    "Working with people",
    "Numbers and science",
    "Systems and technical work",
    "Managing time and resources",
]

# O*NET skill name -> (theme, plain-language question). The wording follows
# the O*NET definition of each skill, with examples from tech work.
WORKPLACE_QUESTIONS = {
    "Reading Comprehension": ("Communication",
        "Can you read technical documents, specs or reports and pick out what matters?"),
    "Active Listening": ("Communication",
        "In meetings, do you listen fully and ask questions to check you understood?"),
    "Writing": ("Communication",
        "Can you write clear emails, documentation or reports for different readers?"),
    "Speaking": ("Communication",
        "Can you explain your work clearly out loud, for example in a stand-up or a demo?"),
    "Critical Thinking": ("Thinking and learning",
        "Do you weigh the strengths and weaknesses of different solutions before choosing one?"),
    "Active Learning": ("Thinking and learning",
        "Do you pick up new information quickly and use it in your current and future work?"),
    "Learning Strategies": ("Thinking and learning",
        "Do you know how you learn new tools best, and can you use that to teach yourself or others?"),
    "Monitoring": ("Thinking and learning",
        "Do you keep track of how you, your team or a project is doing and correct course?"),
    "Complex Problem Solving": ("Thinking and learning",
        "Can you break down a large, unclear problem and work out a solution?"),
    "Judgment and Decision Making": ("Thinking and learning",
        "Do you weigh costs and benefits to choose the best option, for example between two designs?"),
    "Social Perceptiveness": ("Working with people",
        "Do you notice how others react, and understand why they react that way?"),
    "Coordination": ("Working with people",
        "Do you adjust your work to fit with what your teammates are doing?"),
    "Persuasion": ("Working with people",
        "Can you convince others to change their mind, for example to adopt your approach?"),
    "Negotiation": ("Working with people",
        "Can you bring people with different goals to an agreement?"),
    "Instructing": ("Working with people",
        "Can you teach others how to do something, for example onboarding a new teammate?"),
    "Service Orientation": ("Working with people",
        "Do you look for ways to help users, clients or colleagues?"),
    "Mathematics": ("Numbers and science",
        "Are you comfortable using math, such as statistics or algebra, to solve problems?"),
    "Science": ("Numbers and science",
        "Can you use scientific methods, such as forming and testing a hypothesis, to solve problems?"),
    "Operations Analysis": ("Systems and technical work",
        "Can you turn what users need into requirements for a product or system?"),
    "Technology Design": ("Systems and technical work",
        "Can you design or adapt tools and technology to meet what users need?"),
    "Programming": ("Systems and technical work",
        "Can you write computer programs for different purposes?"),
    "Troubleshooting": ("Systems and technical work",
        "Can you find the cause of errors or failures and decide what to do about them?"),
    "Quality Control Analysis": ("Systems and technical work",
        "Do you test products or code to check their quality, for example with reviews and tests?"),
    "Systems Analysis": ("Systems and technical work",
        "Can you work out how a system works and how changes will affect its results?"),
    "Systems Evaluation": ("Systems and technical work",
        "Can you decide how to measure a system's performance and what would improve it?"),
    "Operations Monitoring": ("Systems and technical work",
        "Do you watch dashboards, logs or gauges to make sure a system is working properly?"),
    "Installation": ("Systems and technical work",
        "Can you install software, hardware or equipment to a specification?"),
    "Equipment Selection": ("Systems and technical work",
        "Can you decide which tools or equipment a job needs?"),
    "Operation and Control": ("Systems and technical work",
        "Can you operate and control equipment or systems?"),
    "Equipment Maintenance": ("Systems and technical work",
        "Can you carry out routine maintenance on equipment?"),
    "Repairing": ("Systems and technical work",
        "Can you repair machines or systems using the right tools?"),
    "Time Management": ("Managing time and resources",
        "Do you manage your own time and other people's well, for example to meet deadlines?"),
    "Management of Financial Resources": ("Managing time and resources",
        "Can you plan and keep track of how money is spent on a piece of work?"),
    "Management of Material Resources": ("Managing time and resources",
        "Can you look after the equipment, facilities and materials a job needs?"),
    "Management of Personnel Resources": ("Managing time and resources",
        "Can you motivate, develop and direct people as they work?"),
}


def workplace_answer_for(level) -> str:
    """Map a saved proficiency (1-5, or nothing) to the closest answer."""
    if level is None or pd.isna(level):
        return "Not yet"
    level = int(level)
    if level <= 2:
        return "Beginner"
    if level == 3:
        return "Comfortable"
    if level == 4:
        return "Strong"
    return "Expert"


def load_workplace_skills(connection, user_id: int, goal_id: Optional[str]) -> pd.DataFrame:
    """Every Essential and Transferable skill, with its importance for the
    target occupation (if one is set) and the user's saved level."""
    with connection.session as session:
        rows = session.execute(text("""
            SELECT s.skill_id, s.skill_name, s.skill_category, s.onet_element_id,
                   os.importance, os.skill_level, us.proficiency
            FROM skills s
            LEFT JOIN occupation_skills os
              ON os.skill_id = s.skill_id AND os.occupation_id = :goal
            LEFT JOIN user_skills us
              ON us.skill_id = s.skill_id AND us.user_id = :user_id
            WHERE s.skill_category IN ('Essential', 'Transferable')
            ORDER BY s.onet_element_id
        """), {"goal": goal_id or "", "user_id": int(user_id)}).mappings().all()
    table = pd.DataFrame([dict(row) for row in rows])
    if table.empty:
        return table
    table["importance"] = pd.to_numeric(table["importance"], errors="coerce")
    themes = []
    questions = []
    for name in table["skill_name"]:
        theme, question = WORKPLACE_QUESTIONS.get(name, ("Systems and technical work", f"How strong is your {name.lower()}?"))
        themes.append(theme)
        questions.append(question)
    table["theme"] = themes
    table["question"] = questions
    return table


def save_workplace_answers(connection, user_id: int, changes: list) -> None:
    """changes: list of (skill_id, level or None). None removes the skill."""
    with connection.session as session:
        for skill_id, level in changes:
            if level is None:
                session.execute(text(
                    "DELETE FROM user_skills WHERE user_id = :user_id AND skill_id = :skill_id"
                ), {"user_id": int(user_id), "skill_id": int(skill_id)})
            else:
                session.execute(text("""
                    INSERT INTO user_skills (user_id, skill_id, proficiency)
                    VALUES (:user_id, :skill_id, :level)
                    ON DUPLICATE KEY UPDATE proficiency = VALUES(proficiency)
                """), {"user_id": int(user_id), "skill_id": int(skill_id), "level": int(level)})
        session.commit()


def render_workplace_skills(connection, current_user: dict, on_saved: Callable[[], None]) -> None:
    """The "Workplace skills" section for the signed-in user."""
    st.markdown("### Workplace skills")
    st.caption(
        "Employers in tech look for more than tools. O\\*NET rates these Essential and Transferable "
        "skills for every job, and the skill-gap analysis compares them with your answers. "
        "Answer honestly; you can change your answers at any time."
    )

    message = st.session_state.pop("ja_ws_saved", None)
    if message:
        st.success(message)

    goal_id = current_user.get("target_occupation_id")
    goal_id = str(goal_id) if goal_id is not None and pd.notna(goal_id) else ""
    goal_title = current_user.get("target_occupation") or ""
    try:
        skills = load_workplace_skills(connection, int(current_user["user_id"]), goal_id)
    except Exception as error:
        st.warning("The workplace skills could not be loaded.")
        st.caption(f"Database error: {type(error).__name__}")
        return
    if skills.empty:
        st.info("No Essential or Transferable skills were found in the skills table.")
        return

    important = skills["importance"] >= WORKPLACE_IMPORTANT_FROM
    show_all = True
    if goal_id and important.any():
        show_all = st.toggle(
            f"Show all {len(skills)} skills, not only the {int(important.sum())} that O\\*NET rates as "
            f"important for {goal_title}",
            value=False, key="ja_ws_show_all",
        )
    elif not goal_id:
        st.caption("Choose a target occupation (above, or on Profile Analysis) to see which of these matter most for it.")
    shown = skills if show_all else skills[important]
    shown = shown.sort_values(["importance", "onet_element_id"], ascending=[False, True], na_position="last")

    in_profile = int(shown["proficiency"].notna().sum())
    st.progress(int(round(in_profile / len(shown) * 100)),
                text=f"{in_profile} of {len(shown)} of these skills are in your profile")

    with st.form("ja_workplace_skills_form", border=True):
        theme_names = []
        for theme in WORKPLACE_THEMES:
            if (shown["theme"] == theme).any():
                theme_names.append(theme)
        tab_labels = []
        for theme in theme_names:
            tab_labels.append(f"{theme} ({int((shown['theme'] == theme).sum())})")

        answers = {}
        for tab, theme in zip(st.tabs(tab_labels), theme_names):
            with tab:
                for _, skill in shown[shown["theme"] == theme].iterrows():
                    question_col, answer_col = st.columns([1, 1], gap="medium", vertical_alignment="center")
                    with question_col:
                        st.markdown(f"**{skill['question']}**")
                        detail = f"O\\*NET: {skill['skill_name']} · {skill['skill_category']}"
                        if pd.notna(skill["importance"]) and goal_title:
                            detail += f" · importance for {goal_title}: {skill['importance']:.1f} / 5"
                        st.caption(detail)
                    with answer_col:
                        current = workplace_answer_for(skill["proficiency"])
                        answers[int(skill["skill_id"])] = (
                            current,
                            st.radio(
                                skill["skill_name"], WORKPLACE_ANSWERS, index=WORKPLACE_ANSWERS.index(current),
                                horizontal=True, label_visibility="collapsed",
                            ),
                        )
        submitted = st.form_submit_button("Save my answers", type="primary")

    if submitted:
        changes = []
        for skill_id, (before, after) in answers.items():
            if after != before:
                changes.append((skill_id, WORKPLACE_ANSWER_TO_LEVEL[after]))
        if not changes:
            st.info("Nothing changed.")
            return
        try:
            save_workplace_answers(connection, int(current_user["user_id"]), changes)
        except Exception as error:
            st.error("Could not save your answers. Check the MySQL connection.")
            st.caption(f"Database error: {type(error).__name__}")
            return
        on_saved()
        st.session_state["ja_ws_saved"] = (
            f"Saved {len(changes)} answer(s). Profile Analysis now counts these skills."
        )
        st.rerun()


# =============================================================================
# PROFILE ANALYSIS: "I HAVE IT" AND "NOT FOR ME" TICK BOXES
# Merged from jobavenir_missing_skills.py on December 11, 2026.
# Each row of the "What to learn next" tables has two tick boxes:
#     I have it    adds the skill to user_skills at the level chosen below the tables
#     Not for me   hides the skill from the gap lists and the missing-skills chart
# Hidden skills are stored in user_hidden_skills and can be shown again from the
# "Skills you marked as not for me" box. They still count in the O*NET target
# list, so "Target-skill coverage" stays an honest share of what O*NET lists;
# only "Skills to develop" leaves them out. File 1 creates the table; the check
# below also creates it on an older database, once per app start.
# =============================================================================
GAP_LEVEL_WORDS = ["Beginner", "Comfortable", "Strong", "Expert"]

HIDDEN_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS user_hidden_skills (
    user_id   BIGINT UNSIGNED NOT NULL,
    skill_id  BIGINT UNSIGNED NOT NULL,
    hidden_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, skill_id),
    KEY idx_user_hidden_skills_skill (skill_id),
    CONSTRAINT fk_hiddenskills_user FOREIGN KEY (user_id)
        REFERENCES app_users (user_id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_hiddenskills_skill FOREIGN KEY (skill_id)
        REFERENCES skills (skill_id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
"""

@st.cache_resource(show_spinner=False)
def _hidden_table_created(_connection) -> bool:
    """Run the CREATE once per app process. A failure raises, so it is not cached."""
    with _connection.session as session:
        session.execute(text(HIDDEN_TABLE_SQL))
        session.commit()
    return True


def ensure_hidden_table(connection) -> bool:
    """Create user_hidden_skills if it is missing. Returns True when it exists."""
    try:
        return _hidden_table_created(connection)
    except Exception as error:
        print(f"[JobAvenir] could not create user_hidden_skills: {error}", flush=True)
        return False


def load_hidden_skills(connection, user_id: int) -> set:
    """skill_ids this user marked as not for me (empty if the table is missing)."""
    if not ensure_hidden_table(connection):
        return set()
    hidden = set()
    with connection.session as session:
        rows = session.execute(
            text("SELECT skill_id FROM user_hidden_skills WHERE user_id = :user_id"),
            {"user_id": int(user_id)},
        )
        for row in rows:
            hidden.add(int(row[0]))
    return hidden


def save_gap_choices(connection, user_id: int, have_ids: list, level: int, hide_ids: list) -> None:
    """Add the 'I have it' skills to user_skills and store the 'Not for me' ones."""
    with connection.session as session:
        for skill_id in have_ids:
            session.execute(text("""
                INSERT INTO user_skills (user_id, skill_id, proficiency)
                VALUES (:user_id, :skill_id, :proficiency)
                ON DUPLICATE KEY UPDATE proficiency = VALUES(proficiency)
            """), {"user_id": int(user_id), "skill_id": int(skill_id), "proficiency": int(level)})
            # A skill the user now has should not also stay hidden
            session.execute(text("""
                DELETE FROM user_hidden_skills WHERE user_id = :user_id AND skill_id = :skill_id
            """), {"user_id": int(user_id), "skill_id": int(skill_id)})
        for skill_id in hide_ids:
            session.execute(text("""
                INSERT IGNORE INTO user_hidden_skills (user_id, skill_id)
                VALUES (:user_id, :skill_id)
            """), {"user_id": int(user_id), "skill_id": int(skill_id)})
        session.commit()


def unhide_skills(connection, user_id: int, skill_ids: list) -> None:
    with connection.session as session:
        for skill_id in skill_ids:
            session.execute(text("""
                DELETE FROM user_hidden_skills WHERE user_id = :user_id AND skill_id = :skill_id
            """), {"user_id": int(user_id), "skill_id": int(skill_id)})
        session.commit()


def show_gap_flash() -> None:
    """Show the message saved before the last rerun (what was added or hidden)."""
    message = st.session_state.pop("ja_pa_flash", None)
    if message:
        st.success(message)


def gap_editor_table(table: pd.DataFrame, columns: list, column_config: dict, key: str) -> pd.DataFrame:
    """One editable table: the info columns are locked, the two tick boxes are not."""
    shown = table[["skill_id"] + columns].copy()
    shown["have"] = False
    shown["hide"] = False
    config = dict(column_config)
    config["have"] = st.column_config.CheckboxColumn(
        "I have it", help="Add this skill to your profile at the level chosen below", width="small")
    config["hide"] = st.column_config.CheckboxColumn(
        "Not for me", help="Hide this skill from your gap lists (you can show it again later)", width="small")
    return st.data_editor(
        shown, hide_index=True, width="stretch", key=key,
        column_order=columns + ["have", "hide"],
        disabled=["skill_id"] + columns,
        column_config=config,
    )


def render_gap_tables(connection, user_id: int, tech_missing: pd.DataFrame, core_missing: pd.DataFrame,
                      tech_config: dict, core_config: dict, on_saved) -> None:
    """The two 'What to learn next' tables with tick boxes, inside one form.

    The tables sit one above the other at full width: side by side, the
    "Not for me" column fell off the right edge of a half-width table."""
    with st.form("ja_pa_gap_form", border=False):
        with st.container(border=True):
            st.markdown("**Technology skills**")
            if tech_missing.empty:
                st.caption("No missing technology skills.")
                tech_edit = None
            else:
                tech_edit = gap_editor_table(tech_missing, ["skill_name", "postings_mentioning", "hot_technology"],
                                    tech_config, "ja_pa_tech_editor")
        with st.container(border=True):
            st.markdown("**Essential and Transferable skills**")
            if core_missing.empty:
                st.caption("No missing Essential or Transferable skills.")
                core_edit = None
            else:
                core_edit = gap_editor_table(core_missing, ["skill_name", "skill_category", "importance"],
                                    core_config, "ja_pa_core_editor")
        level_word = st.radio(
            "Your level for the skills ticked under **I have it**", GAP_LEVEL_WORDS, index=1,
            horizontal=True, key="ja_pa_gap_level",
        )
        saved = st.form_submit_button("Save my choices", type="primary")

    if not saved:
        return
    have_ids, hide_ids, both = [], [], []
    for edited in [tech_edit, core_edit]:
        if edited is None:
            continue
        for _, row in edited.iterrows():
            if row["have"] and row["hide"]:
                both.append(str(row["skill_name"]))
            elif row["have"]:
                have_ids.append(int(row["skill_id"]))
            elif row["hide"]:
                hide_ids.append(int(row["skill_id"]))
    if both:
        st.warning("Tick only one box per skill. Both are ticked for: " + ", ".join(both) + ".")
        return
    if not have_ids and not hide_ids:
        st.info("Nothing ticked yet. Tick **I have it** or **Not for me** next to a skill, then save.")
        return
    try:
        save_gap_choices(connection, user_id, have_ids, WORKPLACE_ANSWER_TO_LEVEL[level_word], hide_ids)
    except Exception as error:
        st.error("Could not save these choices. Check the MySQL connection.")
        st.caption(f"Database error: {type(error).__name__}")
        return
    parts = []
    if have_ids:
        parts.append(f"added {len(have_ids)} skill{'s' if len(have_ids) != 1 else ''} to your profile "
                     f"({level_word.lower()})")
    if hide_ids:
        parts.append(f"hid {len(hide_ids)} skill{'s' if len(hide_ids) != 1 else ''} you marked as not for you")
    st.session_state["ja_pa_flash"] = "Saved: " + " and ".join(parts) + "."
    on_saved()
    st.rerun()


def render_hidden_box(connection, user_id: int, hidden: pd.DataFrame, on_saved) -> None:
    """Expander listing the hidden skills, with a way to show them again."""
    if hidden.empty:
        return
    with st.expander(f"Skills you marked as not for me ({len(hidden)})"):
        names = {}
        for _, skill in hidden.sort_values("skill_name").iterrows():
            names[int(skill["skill_id"])] = f"{skill['skill_name']} ({skill['skill_category']})"
        with st.form("ja_pa_unhide_form", border=False):
            chosen = st.multiselect(
                "Show these again in your gap lists", list(names),
                format_func=lambda key: names[key], placeholder="Choose skills",
            )
            again = st.form_submit_button("Show again")
        if again and chosen:
            try:
                unhide_skills(connection, user_id, chosen)
            except Exception as error:
                st.error("Could not update the hidden skills. Check the MySQL connection.")
                st.caption(f"Database error: {type(error).__name__}")
                return
            st.session_state["ja_pa_flash"] = (
                f"{len(chosen)} skill{'s are' if len(chosen) != 1 else ' is'} back in your gap lists.")
            on_saved()
            st.rerun()


# Make sure user_hidden_skills exists before any page uses it (once per app start).
ensure_hidden_table(connection)


# =============================================================================
# STICKY MAIN HEADER — PAGE TITLE, SIGN-IN, SIGN-UP
# =============================================================================
def navigate_to_auth(mode: str) -> None:
    """Open the Log in or Sign up page (drawn by auth.render_auth_page below)."""
    auth.open_auth_page("signup" if mode == "register" else "login")


def navigate_to_profile() -> None:
    st.session_state["ja_page"] = "My Profile"


# One compact navigation bar occupying Streamlit's built-in top header region.
# Only navigation callbacks are handled here; authentication is unchanged and
# can be integrated separately by the teammate responsible for login/sign-up.
def navigate_to_dashboard() -> None:
    auth.close_auth_page()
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

# Log in / Sign up page (jobavenir_auth.py). It replaces the page content
# until the visitor logs in, signs up, or goes back.
if current_user is None and st.session_state.get("ja_auth_request") in ("login", "signup"):
    auth.render_auth_page(connection, occupations)
    st.stop()

# With navigation in Streamlit's existing top bar, the old oversized spacer
# and floating Dashboard heading are not needed. All page content and queries
# below this point remain unchanged.

total_jobs = int(counts.iloc[0]["total_jobs"] or 0)
total_companies = int(counts.iloc[0]["total_companies"] or 0)
unique_job_skills = int(counts.iloc[0]["unique_job_skills"] or 0)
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
    metric_cols = st.columns(4, gap="small")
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
            # The 11 largest roles, and the rest added up at the bottom, keep the chart readable
            role_counts = role_counts.sort_values("Postings", ascending=True)
            if len(role_counts) > 12:
                rest = int(role_counts.iloc[:-11]["Postings"].sum())
                role_counts = pd.concat(
                    [pd.DataFrame([{"Role": "All other roles", "Postings": rest}]), role_counts.iloc[-11:]],
                    ignore_index=True,
                )
            fig = px.bar(
                role_counts,
                x="Postings",
                y="Role",
                orientation="h",
                text="Postings",
                color="Postings",
                color_continuous_scale=["#dcd8fb", "#8A79FC"],
            )
            fig.update_traces(textposition="outside", cliponaxis=False)
            fig.update_layout(coloraxis_showscale=False, yaxis_title="", xaxis_title="Postings")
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
            fig.update_traces(textposition="outside", cliponaxis=False)
            fig.update_xaxes(range=[0, float(top_skills["Postings"].max()) * 1.18])
            fig.update_layout(coloraxis_showscale=False, yaxis_title="", xaxis_title="Postings mentioning skill")
            style_figure(fig, 395)
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("No extracted job-skill links match the current filters.")

    with st.container(border=True, key="ja_salary_overview"):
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
            style_figure(fig, max(380, 34 * salary_data["role_category"].nunique() + 120))
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("No USD yearly salary records match these filters.")

    # Top industries and Top 5 hiring companies, side by side. Their style is set
    # in DASHBOARD_CHART_STYLE at the top of this file; the helpers are in the
    # "DASHBOARD: RANKED CHARTS" section.
    industries_col, companies_col = st.columns(2, gap="large")
    with industries_col, st.container(border=True, key="ja_extra_top_industries"):
        st.markdown("#### Top industries")
        industry_style = chosen_chart_style("top_industries")
        if filtered_jobs.empty:
            st.info("No postings match the current filters.")
        else:
            industry_counts = ranked_count_table(
                industry_names_of(filtered_jobs), 10, "Industry", len(filtered_jobs))
            draw_ranked_counts(industry_counts, "Industry", industry_style, DASHBOARD_COLOURS["top_industries"])
            st.caption("Jobicy's own industry for each posting (10 largest). "
                       "Shares are out of all postings in the current filters.")
    with companies_col, st.container(border=True, key="ja_extra_top_companies"):
        st.markdown("#### Top 5 hiring companies")
        company_style = chosen_chart_style("top_companies")
        if filtered_jobs.empty:
            st.info("No postings match the current filters.")
        else:
            company_counts = ranked_count_table(
                company_names_of(filtered_jobs), 5, "Company", len(filtered_jobs))
            draw_ranked_counts(company_counts, "Company", company_style, DASHBOARD_COLOURS["top_companies"])
            st.caption("Companies with the most collected postings. The Companies page has the full ranking.")


    st.markdown("## Job suggestions based on profile skills")
    if not profile_skills.empty:
        st.caption("Ranked by how many of your profile skills each posting mentions. This is a transparent skill-overlap score, not a machine-learning recommendation.")
    recs = recommended_jobs()
    if recs.empty:
        st.info("No postings match the current filters.")
    else:
        rec_table = recs.head(8).copy()
        rec_table = rec_table[
            ["job_title", "company_name", "role_category", "matched_skills",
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
        st.warning("No postings match the selected filters. Adjust the job area, role, seniority, skills or search filters in the sidebar.")
    else:
        display = filtered_jobs.copy()
        shown_columns = ["job_title", "company_name", "role_category", "job_level", "job_geo",
                         "skills", "salary_display", "published_at", "job_url"]
        if "matched_keywords" in display.columns:
            # Typed skills: most matches first, then newest
            display = display.sort_values(["matched_keyword_count", "published_at"],
                                          ascending=[False, False], na_position="last")
            shown_columns.insert(1, "matched_keywords")
            st.caption(f"{len(display):,} postings mention at least one of: {', '.join(skill_terms)}")
        display = display[shown_columns].rename(
            columns={
                "job_title": "Job title",
                "matched_keywords": "Your skills mentioned",
                "company_name": "Company",
                "role_category": "Role",
                "job_level": "Seniority",
                "job_geo": "Open to applicants in",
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
        company_search = st.text_input("Find a company", placeholder="Enter company name", key="ja_company_search")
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
        "Compares the skills in a profile with what O\\*NET lists for the target occupation, "
        "and with how often each skill appears in the collected job postings. Coverage is "
        "an exploratory project metric, not a professional qualification."
    )

    # Whose profile: the signed-in account, or a read-only example for visitors
    analysis_user = None
    can_edit = False
    if current_user is not None:
        analysis_user = dict(current_user)
        can_edit = True
    else:
        with st.container(border=True):
            st.markdown("**Log in or sign up to analyse your own skills.** Until then, look at an example profile below.")
            login_col, signup_col, _ = st.columns([1, 1, 3], gap="small")
            login_col.button("Log in", key="ja_pa_login", on_click=navigate_to_auth, args=("signin",), width="stretch")
            signup_col.button("Sign up", key="ja_pa_signup", type="primary", on_click=navigate_to_auth,
                              args=("register",), width="stretch")
            if not demo_users.empty:
                demo_labels = {}
                for _, demo in demo_users.iterrows():
                    goal_title = demo["target_occupation"] if pd.notna(demo["target_occupation"]) else "no target set"
                    demo_labels[int(demo["user_id"])] = f"{demo['display_name']} ({goal_title})"
                chosen_demo = st.selectbox(
                    "Example profile (read-only)", list(demo_labels),
                    format_func=lambda key: demo_labels[key], key="ja_pa_demo",
                )
                analysis_user = demo_users[demo_users["user_id"].astype(int) == int(chosen_demo)].iloc[0].to_dict()

    occupation_titles = dict(zip(
        occupations["occupation_id"].astype(str),
        occupations["occupation_title"].astype(str),
    ))

    if analysis_user is not None:
        goal_id = analysis_user.get("target_occupation_id")
        goal_id = str(goal_id) if goal_id is not None and pd.notna(goal_id) else ""

        # Signed-in users can choose or change the target occupation right here
        if can_edit:
            with st.expander(
                "Change target occupation" if goal_id else "Choose your target occupation",
                expanded=not goal_id,
            ):
                with st.form("ja_pa_goal_form", border=False):
                    goal_options = list(occupation_titles)
                    new_goal = st.selectbox(
                        "Target occupation",
                        goal_options,
                        index=goal_options.index(goal_id) if goal_id in goal_options else None,
                        format_func=lambda key: occupation_titles[key],
                        placeholder="Type to search O*NET occupations",
                    )
                    save_goal = st.form_submit_button("Save target occupation", type="primary")
                if save_goal and new_goal:
                    try:
                        with connection.session as session:
                            session.execute(text("""
                                UPDATE app_users SET target_occupation_id = :goal
                                WHERE user_id = :user_id AND is_demo = 0
                            """), {"goal": new_goal, "user_id": int(analysis_user["user_id"])})
                            session.commit()
                        clear_profile_cache()
                        st.rerun()
                    except Exception:
                        st.error("Could not save the target occupation. Check the MySQL connection.")

        if not goal_id:
            st.info("Choose a target occupation to see which skills it needs and which ones you already have.")
        else:
            if can_edit:
                user_skills_df, target_df = profile_skills.copy(), target_skills.copy()
            else:
                try:
                    user_skills_df, target_df = load_profile_data(int(analysis_user["user_id"]), goal_id)
                except Exception as exc:
                    user_skills_df, target_df = pd.DataFrame(), pd.DataFrame()
                    st.warning("The example profile could not be loaded.")
                    st.caption(f"Profile query error: {type(exc).__name__}")

            goal_title = occupation_titles.get(goal_id, goal_id)
            st.markdown(f"### {analysis_user['display_name']} → {goal_title}")
            if not can_edit:
                st.caption("Example profile from the demo data. Log in to see and edit your own.")

            if target_df.empty:
                st.info("No target skills met the project's skill-gap rule for this occupation.")
            else:
                target_df["have"] = target_df["proficiency"].notna()
                for column in ["importance", "skill_level", "postings_mentioning", "proficiency"]:
                    target_df[column] = pd.to_numeric(target_df[column], errors="coerce")
                target_df["postings_mentioning"] = target_df["postings_mentioning"].fillna(0).astype(int)
                target_df["hot_technology"] = target_df["hot_technology"].fillna(0).astype(int).astype(bool)
                # Skills the user marked "Not for me" (signed-in users only)
                hidden_ids = set()
                if can_edit:
                    try:
                        hidden_ids = load_hidden_skills(connection, int(analysis_user["user_id"]))
                    except Exception:
                        hidden_ids = set()
                target_df["hidden"] = (~target_df["have"]) & target_df["skill_id"].astype(int).isin(hidden_ids)
                hidden_count = int(target_df["hidden"].sum())
                needed = len(target_df)
                held = int(target_df["have"].sum())
                coverage = held / needed * 100 if needed else 0.0

                # 1. Summary
                a, b, c, d = st.columns(4, gap="small")
                a.metric("Target-skill coverage", f"{coverage:.0f}%",
                         help="Target skills already in the profile, out of all target skills.")
                b.metric("Skills you have", f"{held} of {needed}")
                c.metric("Skills to develop", f"{needed - held - hidden_count}",
                         help=(f"Leaves out the {hidden_count} skill(s) you marked as not for you."
                               if hidden_count else "Target skills not in the profile yet."))
                d.metric("Skills in the profile", f"{len(user_skills_df)}",
                         help="All skills saved in user_skills, including ones the target does not list.")

                # 2. Coverage by skill type
                st.markdown("#### Coverage by skill type")
                type_notes = {
                    "Technology": "Software and tools O\\*NET marks as in demand for this job",
                    "Essential": "Basic skills with O\\*NET importance of 3.5 or more",
                    "Transferable": "Cross-functional skills with O\\*NET importance of 3.5 or more",
                }
                type_cols = st.columns(3, gap="small")
                for type_col, category in zip(type_cols, ["Technology", "Essential", "Transferable"]):
                    part = target_df[target_df["skill_category"] == category]
                    with type_col, st.container(border=True):
                        st.markdown(f"**{category}**")
                        st.caption(type_notes[category])
                        if len(part):
                            part_held = int(part["have"].sum())
                            st.progress(int(round(part_held / len(part) * 100)),
                                        text=f"{part_held} of {len(part)} in the profile")
                        else:
                            st.caption("No target skills of this type.")

                # 3. What to learn next
                missing = target_df[~target_df["have"] & ~target_df["hidden"]].copy()
                if can_edit:
                    show_gap_flash()   # "Saved: added 2 skills ..." after the last save
                if missing.empty:
                    if hidden_count:
                        st.success("The profile lists every target skill except the ones you marked as not for you.")
                    else:
                        st.success("The profile already lists every target skill for this occupation.")
                else:
                    st.markdown("#### What to learn next")
                    st.caption(
                        "Technology skills are ranked by how many collected postings mention them, "
                        "then by O\\*NET's Hot Technology flag. Essential and Transferable skills are "
                        "ranked by O\\*NET importance."
                    )
                    tech_all = missing[missing["skill_category"] == "Technology"].sort_values(
                        ["postings_mentioning", "hot_technology", "skill_name"], ascending=[False, False, True]
                    )
                    core_all = missing[missing["skill_category"] != "Technology"].sort_values(
                        ["importance", "skill_level"], ascending=False
                    )
                    show_all = False
                    if len(tech_all) > 8 or len(core_all) > 8:
                        show_all = st.toggle(f"Show all {len(missing)} missing skills (not only the top 8 of each type)",
                                             key="ja_pa_show_all")
                    tech_missing = tech_all if show_all else tech_all.head(8)
                    core_missing = core_all if show_all else core_all.head(8)
                    tech_config = {
                        "skill_name": st.column_config.TextColumn("Skill", width="medium"),
                        "postings_mentioning": st.column_config.NumberColumn(
                            "Postings", help="Collected postings that mention the skill", width="small"),
                        "hot_technology": st.column_config.CheckboxColumn(
                            "Hot tech", help="O*NET Hot Technology", width="small"),
                    }
                    core_config = {
                        "skill_name": st.column_config.TextColumn("Skill", width="medium"),
                        "skill_category": st.column_config.TextColumn("Type", width="small"),
                        "importance": st.column_config.NumberColumn(
                            "Importance", help="O*NET importance, 1 to 5", format="%.1f", width="small"),
                    }

                    if can_edit:
                        # Tick boxes: "I have it" adds the skill, "Not for me" hides it (render_gap_tables above)
                        st.markdown(
                            "Already have one of these, or don't need it? Tick **I have it** or "
                            "**Not for me**, then **Save my choices**."
                        )
                        render_gap_tables(
                            connection, int(analysis_user["user_id"]), tech_missing, core_missing,
                            tech_config, core_config, clear_profile_cache,
                        )
                    else:
                        tech_col, core_col = st.columns(2, gap="large")
                        with tech_col, st.container(border=True):
                            st.markdown("**Technology skills**")
                            if tech_missing.empty:
                                st.caption("No missing technology skills.")
                            else:
                                st.dataframe(
                                    tech_missing[["skill_name", "postings_mentioning", "hot_technology"]],
                                    hide_index=True, width="stretch", column_config=tech_config,
                                )
                        with core_col, st.container(border=True):
                            st.markdown("**Essential and Transferable skills**")
                            if core_missing.empty:
                                st.caption("No missing Essential or Transferable skills.")
                            else:
                                st.dataframe(
                                    core_missing[["skill_name", "skill_category", "importance"]],
                                    hide_index=True, width="stretch", column_config=core_config,
                                )

                    in_market = missing[missing["postings_mentioning"] > 0].sort_values("postings_mentioning")
                    if not in_market.empty:
                        st.markdown("#### Missing skills employers mention")
                        fig = px.bar(
                            in_market, x="postings_mentioning", y="skill_name", orientation="h",
                            text="postings_mentioning", color="skill_category",
                            color_discrete_sequence=["#8A79FC", "#55b9a6", "#f1b76f"],
                            labels={"postings_mentioning": "Collected postings mentioning the skill",
                                    "skill_name": "", "skill_category": "Type"},
                        )
                        fig.update_traces(textposition="outside", cliponaxis=False)
                        style_figure(fig, max(260, 46 * len(in_market) + 90))
                        st.plotly_chart(fig, width="stretch")

                if can_edit:
                    render_hidden_box(connection, int(analysis_user["user_id"]),
                                           target_df[target_df["hidden"]], clear_profile_cache)

                # 4. Full checklist, one tab per skill type
                st.markdown("#### Full target-skill checklist")
                tab_categories = []
                for category in ["Technology", "Essential", "Transferable"]:
                    if (target_df["skill_category"] == category).any():
                        tab_categories.append(category)
                tab_labels = []
                for category in tab_categories:
                    tab_labels.append(f"{category} ({int((target_df['skill_category'] == category).sum())})")
                for tab, category in zip(st.tabs(tab_labels), tab_categories):
                    with tab:
                        part = target_df[target_df["skill_category"] == category].copy()
                        part["status"] = "Missing"
                        part.loc[part["have"], "status"] = "✅ In profile"
                        part.loc[part["hidden"], "status"] = "Not for me (hidden)"
                        part["your_level"] = ""
                        for index, value in part["proficiency"].items():
                            if pd.notna(value):
                                part.at[index, "your_level"] = f"{int(value)} / 5"
                        part = part.sort_values(["have", "skill_name"], ascending=[True, True])
                        if category == "Technology":
                            columns = ["skill_name", "status", "your_level", "hot_technology", "postings_mentioning"]
                        else:
                            columns = ["skill_name", "status", "your_level", "importance", "skill_level"]
                        st.dataframe(
                            part[columns], hide_index=True, width="stretch",
                            column_config={
                                "skill_name": st.column_config.TextColumn("Skill"),
                                "status": st.column_config.TextColumn("Status"),
                                "your_level": st.column_config.TextColumn("Your level"),
                                "hot_technology": st.column_config.CheckboxColumn("O*NET Hot Technology"),
                                "postings_mentioning": st.column_config.NumberColumn("Collected postings mentioning it"),
                                "importance": st.column_config.ProgressColumn(
                                    "Importance (1–5)", format="%.1f", min_value=1, max_value=5),
                                "skill_level": st.column_config.ProgressColumn(
                                    "Level needed (0–7)", format="%.1f", min_value=0, max_value=7),
                            },
                        )

            # 5. Collected jobs that use the profile's skills
            st.markdown("#### Collected jobs that use these skills")
            have_ids = set()
            if not user_skills_df.empty:
                for skill_id in user_skills_df["skill_id"]:
                    have_ids.add(int(skill_id))
            if not have_ids:
                st.info("Add skills to the profile to see collected jobs that mention them.")
            else:
                links = job_skill_links[job_skill_links["skill_id"].astype(int).isin(have_ids)]
                links = links[links["job_id"].astype(str).isin(set(filtered_jobs["job_id"].astype(str)))]
                if links.empty:
                    st.info(
                        "None of the profile's skills are among the keywords found in the collected postings "
                        "(Python, SQL, AWS, Tableau, Power BI, Excel, PostgreSQL, Snowflake, Docker, Java), "
                        "or the sidebar filters hide those jobs."
                    )
                else:
                    matched = links.groupby("job_id").agg(
                        matched_skills=("skill_name", lambda names: ", ".join(sorted(set(names.astype(str))))),
                        matched_count=("skill_id", "nunique"),
                    ).reset_index()
                    job_matches = filtered_jobs.merge(matched, on="job_id").sort_values(
                        ["matched_count", "published_at"], ascending=[False, False], na_position="last"
                    ).head(8)
                    st.caption("Ranked by how many of the profile's skills each posting mentions, then by date. "
                               "Use the sidebar to change the roles shown.")
                    st.dataframe(
                        job_matches[["job_title", "company_name", "role_category", "matched_skills",
                                     "salary_display", "job_url"]],
                        hide_index=True, width="stretch",
                        column_config={
                            "job_title": st.column_config.TextColumn("Job title"),
                            "company_name": st.column_config.TextColumn("Company"),
                            "role_category": st.column_config.TextColumn("Role"),
                            "matched_skills": st.column_config.TextColumn("Your skills it mentions"),
                            "salary_display": st.column_config.TextColumn("Salary"),
                            "job_url": st.column_config.LinkColumn("Posting", display_text="View / Apply ↗"),
                        },
                    )

    with st.expander("How the skill-gap analysis works"):
        st.markdown(
            """
            - **Target skills** come from O\\*NET 31.0 for the chosen occupation: Technology skills that O\\*NET marks
              **In Demand**, plus Essential (Basic) and Transferable (Cross-Functional) skills with importance **3.5 or more** (scale 1–5).
            - A target skill counts as **in the profile** when a matching `user_skills` row exists. The self-rated level (1–5)
              is shown but does not change the coverage percentage.
            - **Collected postings mentioning it** counts distinct `job_skills` links in the Jobicy data. Only 10 keywords are
              extracted from postings so far, so most Technology skills show 0.
            - Data: `app_users`, `user_skills`, the `occupation_skills` view, `job_skills` and `job_postings`.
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

        # Workplace skills questions (the "MY PROFILE: WORKPLACE SKILLS QUESTIONS"
        # section above). Delete this call to hide the section.
        render_workplace_skills(connection, current_user, clear_profile_cache)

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


