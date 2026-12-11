"""Data layer for the NGX equities monitor.

- load_snapshot(): the bundled table (sectors, year-end share counts, ownership, 31 Dec 2025 prices).
- fetch_latest_list(): pulls NGX's latest "List of Equities" (shares outstanding) PDF from
  doclib.ngxgroup.com and parses each security's closing price and shares outstanding.
- apply_latest(): merges the fresh list into the snapshot and recomputes changes and market caps.

No Streamlit import here, so it can be tested on its own.
"""
from __future__ import annotations

import io
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
from pypdf import PdfReader
import requests

DATA_PATH = Path(__file__).parent / "data" / "ngx_prices.csv"
NGX_URL = "https://doclib.ngxgroup.com/DownloadsContent/SHARES%20OUTSTANDING%20FOR%20{d}.pdf"
HEADERS = {"User-Agent": "Mozilla/5.0 (NGX equities monitor; research use)"}

# Base prices for the year-to-date change come from the last trading day of the previous
# year. For 2025 the bundled snapshot already holds NGX's official 31 Dec 2025 closes; for any
# later year the app downloads that year-end list from NGX.
SNAPSHOT_BASE = {2025: ("price_2025_12_31", date(2025, 12, 31))}

# Corporate actions during the year that make raw prices incomparable with the base price,
# keyed by base year: multiply the base price by this factor before computing the change.
PRICE_ADJUST = {
    2025: {"STERLINGNG": 10.0},  # 1-for-10 share reconstruction, Oct 2026
}

YEAR_END_RE = re.compile(r"^shares_(\d{4})_(\d{2})_(\d{2})$")


def year_end_columns(frame: pd.DataFrame) -> list[str]:
    """Year-end share-count columns (shares_YYYY_MM_DD), oldest first."""
    return sorted(c for c in frame.columns if YEAR_END_RE.match(c))


def column_date(col: str) -> date:
    y, m, d = YEAR_END_RE.match(col).groups()
    return date(int(y), int(m), int(d))

# NGX's list has columns SYMBOL, SECURITY NAME, NOMINAL, CLOSING PRICE, SHARES, MARKET CAP,
# but the PDF text is messy: long names wrap onto extra lines (numbers end up on their own
# line), the ticker can be glued to the name ("ACCESSCORPACCESS HOLDINGS PLC"), and two
# numbers can be glued ("1,000,000.001,000,000.00"). So instead of reading line by line we
# scan the whole text for  PRICE  SHARES  MARKET_CAP  groups where price x shares reproduces
# the market cap, and assign each group to the ticker that comes before it.
TRIPLE_RE = re.compile(r"(?<![\d,.])(\d[\d,]*\.\d+)\s+(\d[\d,]*)\s+(\d[\d,]*\.\d+)(?![\d,])")
DATE_RE = re.compile(r"List of Equities as of Date\s*(\d{2}/\d{2}/\d{4})", re.I)
TOKEN_RE = re.compile(r"[A-Z][A-Z0-9]{1,24}")
# Lines that are page headers or section titles, never a security row.
HEADER_LINE_RE = re.compile(
    r"(?i)list of equities|security name|nominal|closing price|shares outstanding|"
    r"^\s*(premium|main|growth|asem|non[- ]interest|reit|etf)\b.*\bboard\b|^\s*page\s*\d")
# Words that begin header / section lines, never a ticker of a new listing.
NOT_TICKERS = {
    "LIST", "SYMBOL", "SECURITY", "NAME", "NOMINAL", "BOARD", "PREMIUM", "MAIN", "GROWTH",
    "ASEM", "PAGE", "REIT", "NON", "SECTOR", "AGRICULTURE", "CONGLOMERATES", "CONSTRUCTION",
    "CONSUMER", "FINANCIAL", "SERVICES", "HEALTHCARE", "ICT", "INDUSTRIAL", "INVESTMENT",
    "NATURAL", "OIL", "UTILITIES", "THE", "NIGERIAN", "NGX",
}


