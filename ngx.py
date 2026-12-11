"""NGX Equities Monitor: every equity on the Nigerian Exchange with prices, share-count
history, US$ market cap and public vs insider ownership.

Run:  streamlit run ngx.py
"""
from __future__ import annotations

import html
from datetime import date, datetime

import altair as alt
import pandas as pd
import streamlit as st

import ngx_data as nd
import ngx_profile as npf
import profile_tab
import theme as th


th.themed_layout("NGX Equities Monitor")


# ---------- data ----------
@st.cache_data(show_spinner=False)
def snapshot() -> pd.DataFrame:
    return nd.load_snapshot()


@st.cache_data(ttl=3600, show_spinner=False)
def latest_list() -> dict:
    return nd.fetch_latest_list(known_symbols=set(snapshot()["symbol"]))


@st.cache_data(show_spinner=False)
def base_list(year: int) -> dict:
    """NGX's list for the last trading day of `year`. It never changes, so it is cached for good;
    a failed download raises, so it isn't cached and is retried on the next run."""
    res = nd.fetch_latest_list(today=date(year, 12, 31), lookback_days=12,
                               known_symbols=set(snapshot()["symbol"]))
    if not res["ok"] or res["as_of"].year != year:
        raise RuntimeError(res.get("message", f"No NGX list found for the end of {year}."))
    return res


def with_base(data: pd.DataFrame, as_of: date) -> tuple[pd.DataFrame, int, date, str | None]:
    """Attach the base price: the last close of the year before the latest data date."""
    year = as_of.year - 1
    if year in nd.SNAPSHOT_BASE:
        frame, base_date = nd.apply_base(data, year)
        return frame, year, base_date, None
    try:
        with st.spinner(f"Fetching NGX's year-end {year} list for base prices…"):
            res = base_list(year)
        frame, base_date = nd.apply_base(data, year, res)
        return frame, year, base_date, None
    except Exception as e:  # fall back to the latest year-end we hold, clearly labelled
        fb = max(nd.SNAPSHOT_BASE)
        frame, base_date = nd.apply_base(data, fb)
        return frame, fb, base_date, (f"Couldn't load NGX's year-end {year} list ({e}). "
                                      f"Changes are measured from {base_date:%d %b %Y} instead.")


@st.cache_data(ttl=3600, show_spinner=False)
def latest_fx() -> dict:
    return nd.fetch_usd_ngn()


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def company_directory() -> dict:
    """NGX company directory (profile + directors). Raises on failure so it isn't cached."""
    res = npf.fetch_directory()
    if not res["ok"]:
        raise RuntimeError(res["message"])
    return res["data"]


@st.cache_data(ttl=3600, show_spinner=False)
def company_filings(isin: str) -> pd.DataFrame:
    res = npf.fetch_filings(isin)
    if not res["ok"]:
        raise RuntimeError(res["message"])
    return res["data"]


def load_latest(force: bool = False) -> None:
    """Pull NGX's most recent list of equities into session state.

    Falls back to the bundled snapshot (or keeps the current data) if NGX can't be read.
    """
    if force:
        latest_list.clear()
        latest_fx.clear()
        base_list.clear()
        company_directory.clear()
        company_filings.clear()
    with st.spinner("Fetching NGX's latest list of equities…"):
        res = latest_list()
    if res["ok"]:
        merged, diff = nd.apply_latest(snapshot(), res["data"], res["as_of"])
        st.session_state.data = merged
        st.session_state.as_of = res["as_of"]
        extra = []
        if diff["added"]:
            extra.append("new: " + ", ".join(diff["added"]))
        if diff["missing"]:
            extra.append("not found in the list, kept at previous price: " + ", ".join(diff["missing"]))
        st.session_state.status = ("warning" if diff["missing"] else "success",
                                   res["message"] + (" (" + "; ".join(extra) + ")" if extra else ""))
    else:
        if "data" not in st.session_state:
            snap = snapshot()
            st.session_state.data = snap
            st.session_state.as_of = max(d for d in snap["latest_date"].dropna())
        st.session_state.status = (
            "warning",
            f"{res['message']} Showing data as of {st.session_state.as_of:%d %b %Y}, the last available.")
    st.session_state.refreshed_at = datetime.now()


