"""Company profile tab: everything available for one selected security."""
from __future__ import annotations

import html
from datetime import date
from typing import Callable

import altair as alt
import pandas as pd
import streamlit as st

import ngx_data as nd
import ngx_profile as npf
import theme as th


def _money(v, prefix="₦", dp=2) -> str:
    return "—" if v is None or pd.isna(v) else f"{prefix}{v:,.{dp}f}"


def _pct(v, signed=True) -> str:
    return "—" if v is None or pd.isna(v) else (f"{v:+.1f}%" if signed else f"{v:.1f}%")


def _big_ngn(v) -> str:
    if v is None or pd.isna(v):
        return "—"
    for div, unit in ((1e12, "tn"), (1e9, "bn"), (1e6, "m")):
        if abs(v) >= div:
            return f"₦{v / div:,.2f}{unit}"
    return f"₦{v:,.0f}"


def render(full: pd.DataFrame, *, as_of: date, base_lbl: str, share_cols: list[str],
           directory: Callable[[], dict], filings: Callable[[str], pd.DataFrame]) -> None:
    symbols = sorted(full["symbol"].dropna().unique())
    if not symbols:
        st.info("No securities loaded.")
        return
    names = full.set_index("symbol")["company"].to_dict()
    if st.session_state.get("profile_symbol") not in symbols:
        st.session_state.profile_symbol = symbols[0]
    sym = st.selectbox("Company", symbols, key="profile_symbol",
                       format_func=lambda s: f"{s} · {names.get(s) or ''}",
                       help="Or tick a row in the Market overview table to pick it here.")
    row = full.loc[full["symbol"] == sym].iloc[0]

    # NGX directory record (profile, directors, trading stats)
    rec, dir_msg = {}, None
    try:
        with st.spinner("Loading NGX company directory…"):
            rec = directory().get(sym.upper(), {})
        if not rec:
            dir_msg = f"{sym} isn't in NGX's company directory, so profile details aren't available."
    except Exception as e:  # network / API failure
        dir_msg = f"Couldn't reach NGX's company directory ({e}). Showing the data held in this app only."
    stats = npf.trading_stats(rec) if rec else {}

    # ---------- header ----------
    company = npf.clean_text(rec.get("CompanyName")) or row.get("company") or sym
    bits = [sym, row.get("sector"), row.get("subsector"), row.get("board")]
    th.section_header(html.escape(str(company)), " · ".join(html.escape(str(b)) for b in bits if b and pd.notna(b)))
    if dir_msg:
        st.warning(dir_msg)

    ch = row.get("change_pct")
    hi, lo = stats.get("high_52w"), stats.get("low_52w")
    rng = f"{_money(lo)} – {_money(hi)}" if hi is not None and lo is not None else "—"
    pub = row.get("public_float_pct")
    tiles = [
        th.kpi(f"Price {as_of:%d %b %Y}", _money(row.get("price_latest")), f"{base_lbl}: {_money(row.get('price_base'))}"),
        th.kpi(f"Change since {base_lbl}", _pct(ch), "unadjusted for dividends",
               "up" if pd.notna(ch) and ch > 0 else "down" if pd.notna(ch) and ch < 0 else ""),
        th.kpi("Market cap (US$)", "—" if pd.isna(row.get("market_cap_usd")) else f"${row['market_cap_usd'] / 1e6:,.1f}M",
               _big_ngn(row.get("market_cap_ngn"))),
        th.kpi("52-week range", rng, "NGX, delayed" if rec else ""),
        th.kpi("Held by public", _pct(pub, signed=False),
               f"insiders {_pct(row.get('insider_pct'), signed=False)}" if pd.notna(pub) else "no free-float data"),
    ]
    for c, t in zip(st.columns(5), tiles):
        c.markdown(t, unsafe_allow_html=True)
    if isinstance(row.get("note"), str) and row["note"].strip():
        st.markdown(f"<div class='rd-note'>{html.escape(row['note'])}</div>", unsafe_allow_html=True)

    # ---------- profile + board ----------
    left, right = st.columns([3, 2], gap="large")
    with left:
        th.section_header("Company profile", "From NGX's company directory")
        prof = npf.profile_rows(rec) if rec else pd.DataFrame(columns=["Item", "Detail"])
        if prof.empty:
            prof = pd.DataFrame([{"Item": "Company name", "Detail": row.get("company")},
                                 {"Item": "Sector", "Detail": row.get("sector")},
                                 {"Item": "Sub-sector", "Detail": row.get("subsector")},
                                 {"Item": "Board", "Detail": row.get("board")}]).dropna()
        st.dataframe(prof, hide_index=True, use_container_width=True,
                     column_config={"Item": st.column_config.TextColumn(width="small"),
                                    "Detail": st.column_config.TextColumn(width="large")})
    with right:
        directors = rec.get("directors", []) if rec else []
        th.section_header("Board of directors", f"{len(directors)} listed by NGX" if directors else "")
        if directors:
            st.markdown("\n".join(f"- {html.escape(d)}" for d in directors))
        else:
            st.caption("NGX's directory doesn't list the board for this company. The latest annual report "
                       "(in the filings below) names the directors.")

        th.section_header("Shareholding", "Free-float declaration")
        if pd.notna(pub):
            own = pd.DataFrame({"holder": ["Public (free float)", "Insiders"],
                                "pct": [pub, row.get("insider_pct")]}).dropna()
            bar = (alt.Chart(own).mark_bar(cornerRadiusEnd=2)
                   .encode(x=alt.X("pct:Q", title=None, scale=alt.Scale(domain=[0, 100]),
                                   axis=alt.Axis(labelFont="IBM Plex Mono", labelColor=th.MUTED, gridColor=th.RULE)),
                           y=alt.Y("holder:N", title=None, axis=alt.Axis(labelFont="Inter", labelColor=th.INK)),
                           color=alt.Color("holder:N", legend=None,
                                           scale=alt.Scale(range=[th.EMERALD, th.GOLD])),
                           tooltip=[alt.Tooltip("holder:N", title="Holder"),
                                    alt.Tooltip("pct:Q", title="%", format=".2f")])
                   .properties(height=90).configure_view(strokeWidth=0).configure(background="transparent"))
            st.altair_chart(bar, use_container_width=True)
            asof = row.get("ownership_as_of")
            src = row.get("ownership_source")
            st.caption(" · ".join(str(x) for x in (f"As of {asof}" if pd.notna(asof) else None,
                                                    src if isinstance(src, str) else None) if x))
        else:
            st.caption("No free-float figure collected for this company yet.")

    # ---------- trading ----------
    if rec:
        th.section_header("Trading", "NGX's latest session, delayed at least 30 minutes")
        trade = pd.DataFrame([
            {"Item": "Last price", "Value": _money(stats["price"])},
            {"Item": "Change on day", "Value": _pct(stats["change_pct"])},
            {"Item": "Previous close", "Value": _money(stats["prev_close"])},
            {"Item": "Open", "Value": _money(stats["open"])},
            {"Item": "Day's high / low", "Value": f"{_money(stats['day_high'])} / {_money(stats['day_low'])}"},
            {"Item": "Volume (shares)", "Value": "—" if stats["volume"] is None else f"{stats['volume']:,.0f}"},
            {"Item": "Value traded", "Value": _big_ngn(stats["value"])},
            {"Item": "52-week high", "Value": _money(hi) + (f" ({stats['high_52w_date']:%d %b %Y})" if stats["high_52w_date"] else "")},
            {"Item": "52-week low", "Value": _money(lo) + (f" ({stats['low_52w_date']:%d %b %Y})" if stats["low_52w_date"] else "")},
            {"Item": "Market cap (NGX)", "Value": _big_ngn(stats["market_cap_ngn"])},
        ])
        st.dataframe(trade, hide_index=True, use_container_width=True)

    # ---------- share count history ----------
    th.section_header("Shares outstanding", "Year-end NGX lists and the latest")
    hist = [{"date": nd.column_date(c), "label": f"{nd.column_date(c):%b %Y}", "shares": row.get(c)} for c in share_cols]
    hist.append({"date": as_of, "label": f"{as_of:%d %b %Y}", "shares": row.get("shares_latest")})
    hist = pd.DataFrame(hist).dropna(subset=["shares"])
    if hist.empty:
        st.caption("No share-count history.")
    else:
        hist["prev"] = hist["shares"].shift()
        hist["jump"] = hist["shares"] > hist["prev"] * (1 + nd.JUMP_THRESHOLD)
        chart = (alt.Chart(hist).mark_bar(cornerRadiusEnd=2)
                 .encode(x=alt.X("label:N", sort=list(hist["label"]), title=None,
                                 axis=alt.Axis(labelFont="Inter", labelColor=th.INK, labelAngle=0)),
                         y=alt.Y("shares:Q", title="Shares",
                                 axis=alt.Axis(format="~s", labelFont="IBM Plex Mono", labelColor=th.MUTED,
                                               titleColor=th.MUTED, gridColor=th.RULE)),
                         color=alt.condition(alt.datum.jump, alt.value(nd.JUMP_COLOR), alt.value(th.INK)),
                         tooltip=[alt.Tooltip("label:N", title="Date"), alt.Tooltip("shares:Q", title="Shares", format=",")])
                 .properties(height=240).configure_view(strokeWidth=0).configure(background="transparent"))
        st.altair_chart(chart, use_container_width=True)
        st.caption(f"Red bars: more than {nd.JUMP_THRESHOLD:.0%} above the previous count.")

    # ---------- filings / financials ----------
    th.section_header("Financial statements", "Filed with NGX, newest first")
    isin = npf.clean_text(rec.get("InternationSecIN")) if rec else None
    docs = None
    if not isin:
        st.caption("No ISIN for this security in NGX's directory, so its filings can't be looked up.")
    else:
        try:
            with st.spinner("Loading filings from NGX…"):
                docs = filings(isin)
        except Exception as e:
            st.warning(f"Couldn't load filings from NGX ({e}).")
    link_cfg = {"date": st.column_config.DateColumn("Filed", format="DD MMM YYYY"),
                "period": "Period", "type": "Type", "title": st.column_config.TextColumn("Document", width="large"),
                "url": st.column_config.LinkColumn("PDF", display_text="Open")}
    if docs is not None:
        fin = docs[docs["is_financials"]]
        if fin.empty:
            st.caption("No financial statements found in NGX's filings for this company.")
        else:
            st.dataframe(fin[["date", "period", "title", "url"]], hide_index=True,
                         use_container_width=True, column_config=link_cfg, height=min(420, 38 + 35 * len(fin)))
            latest = fin.iloc[0]
            st.markdown(f"<div class='rd-note'>Latest: <b>{html.escape(latest['title'])}</b>"
                        f"{' (' + latest['period'] + ')' if latest['period'] else ''}"
                        f"{', filed ' + format(latest['date'], '%d %b %Y') if pd.notna(latest['date']) else ''}. NGX publishes statements as PDFs only, so figures "
                        f"aren't extracted here; open the PDF for the income statement and balance sheet."
                        f"</div>", unsafe_allow_html=True)
        other = docs[~docs["is_financials"]]
        with st.expander(f"Other disclosures ({len(other)})"):
            types = sorted(other["type"].dropna().unique())
            pick = st.multiselect("Type", types, key=f"disc_types_{sym}")
            shown = other[other["type"].isin(pick)] if pick else other
            st.dataframe(shown[["date", "type", "title", "url"]], hide_index=True, use_container_width=True,
                         column_config=link_cfg, height=min(420, 38 + 35 * max(len(shown), 1)))

    st.markdown(f"[Open {html.escape(sym)} on ngxgroup.com ↗]({npf.PROFILE_PAGE.format(symbol=sym)})")