NUMERIC = [
    "price_2025_12_31", "price_latest", "change_pct", "shares_2021_12_31", "shares_2022_12_28",
    "shares_2023_12_29", "shares_2024_12_31", "shares_2025_12_31", "shares_latest",
    "shares_change_pct", "market_cap_usd", "public_float_pct", "insider_pct",
]


def load_snapshot(path: Path = DATA_PATH) -> pd.DataFrame:
    df = pd.read_csv(path)
    for c in NUMERIC + [c for c in year_end_columns(df) if c not in NUMERIC]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["latest_date"] = pd.to_datetime(df["latest_date"], errors="coerce").dt.date
    return df


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def _match_ticker(segment: str, known: set[str]) -> tuple[str | None, str]:
    """Find the ticker in the text before a number group; return (ticker, name).

    The ticker is the first word of the row's first line. Later lines are wrapped parts of
    the name, and names often contain other tickers ("TRANSCORP HOTELS", "JULIUS BERGER"),
    so we never look past the first matching line start.
    """
    lines = [ln.strip() for ln in segment.splitlines() if ln.strip()]
    lines = [ln for ln in lines if not HEADER_LINE_RE.search(ln)]
    for i, ln in enumerate(lines):
        first = TOKEN_RE.match(ln)
        if not first:
            continue
        tok, rest = first.group(), (ln[first.end():] + " " + " ".join(lines[i + 1:])).strip()
        if tok in known:
            return tok, rest
        glued = [k for k in known if tok.startswith(k) and len(tok) > len(k)]
        if glued:  # ticker printed against the name, e.g. ACCESSCORPACCESS HOLDINGS
            k = max(glued, key=len)
            return k, (tok[len(k):] + " " + rest).strip()
        if tok not in NOT_TICKERS and re.match(r"^[A-Z0-9]+$", tok):
            return tok, rest  # a new listing we don't know yet
    return None, ""


def parse_equities_pdf(pdf_bytes: bytes, known_symbols: set[str] | None = None
                       ) -> tuple[pd.DataFrame, date | None]:
    """Parse NGX's List of Equities PDF into symbol / name / price / shares rows."""
    known = set(known_symbols or [])
    text = "\n".join((pg.extract_text() or "") for pg in PdfReader(io.BytesIO(pdf_bytes)).pages)
    # Un-glue numbers printed without a gap, e.g. "1,000,000.001,000,000.00" (NGX uses 2 dp).
    text = re.sub(r"(\.\d{2})(?=\d)", r"\1 ", text)
    m = DATE_RE.search(text)
    as_of = datetime.strptime(m.group(1), "%d/%m/%Y").date() if m else None

    rows, prev_end = [], 0
    for m in TRIPLE_RE.finditer(text):
        price, shares, mcap = _num(m.group(1)), _num(m.group(2)), _num(m.group(3))
        if not mcap or abs(price * shares - mcap) / mcap > 0.02:
            continue  # not a price / shares / market-cap group
        segment = text[prev_end:m.start()]
        prev_end = m.end()
        # drop the trailing nominal value from the segment, e.g. "... PLC 0.50"
        segment = re.sub(r"[\d,]*\.?\d+\s*$", "", segment.strip())
        sym, name = _match_ticker(segment, known)
        if sym:
            rows.append({"symbol": sym, "name_ngx": re.sub(r"\s+", " ", name).strip(),
                         "price": price, "shares": shares})
    df = pd.DataFrame(rows, columns=["symbol", "name_ngx", "price", "shares"])
    return df.drop_duplicates("symbol", keep="last"), as_of