if "data" not in st.session_state:
    load_latest()

# ---------- sidebar ----------
with st.sidebar:
    st.markdown("### NGX Equities Monitor")
    st.caption(f"Data as of {st.session_state.as_of:%d %b %Y}")
    if st.button("⟳  Refresh from NGX", help="Download NGX's latest List of Equities and update prices, shares and market caps"):
        load_latest(force=True)
        st.rerun()

    if st.session_state.refreshed_at:
        st.caption(f"Last checked NGX {st.session_state.refreshed_at:%d %b %Y %H:%M}")

    st.divider()
    with st.spinner("Fetching the latest naira rate…"):
        fx_info = latest_fx()
    # Keying the widget on the rate's date resets it to the new default after a refresh,
    # while any value you type is kept until then.
    fx = st.number_input("NGN per US$", min_value=1.0, value=round(fx_info["rate"], 2), step=1.0,
                         key=f"fx_{fx_info['date']}",
                         help="Used for US$ market cap. Defaults to the latest available rate; type to override.")
    st.caption(f"Default: ₦{fx_info['rate']:,.2f}, {fx_info['source']}, {fx_info['date']:%d %b %Y}")

    base = st.session_state.data
    sectors = sorted(base["sector"].dropna().unique())
    sel_sectors = st.multiselect("Sector", sectors, placeholder="All sectors")
    boards = sorted(base["board"].dropna().unique())
    sel_boards = st.multiselect("Board", boards, placeholder="All boards")
    query = st.text_input("Search company or ticker")

    st.divider()
    st.markdown("**Columns**")
    show_shares = st.checkbox("Share-count history", value=True)
    show_owner = st.checkbox("Public vs insider ownership", value=True)
    show_notes = st.checkbox("Notes and sources", value=False)

    th.sidebar_copyright()

as_of = st.session_state.as_of
data, base_year, base_date, base_warning = with_base(st.session_state.data, as_of)
share_cols = nd.history_columns(data, base_year)
first_year = nd.column_date(share_cols[0]).year if share_cols else base_year
base_lbl = f"{base_date:%d %b %Y}"
full = nd.recompute(data, fx, base_year, share_cols)
full["market_cap_usd_m"] = (full["market_cap_usd"] / 1e6).round(1)
df = full
if sel_sectors:
    df = df[df["sector"].isin(sel_sectors)]
if sel_boards:
    df = df[df["board"].isin(sel_boards)]
if query:
    q = query.lower()
    df = df[df["symbol"].str.lower().str.contains(q, regex=False)
            | df["company"].fillna("").str.lower().str.contains(q, regex=False)]

# ---------- masthead ----------
th.masthead(
    "Nigerian Exchange: every listed equity",
    f"Closing prices on {base_lbl} vs {as_of:%d %b %Y}, share counts since {first_year}, "
    f"US$ market cap at ₦{fx:,.2f}/$, and who owns the shares.",
    kicker="NGX · Equities Monitor",
)
tone, msg = st.session_state.status
getattr(st, tone)(msg)
if base_warning:
    st.warning(base_warning)

tab_market, tab_profile = st.tabs(["Market overview", "Company profile"])

