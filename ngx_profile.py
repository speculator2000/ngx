"""Company details for the profile tab, from NGX's own public data (no Streamlit import).

- fetch_directory(): NGX's company directory API. One call returns every listed security with
  its ISIN, profile (nature of business, address, contacts, auditor, registrar, company
  secretary), board of directors, dates listed / incorporated and trading stats (52-week range,
  volume, value).
- fetch_filings(isin): the company's filings from NGX's document library (financial statements,
  earnings releases, board meetings, corporate actions...), newest first, each with a PDF link.

NGX publishes financial statements only as PDFs, so the "financials" here are the list of
statements (with period labels) rather than extracted figures.
"""
from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime

import pandas as pd
import requests

DIRECTORY_URL = "https://doclib.ngxgroup.com/REST/api/issuers/companydirectory"
FILINGS_URL = ("https://doclib.ngxgroup.com/_api/Web/Lists/GetByTitle('XFinancial_News')/items/"
               "?$select=URL,Modified,InternationSecIN,Type_of_Submission"
               "&$orderby=Modified%20desc&$filter=InternationSecIN%20eq%20'{isin}'&$top={top}")
PROFILE_PAGE = "https://ngxgroup.com/exchange/data/company-profile/?symbol={symbol}&directory=companydirectory"
HEADERS = {"User-Agent": "Mozilla/5.0 (NGX Equities Monitor)", "Accept": "application/json, */*"}

NS = {"a": "http://www.w3.org/2005/Atom",
      "d": "http://schemas.microsoft.com/ado/2007/08/dataservices",
      "m": "http://schemas.microsoft.com/ado/2007/08/dataservices/metadata"}

# Directory fields shown on the profile tab, in order: (API field, label)
PROFILE_FIELDS = [
    ("CompanyName", "Company name"),
    ("InternationSecIN", "ISIN"),
    ("MarketClassification", "Board"),
    ("Sector", "Sector"),
    ("SubSector", "Sub-sector"),
    ("NatureofBusiness", "Nature of business"),
    ("DateOfIncorporation", "Incorporated"),
    ("DateListed", "Listed on NGX"),
    ("CompanyAddress", "Address"),
    ("Telephone", "Telephone"),
    ("Email", "Email"),
    ("Website", "Website"),
    ("CompanySecretary", "Company secretary"),
    ("Auditor", "Auditor"),
    ("Registrars", "Registrar"),
]


# ---------- cleaning ----------
def clean_text(v) -> str | None:
    """Unescape HTML entities, strip stray quotes/whitespace; blank → None."""
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    s = html.unescape(str(v)).replace("\t", " ").strip().strip('"').strip()
    s = re.sub(r"\s+", " ", s)
    return s or None


def clean_date(v) -> date | None:
    if not v:
        return None
    try:
        return datetime.fromisoformat(str(v)[:19]).date()
    except ValueError:
        return None


def split_directors(v) -> list[str]:
    """'Abdu Dantata , Aliko Dangote , ...' → ['Abdu Dantata', 'Aliko Dangote', ...]."""
    s = clean_text(v)
    if not s:
        return []
    names = [re.sub(r"\s+", " ", n).strip(" ,;") for n in re.split(r"\s*[,;]\s*", s)]
    out, seen = [], set()
    for n in names:
        if n and n.lower() not in seen:
            seen.add(n.lower())
            out.append(n)
    return out


def website_url(v) -> str | None:
    s = clean_text(v)
    if not s:
        return None
    s = s.replace(" ", "")
    return s if s.lower().startswith("http") else "https://" + s


# ---------- company directory ----------
def parse_directory(records: list[dict]) -> dict[str, dict]:
    """Directory JSON → {symbol: record}. Keeps the raw fields plus cleaned helpers."""
    out = {}
    for r in records or []:
        sym = clean_text(r.get("Symbol"))
        if not sym:
            continue
        rec = dict(r)
        rec["directors"] = split_directors(r.get("BoardOfDirectors"))
        rec["website_url"] = website_url(r.get("Website"))
        out[sym.upper()] = rec
    return out


def fetch_directory(session: requests.Session | None = None) -> dict:
    """Returns {"ok", "data": {symbol: record}, "message"}."""
    s = session or requests.Session()
    try:
        r = s.get(DIRECTORY_URL, headers=HEADERS, timeout=45)
        r.raise_for_status()
        data = parse_directory(r.json())
    except (requests.RequestException, ValueError) as e:
        return {"ok": False, "data": {}, "message": f"Could not load NGX's company directory ({e.__class__.__name__})."}
    if not data:
        return {"ok": False, "data": {}, "message": "NGX's company directory came back empty."}
    return {"ok": True, "data": data, "message": f"Loaded {len(data)} companies from NGX's directory."}


def profile_rows(rec: dict) -> pd.DataFrame:
    """Two-column (Item, Detail) table of the profile fields that have a value."""
    rows = []
    for key, label in PROFILE_FIELDS:
        v = rec.get(key)
        if key in ("DateOfIncorporation", "DateListed"):
            d = clean_date(v)
            v = f"{d:%d %b %Y}" if d else None
        elif key == "Website":
            v = rec.get("website_url")
        else:
            v = clean_text(v)
        if v:
            rows.append({"Item": label, "Detail": v})
    return pd.DataFrame(rows, columns=["Item", "Detail"])