def fetch_latest_list(today: date | None = None, lookback_days: int = 10,
                      session: requests.Session | None = None,
                      known_symbols: set[str] | None = None) -> dict:
    """Walk back from today to the most recent NGX list that downloads and parses.

    Returns {"ok", "as_of", "url", "data", "message"}.
    """
    today = today or date.today()
    s = session or requests.Session()
    tried = []
    for i in range(lookback_days + 1):
        d = today - timedelta(days=i)
        if d.weekday() >= 5:  # no lists on weekends
            continue
        url = NGX_URL.format(d=d.strftime("%d-%m-%Y"))
        tried.append(d.isoformat())
        try:
            r = s.get(url, headers=HEADERS, timeout=30)
        except requests.RequestException as e:
            return {"ok": False, "message": f"Could not reach NGX ({e.__class__.__name__})."}
        if r.status_code != 200 or not r.content.startswith(b"%PDF"):
            continue
        data, as_of = parse_equities_pdf(r.content, known_symbols)
        found = set(data["symbol"]) & set(known_symbols or [])
        coverage = len(found) / len(known_symbols) if known_symbols else 1.0
        if len(data) < 100 or coverage < 0.9:  # a full list has ~150 equities
            return {"ok": False, "url": url,
                    "message": f"Downloaded the {d:%d %b %Y} list but could only read "
                               f"{len(data)} rows ({coverage:.0%} of known securities); kept the previous data."}
        return {"ok": True, "as_of": as_of or d, "url": url, "data": data,
                "message": f"Loaded {len(data)} securities from NGX's list for {(as_of or d):%d %b %Y}."}
    return {"ok": False, "message": "No NGX list found for: " + ", ".join(tried)}


def apply_base(df: pd.DataFrame, base_year: int, base: dict | None = None) -> tuple[pd.DataFrame, date | None]:
    """Set price_base (last close of base_year) and make sure that year's share count exists.

    base: a successful fetch_latest_list() result for the base year-end, or None to use the
    bundled snapshot (only possible for years in SNAPSHOT_BASE). Returns (frame, base_date).
    """
    out = df.copy()
    if base is not None:
        b = base["data"].set_index("symbol")
        base_date = base["as_of"]
        out["price_base"] = out["symbol"].map(b["price"])
        same_year = [c for c in year_end_columns(out) if c.startswith(f"shares_{base_year}_")]
        fresh_shares = out["symbol"].map(b["shares"])
        if same_year:  # keep the snapshot's figures, fill any gaps from NGX
            out[same_year[0]] = out[same_year[0]].fillna(fresh_shares)
        else:
            out[f"shares_{base_date:%Y_%m_%d}"] = fresh_shares
        return out, base_date
    if base_year in SNAPSHOT_BASE:
        col, base_date = SNAPSHOT_BASE[base_year]
        out["price_base"] = out[col]
        return out, base_date
    out["price_base"] = float("nan")
    return out, None


def history_columns(frame: pd.DataFrame, base_year: int, n: int = 5) -> list[str]:
    """The last n year-end share columns up to and including base_year."""
    return [c for c in year_end_columns(frame) if column_date(c).year <= base_year][-n:]


def recompute(df: pd.DataFrame, fx_ngn_per_usd: float, base_year: int,
              share_cols: list[str]) -> pd.DataFrame:
    out = df.copy()
    adj = out["symbol"].map(PRICE_ADJUST.get(base_year, {})).fillna(1.0)
    out["change_pct"] = ((out["price_latest"] / (out["price_base"] * adj)) - 1) * 100
    first = share_cols[0] if share_cols else None
    out["shares_change_pct"] = ((out["shares_latest"] / out[first] - 1) * 100) if first else float("nan")
    out["market_cap_ngn"] = out["price_latest"] * out["shares_latest"]
    out["market_cap_usd"] = out["market_cap_ngn"] / fx_ngn_per_usd
    return out


def apply_latest(snapshot: pd.DataFrame, latest: pd.DataFrame, as_of: date) -> tuple[pd.DataFrame, dict]:
    """Overwrite latest price / shares from a fresh NGX list.

    Securities not found in the fresh list are KEPT with their previous price and date and
    flagged, because a missing row is far more often a parsing gap than a delisting. New
    listings are added with what the list gives (sector etc. left blank).
    """
    snap = snapshot.set_index("symbol").copy()
    fresh = latest.set_index("symbol")
    missing = sorted(set(snap.index) - set(fresh.index))
    added = sorted(set(fresh.index) - set(snap.index))

    common = snap.index.intersection(fresh.index)
    snap.loc[common, "price_latest"] = fresh.loc[common, "price"]
    snap.loc[common, "shares_latest"] = fresh.loc[common, "shares"]
    snap.loc[common, "latest_date"] = as_of
    if missing:
        flag = f"Not found in NGX's list for {as_of:%d %b %Y}; showing the previous price."
        snap.loc[missing, "note"] = [
            (f"{flag} {n}" if isinstance(n, str) and n else flag) for n in snap.loc[missing, "note"]]

    if added:
        new = pd.DataFrame({
            "company": fresh.loc[added, "name_ngx"].str.title(),
            "price_latest": fresh.loc[added, "price"],
            "shares_latest": fresh.loc[added, "shares"],
            "latest_date": as_of,
            "note": "New on NGX's list since the snapshot; sector and history not yet filled in.",
        }, index=pd.Index(added, name="symbol"))
        snap = pd.concat([snap, new])

    return snap.reset_index(), {"missing": missing, "added": added}