with tab_market:
    # ---------- KPIs ----------
    ch = df["change_pct"].dropna()
    mcap_total = df["market_cap_usd"].sum()
    cov = df.loc[df["public_float_pct"].notna(), "market_cap_usd"].sum()
    med = ch.median() if len(ch) else float("nan")
    cols = st.columns(5)
    tiles = [
        th.kpi("Securities shown", f"{len(df):,}", f"of {len(st.session_state.data):,} listed"),
        th.kpi(f"Gainers since {base_lbl}", f"{(ch > 0).sum():,}", f"{len(ch):,} with both prices", "up"),
        th.kpi("Decliners", f"{(ch < 0).sum():,}", f"{(ch == 0).sum():,} unchanged", "down"),
        th.kpi("Median price change", f"{med:+.1f}%" if pd.notna(med) else "—", "unadjusted for dividends",
               "up" if med > 0 else "down" if med < 0 else ""),
        th.kpi("Market cap (US$)", f"${mcap_total / 1e9:,.1f}B",
               f"{cov / mcap_total:.0%} has ownership data" if mcap_total else ""),
    ]
    for c, t in zip(cols, tiles):
        c.markdown(t, unsafe_allow_html=True)

    # ---------- sector chart ----------
    th.section_header("Median price change by sector", f"{base_lbl} → {as_of:%d %b %Y}")
    sec = (df.dropna(subset=["change_pct", "sector"])
             .groupby("sector")
             .agg(median_change=("change_pct", "median"), stocks=("symbol", "count"))
             .reset_index())
    if sec.empty:
        st.caption("No stocks with prices on both dates match the current filters.")
    else:
        chart = (
            alt.Chart(sec)
            .mark_bar(cornerRadiusEnd=2)
            .encode(
                y=alt.Y("sector:N", sort="-x", title=None,
                        axis=alt.Axis(labelFont="Inter", labelColor=th.INK, labelLimit=240)),
                x=alt.X("median_change:Q", title="Median price change (%)",
                        axis=alt.Axis(labelFont="IBM Plex Mono", titleFont="Inter",
                                      gridColor=th.RULE, labelColor=th.MUTED, titleColor=th.MUTED)),
                color=alt.condition(alt.datum.median_change >= 0,
                                    alt.value(th.EMERALD), alt.value(th.BURGUNDY)),
                tooltip=[alt.Tooltip("sector:N", title="Sector"),
                         alt.Tooltip("median_change:Q", title="Median change %", format="+.1f"),
                         alt.Tooltip("stocks:Q", title="Stocks")],
            )
            .properties(height=max(220, 30 * len(sec)))
            .configure_view(strokeWidth=0)
            .configure(background="transparent")
        )
        st.altair_chart(chart, use_container_width=True)

    # ---------- table ----------
    th.section_header("All listed equities", "Click a column header to sort")
    sel_slot = st.empty()  # filled after the table, once the selection is known
    # Number formats come from nd.display_formats() via the Styler. Don't set format= here:
    # Streamlit's column_config format overrides the Styler's display values.
    cfg = {
        "symbol": st.column_config.TextColumn("Ticker", pinned=True),
        "company": st.column_config.TextColumn("Company", width="medium"),
        "sector": "Sector",
        "subsector": "Sub-sector",
        "board": "Board",
        "price_base": st.column_config.NumberColumn(f"Price {base_lbl} (₦)"),
        "price_latest": st.column_config.NumberColumn(f"Price {as_of:%d %b %Y} (₦)"),
        "change_pct": st.column_config.NumberColumn("Change"),
        "market_cap_usd_m": st.column_config.NumberColumn("Market cap (US$)"),
        **{c: st.column_config.NumberColumn(f"Shares {nd.column_date(c):%d %b %Y}")
           for c in share_cols},
        "shares_latest": st.column_config.NumberColumn(f"Shares {as_of:%d %b %Y}"),
        "shares_change_pct": st.column_config.NumberColumn(f"Share count Δ since {first_year}"),
        "public_float_pct": st.column_config.ProgressColumn("Held by public", format="%.1f%%", min_value=0, max_value=100),
        "insider_pct": st.column_config.NumberColumn("Held by insiders"),
        "ownership_as_of": "Ownership as of",
        "ownership_source": st.column_config.TextColumn("Ownership source", width="large"),
        "note": st.column_config.TextColumn("Note", width="large"),
    }
    order = ["symbol", "company", "sector", "subsector", "market_cap_usd_m", "price_latest",
             "price_base", "change_pct"]
    if show_shares:
        order += share_cols + ["shares_latest", "shares_change_pct"]
    if show_owner:
        order += ["public_float_pct", "insider_pct", "ownership_as_of"]
    if show_notes:
        order += ["ownership_source", "note"]

    table = df.sort_values("change_pct", ascending=False, na_position="last")
    view = table[order].reset_index(drop=True)
    styled = view.style.apply(nd.share_jump_styles, axis=None).format(nd.display_formats(view), na_rep="—")
    if show_shares:
        st.markdown(f"<div class='rd-note'><span style='color:{nd.JUMP_COLOR};font-weight:600'>Red</span> share counts "
                    f"are more than {nd.JUMP_THRESHOLD:.0%} above the previous year's.</div>", unsafe_allow_html=True)
    event = st.dataframe(styled, column_config=cfg, hide_index=True, use_container_width=True, height=640,
                         on_select="rerun", selection_mode="single-row", key="equities_table")
    picked = tuple(event.selection.rows) if event is not None else ()
    if picked != st.session_state.get("_last_pick", ()):
        st.session_state._last_pick = picked
        if picked and picked[0] < len(view):
            st.session_state.profile_symbol = view.iloc[picked[0]]["symbol"]
    if picked and picked[0] < len(view):
        r0 = view.iloc[picked[0]]
        sel_slot.markdown(
            f"<div class='rd-selected'>Selected: <span class='tk'>{html.escape(str(r0['symbol']))}</span> · "
            f"<span class='nm'>{html.escape(str(r0['company']))}</span>"
            f"<span class='hint'>Open the <b>Company profile</b> tab above for its profile, directors and filings.</span></div>",
            unsafe_allow_html=True)
    else:
        sel_slot.markdown("<div class='rd-selected empty'>No company selected. Tick the box at the left of a row, "
                          "then open the <b>Company profile</b> tab.</div>", unsafe_allow_html=True)

    export = (table.drop(columns=["market_cap_ngn", "market_cap_usd_m"], errors="ignore")
                  .rename(columns={"price_base": f"price_{base_date:%Y_%m_%d}",
                                   "shares_change_pct": f"shares_change_since_{first_year}_pct"}))
    export = export.loc[:, ~export.columns.duplicated()]
    st.download_button("Download table as CSV", export.to_csv(index=False).encode(),
                       file_name=f"ngx_equities_{as_of:%Y%m%d}.csv", mime="text/csv")

    adj = nd.PRICE_ADJUST.get(base_year, {})
    adj_txt = (" Adjusted for corporate actions: " + ", ".join(f"{k} base price × {v:g}" for k, v in adj.items()) + "."
               if adj else "")
    hist_txt = ", ".join(f"{nd.column_date(c):%d %b %Y}" for c in share_cols)
    with st.expander("How the numbers are built"):
        st.markdown(f"""
- **Prices and shares outstanding** come from NGX's *List of Equities* reports (doclib.ngxgroup.com). **Refresh** downloads the latest weekday list and updates the latest price, shares and market cap. A security missing from that list keeps its previous price and is flagged in *Notes*; new listings are added with blank sector and history.
- **Change** = latest price ÷ the closing price on the last trading day of the previous year ({base_lbl}) − 1, not adjusted for dividends, bonuses or rights issues.{adj_txt} The base date moves automatically: once the latest data is in a new year, the app downloads NGX's year-end list for the year just ended and uses its prices.
- **Market cap (US$)** = latest price × latest shares ÷ the NGN/US$ rate in the sidebar. It defaults to the latest CBN official central rate, falling back to a market rate and then ₦1,384.00 if CBN can't be reached, and you can type your own.
- **Share-count history** shows NGX's last five year-end lists: {hist_txt}.{" The 2022 figure uses 28 Dec 2022, the latest 2022 list available." if "shares_2022_12_28" in share_cols else ""}
- **Held by public vs insiders** follows NGX's free-float rule. Insiders are holders of 5% or more, directors and other influential holders. Figures come from each company's latest free-float declaration (date shown), so they are static and not changed by Refresh. Turn on *Notes and sources* to see where each one came from.
- **Company profile tab**: tick a row in the table (or pick a company in the tab) to see its NGX directory profile (nature of business, address, contacts, auditor, registrar, company secretary, dates incorporated and listed), board of directors, latest trading session and 52-week range, share-count history, ownership split, and every financial statement and disclosure filed with NGX, each linked to its PDF. NGX publishes statements as PDFs only, so figures aren't extracted.
""")

# ---------- company profile ----------
with tab_profile:
    profile_tab.render(full, as_of=as_of, base_lbl=base_lbl, share_cols=share_cols,
                       directory=company_directory, filings=company_filings)
