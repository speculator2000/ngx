"""Research-desk theme helpers shared across FC's Streamlit apps.

Palette: ink slate + ledger ivory, with emerald / antique gold / burgundy accents.
Type: Fraunces (display), Inter (body), IBM Plex Mono (figures).
"""
from datetime import date

import streamlit as st

INK = "#2B3B50"
IVORY = "#F6F4EE"
PAPER = "#EDEAE1"
RULE = "#D9D4C7"
EMERALD = "#33604F"
GOLD = "#B0925F"
BURGUNDY = "#8A4A4A"
MUTED = "#6B7685"

_CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,400;9..144,600&family=Inter:wght@400;500;600&family=IBM+Plex+Mono:wght@400;500&display=swap');

html, body, [class*="css"], .stMarkdown, .stText, p, li, label {{
    font-family: 'Inter', sans-serif;
    color: {INK};
}}
.stApp {{ background: {IVORY}; }}
.block-container {{ padding-top: 1.6rem; max-width: 1500px; }}

/* Dark sidebar */
section[data-testid="stSidebar"] {{ background: {INK}; }}
section[data-testid="stSidebar"] * {{ color: {IVORY} !important; }}
section[data-testid="stSidebar"] input, section[data-testid="stSidebar"] textarea {{
    color: {INK} !important; background: {IVORY} !important;
}}
section[data-testid="stSidebar"] [data-baseweb="select"] * {{ color: {INK} !important; }}
section[data-testid="stSidebar"] [data-baseweb="tag"] {{ background: {GOLD} !important; }}
section[data-testid="stSidebar"] [data-baseweb="tag"] * {{ color: {INK} !important; }}
section[data-testid="stSidebar"] hr {{ border-color: rgba(246,244,238,0.18); }}
section[data-testid="stSidebar"] .stButton button {{
    background: {GOLD}; color: {INK} !important; border: 0; font-weight: 600; width: 100%;
}}
section[data-testid="stSidebar"] .stButton button * {{ color: {INK} !important; }}
section[data-testid="stSidebar"] .stButton button:hover {{ background: #C4A877; }}

/* Masthead */
.rd-masthead {{ border-bottom: 3px double {INK}; padding-bottom: .7rem; margin-bottom: 1.2rem; }}
.rd-kicker {{ font-family: 'IBM Plex Mono', monospace; font-size: .74rem; letter-spacing: .14em;
              text-transform: uppercase; color: {GOLD}; }}
.rd-title {{ font-family: 'Fraunces', serif; font-weight: 600; font-size: 2.3rem; line-height: 1.1;
             color: {INK}; margin: .15rem 0 .3rem; }}
.rd-sub {{ color: {MUTED}; font-size: .95rem; }}

/* Section header */
.rd-section {{ display: flex; align-items: baseline; gap: .7rem; border-bottom: 1px solid {RULE};
               margin: 1.8rem 0 .8rem; padding-bottom: .35rem; }}
.rd-section h3 {{ font-family: 'Fraunces', serif; font-weight: 600; font-size: 1.35rem; margin: 0; color: {INK}; }}
.rd-section span {{ font-size: .85rem; color: {MUTED}; }}

/* KPI tiles */
.rd-kpi {{ background: #FFFFFF; border: 1px solid {RULE}; border-top: 3px solid {INK};
           padding: .8rem 1rem; border-radius: 2px; }}
.rd-kpi .lbl {{ font-size: .74rem; letter-spacing: .06em; text-transform: uppercase; color: {MUTED}; }}
.rd-kpi .val {{ font-family: 'IBM Plex Mono', monospace; font-size: 1.55rem; font-weight: 500; color: {INK}; }}
.rd-kpi .val.up {{ color: {EMERALD}; }}
.rd-kpi .val.down {{ color: {BURGUNDY}; }}
.rd-kpi .foot {{ font-size: .74rem; color: {MUTED}; }}

/* Data frames: figures in mono */
[data-testid="stDataFrame"] {{ font-family: 'IBM Plex Mono', monospace; }}

.rd-note {{ font-size: .82rem; color: {MUTED}; }}

/* Tabs: the active tab is a solid ink block with a gold underline.
   Streamlit >= ~1.50 renders tabs with react-aria ([data-testid="stTab"], aria-selected / data-selected);
   older versions used baseweb ([data-baseweb="tab"]). Both are covered. */
[data-testid="stTabs"] [role="tablist"],
.stTabs [data-baseweb="tab-list"] {{ gap: .4rem; border-bottom: 2px solid {INK}; }}
[data-testid="stTab"],
.stTabs [data-baseweb="tab"] {{ background: {PAPER} !important; padding: .55rem 1.3rem !important;
                                 border-radius: 3px 3px 0 0; height: auto !important; }}
[data-testid="stTab"] *,
.stTabs [data-baseweb="tab"] * {{ color: {MUTED} !important; font-family: 'Inter', sans-serif;
                                   font-weight: 500; font-size: .95rem; letter-spacing: .02em; }}
[data-testid="stTab"]:hover,
.stTabs [data-baseweb="tab"]:hover {{ background: {RULE} !important; }}
[data-testid="stTab"]:hover *,
.stTabs [data-baseweb="tab"]:hover * {{ color: {INK} !important; }}
[data-testid="stTab"][aria-selected="true"],
[data-testid="stTab"][data-selected="true"],
.stTabs [data-baseweb="tab"][aria-selected="true"] {{ background: {INK} !important;
                                                       box-shadow: inset 0 -4px 0 {GOLD}; }}
[data-testid="stTab"][aria-selected="true"] *,
[data-testid="stTab"][data-selected="true"] *,
.stTabs [data-baseweb="tab"][aria-selected="true"] * {{ color: {IVORY} !important; font-weight: 600; }}
/* hide Streamlit's own underline so only the gold one shows */
[data-testid="stTab"] .react-aria-SelectionIndicator,
.stTabs [data-baseweb="tab-highlight"],
.stTabs [data-baseweb="tab-border"] {{ display: none !important; }}

/* Selected-company banner above the market table */
.rd-selected {{ background: #FFFFFF; border: 1px solid {RULE}; border-left: 5px solid {GOLD};
                padding: .7rem 1rem; margin: .2rem 0 .6rem; border-radius: 2px; color: {INK}; }}
.rd-selected .tk {{ font-family: 'IBM Plex Mono', monospace; font-weight: 600; font-size: 1.15rem; }}
.rd-selected .nm {{ font-family: 'Fraunces', serif; font-size: 1.15rem; }}
.rd-selected .hint {{ display: block; font-size: .8rem; color: {MUTED}; margin-top: .15rem; }}
.rd-selected.empty {{ border-left-color: {RULE}; color: {MUTED}; font-size: .88rem; }}
.rd-sidebar-copy {{ margin-top: 1.4rem; padding-top: .6rem; border-top: 1px solid rgba(246,244,238,0.18);
                     font-size: .72rem; opacity: .75; }}
.rd-footer {{ margin-top: 2.5rem; padding-top: .6rem; border-top: 1px solid {RULE};
              font-size: .78rem; color: {MUTED}; }}
</style>
"""


def themed_layout(page_title: str, icon: str = "📈") -> None:
    """Set page config and inject the research-desk stylesheet. Call first."""
    st.set_page_config(page_title=page_title, page_icon=icon, layout="wide",
                       initial_sidebar_state="expanded")
    st.markdown(_CSS, unsafe_allow_html=True)


def masthead(title: str, subtitle: str = "", kicker: str = "") -> None:
    st.markdown(
        f"<div class='rd-masthead'><div class='rd-kicker'>{kicker}</div>"
        f"<div class='rd-title'>{title}</div><div class='rd-sub'>{subtitle}</div></div>",
        unsafe_allow_html=True,
    )


def section_header(title: str, note: str = "") -> None:
    st.markdown(f"<div class='rd-section'><h3>{title}</h3><span>{note}</span></div>",
                unsafe_allow_html=True)


def kpi(label: str, value: str, foot: str = "", tone: str = "") -> str:
    """Return HTML for one KPI tile (tone: '', 'up' or 'down')."""
    return (f"<div class='rd-kpi'><div class='lbl'>{label}</div>"
            f"<div class='val {tone}'>{value}</div><div class='foot'>{foot}</div></div>")


def copyright_line() -> str:
    """Copyright notice with the current year, e.g. 'ⓒ 2026 Alpha Logic LLC'."""
    return f"ⓒ {date.today().year} Alpha Logic LLC"


def footer() -> None:
    st.markdown(f"<div class='rd-footer'>{copyright_line()}</div>",
                unsafe_allow_html=True)


def sidebar_copyright() -> None:
    """Copyright line at the bottom of the sidebar, slightly smaller than sidebar text.

    Call inside a `with st.sidebar:` block, after the last sidebar widget.
    """
    st.markdown(f"<div class='rd-sidebar-copy'>{copyright_line()}</div>",
                unsafe_allow_html=True)