def trading_stats(rec: dict) -> dict:
    """Numbers from the directory record (None where NGX has none)."""
    def num(k):
        v = rec.get(k)
        try:
            return None if v is None else float(v)
        except (TypeError, ValueError):
            return None
    return {
        "price": num("StockPriceCur"), "prev_close": num("PrevClose"), "open": num("OpenPrice"),
        "day_high": num("DaysHigh"), "day_low": num("DaysLow"),
        "change_pct": num("StockPricePercChange"), "volume": num("Volume"), "value": num("Value"),
        "market_cap_ngn": num("MarketCap"), "shares": num("SharesOutstanding"),
        "high_52w": num("HIGH52WK_PRICE"), "high_52w_date": clean_date(rec.get("HIGH52WK_DATETIME")),
        "low_52w": num("LOW52WK_PRICE"), "low_52w_date": clean_date(rec.get("LOW52WK_DATETIME")),
    }


# ---------- filings ----------
PERIOD_RE = [
    (re.compile(r"QUARTER\s*([1-4])", re.I), lambda m: f"Q{m.group(1)}"),
    (re.compile(r"\b(?:HALF[\s-]*YEAR|H1|SIX MONTHS)\b", re.I), lambda m: "H1"),
    (re.compile(r"\bNINE MONTHS\b", re.I), lambda m: "9M"),
    (re.compile(r"\b(?:AUDITED|AUDOTED|FULL[\s-]*YEAR|YEAR ENDED|ANNUAL)\b", re.I), lambda m: "Full year"),
]
YEAR_RE = re.compile(r"\b(20\d{2})\b")


def filing_period(title: str) -> str:
    """Best-effort period label from a filing title, e.g. 'Q3 2026', 'Full year 2025'."""
    t = title or ""
    per = next((f(m) for rx, f in PERIOD_RE if (m := rx.search(t))), "")
    years = YEAR_RE.findall(t)
    yr = years[-1] if years else ""
    return " ".join(x for x in (per, yr) if x)


def parse_filings_xml(text: str) -> list[dict]:
    """SharePoint Atom feed → [{title, url, type, date}]."""
    root = ET.fromstring(text)
    out = []
    for entry in root.findall("a:entry", NS):
        props = entry.find("a:content/m:properties", NS)
        if props is None:
            continue
        url_el = props.find("d:URL", NS)
        title = url_el.findtext("d:Description", default="", namespaces=NS) if url_el is not None else ""
        link = url_el.findtext("d:Url", default="", namespaces=NS) if url_el is not None else ""
        out.append({
            "title": clean_text(title) or "",
            "url": link.strip() or None,
            "type": clean_text(props.findtext("d:Type_of_Submission", default="", namespaces=NS)) or "Other",
            "date": clean_date(props.findtext("d:Modified", default="", namespaces=NS)),
        })
    return out


def parse_filings_json(obj: dict) -> list[dict]:
    """SharePoint JSON (odata=verbose or nometadata) → [{title, url, type, date}]."""
    items = obj.get("value") or (obj.get("d") or {}).get("results") or []
    out = []
    for it in items:
        u = it.get("URL") or {}
        out.append({
            "title": clean_text(u.get("Description")) or "",
            "url": (u.get("Url") or "").strip() or None,
            "type": clean_text(it.get("Type_of_Submission")) or "Other",
            "date": clean_date(it.get("Modified")),
        })
    return out


def filings_frame(items: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(items, columns=["date", "type", "title", "url"])
    if df.empty:
        return df.assign(period=pd.Series(dtype=str), is_financials=pd.Series(dtype=bool))
    df["period"] = df["title"].map(filing_period)
    df["is_financials"] = df["type"].str.contains("financial statement", case=False, na=False) | \
        df["title"].str.contains(r"FINANCIAL STATEMENT|EARNINGS", case=False, na=False)
    return df.sort_values("date", ascending=False, na_position="last").reset_index(drop=True)


def fetch_filings(isin: str, top: int = 300, session: requests.Session | None = None) -> dict:
    """Returns {"ok", "data": DataFrame, "message"}."""
    if not isin:
        return {"ok": False, "data": filings_frame([]), "message": "No ISIN for this security."}
    s = session or requests.Session()
    url = FILINGS_URL.format(isin=isin, top=top)
    try:
        r = s.get(url, headers={**HEADERS, "Accept": "application/json;odata=nometadata, application/atom+xml;q=0.8"},
                  timeout=45)
        r.raise_for_status()
        body = r.text.lstrip()
        items = parse_filings_xml(body) if body.startswith("<") else parse_filings_json(r.json())
    except (requests.RequestException, ValueError, ET.ParseError) as e:
        return {"ok": False, "data": filings_frame([]),
                "message": f"Could not load filings from NGX ({e.__class__.__name__})."}
    df = filings_frame(items)
    return {"ok": True, "data": df, "message": f"{len(df)} filings on NGX."}