# ---------- table styling ----------
JUMP_THRESHOLD = 0.10          # flag a share count more than 10% above the prior year's
JUMP_COLOR = "#C0392B"         # red


def share_sequence(frame: pd.DataFrame) -> list[str]:
    """Share-count columns in time order: year-ends, then the latest."""
    return year_end_columns(frame) + (["shares_latest"] if "shares_latest" in frame.columns else [])


def share_jump_styles(frame: pd.DataFrame) -> pd.DataFrame:
    """CSS per cell: red text where shares outstanding rose > JUMP_THRESHOLD vs the prior year."""
    css = pd.DataFrame("", index=frame.index, columns=frame.columns)
    cols = share_sequence(frame)
    for prev, cur in zip(cols, cols[1:]):
        jump = frame[cur] > frame[prev] * (1 + JUMP_THRESHOLD)  # NaN compares False
        css.loc[jump, cur] = f"color: {JUMP_COLOR}; font-weight: 600"
    return css


def display_formats(frame: pd.DataFrame) -> dict:
    """Number formats for the styled table (Styler shows these instead of raw floats)."""
    fmt = {
        "price_base": "{:,.2f}", "price_latest": "{:,.2f}", "change_pct": "{:+.1f}%",
        "market_cap_usd_m": "${:,.1f}M", "shares_change_pct": "{:+.1f}%",
        "public_float_pct": "{:.1f}%", "insider_pct": "{:.1f}%",
        **{c: "{:,.0f}" for c in share_sequence(frame)},
    }
    return {c: f for c, f in fmt.items() if c in frame.columns}


# ---------- exchange rate ----------
CBN_FX_URL = "https://www.cbn.gov.ng/api/GetAllExchangeRates"
FALLBACK_FX_URL = "https://open.er-api.com/v6/latest/USD"
SNAPSHOT_FX = {"rate": 1384.00, "date": date(2026, 12, 2),
               "source": "NFEM close (snapshot default)"}


def fetch_usd_ngn(session: requests.Session | None = None) -> dict:
    """Latest official NGN per US$.

    1. CBN's published exchange-rate table (central rate for US DOLLAR, latest date).
    2. open.er-api.com market rate, if CBN can't be reached.
    3. The snapshot default.
    Returns {"rate", "date", "source"}.
    """
    s = session or requests.Session()
    try:
        r = s.get(CBN_FX_URL, headers=HEADERS, timeout=45)
        r.raise_for_status()
        usd = [x for x in r.json() if str(x.get("currency", "")).strip().upper() == "US DOLLAR"]
        if usd:
            latest = max(usd, key=lambda x: x["ratedate"])
            return {"rate": float(latest["centralrate"]),
                    "date": datetime.strptime(latest["ratedate"][:10], "%Y-%m-%d").date(),
                    "source": "CBN official central rate"}
    except (requests.RequestException, ValueError, KeyError, TypeError):
        pass
    try:
        r = s.get(FALLBACK_FX_URL, headers=HEADERS, timeout=20)
        r.raise_for_status()
        j = r.json()
        if j.get("result") == "success" and "NGN" in j.get("rates", {}):
            return {"rate": float(j["rates"]["NGN"]),
                    "date": datetime.fromtimestamp(j["time_last_update_unix"], timezone.utc).date(),
                    "source": "open.er-api.com market rate (CBN unavailable)"}
    except (requests.RequestException, ValueError, KeyError, TypeError):
        pass
    return dict(SNAPSHOT_FX)
