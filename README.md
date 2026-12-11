# NGX Equities Monitor

Streamlit page listing every equity on the Nigerian Exchange: sector, closing prices (last trading day of the previous year vs latest), the last five year-end share counts, US$ market cap, and public vs insider ownership. It uses the research-desk theme.

## Run locally

```bash
pip install -r requirements.txt
streamlit run ngx.py
```

## Deploy to Streamlit Community Cloud

Push this folder to a GitHub repo and point a new app at `ngx.py`. The `.streamlit/config.toml` theme and `data/ngx_prices.csv` snapshot ship with it.

## Latest data and refresh

When the app opens it loads NGX's most recent list automatically, so every date on the page (headline, column headers, sector chart, CSV file name) is the last trading day available, not a fixed date. If NGX can't be reached, it falls back to the bundled snapshot and says which date it's showing. The sidebar shows the current data date.

**⟳ Refresh from NGX** in the sidebar does the same on demand: it downloads NGX's latest *List of Equities* PDF from `doclib.ngxgroup.com`, going back up to 10 days to find the most recent weekday file. It then updates the latest price, shares outstanding and market cap for every security.

- The PDF's text is messy: names wrap onto several lines, tickers can be printed against the name (`ACCESSCORPACCESS HOLDINGS PLC`), and numbers can run together. So the parser finds every *price, shares, market cap* group where price × shares matches the market cap (within 2%), and takes the ticker from the start of that row's first line.
- Securities not found in a new list are **kept** at their previous price and flagged in the Note column and the status message. Missing rows are far more often a parsing gap than a delisting, so remove a delisted security from `data/ngx_prices.csv` yourself. New listings are added with blank sector and history.
- If fewer than 100 rows parse, or fewer than 90% of known securities are found, the refresh is rejected and the previous data stays.
- Results are cached for an hour. Pressing the button clears the cache.

Ownership (free float) and the year-end share history are static in `data/ngx_prices.csv` and aren't touched by Refresh. The NGN/US$ rate defaults to the latest CBN official central rate for the US dollar, read from CBN's published exchange-rate table (`cbn.gov.ng/api/GetAllExchangeRates`). If CBN can't be reached, it uses open.er-api.com's market rate, and if that fails too, ₦1,384.00. The sidebar shows which source and date it used, and you can type any rate to override it. Refresh fetches the rate again.

## Share-count highlights

In the share-history columns, a count shows in **red** when it's more than 10% above the previous year's (end-2022 vs end-2021, … , latest vs end-2025). Change `JUMP_THRESHOLD` or `JUMP_COLOR` in `ngx_data.py` to adjust.

## Files

- `ngx.py`: the page layout
- `ngx_profile.py`: NGX company directory and filings (no Streamlit)
- `profile_tab.py`: the Company profile tab
- `theme.py`: `themed_layout`, `masthead`, `section_header`, `kpi`, `footer`, plus the palette
- `ngx_data.py`: snapshot loading, NGX download and PDF reading (pypdf), merge and recompute (no Streamlit import)
- `data/ngx_prices.csv`: fallback snapshot (3 Dec 2026), plus sectors, share history and ownership

## Base date for price changes

Changes are measured from the last trading day of the year before the latest data date. For 2026 data that is NGX's 31 Dec 2025 list, bundled in `data/ngx_prices.csv`. When the latest data moves into a new year, the app downloads NGX's year-end list for the year just ended (walking back from 31 Dec to the last weekday list that exists), uses its closing prices as the base, adds its share counts as a new year-end column, and shows the last five year-ends. That list is cached for good; **Refresh** clears it. If it can't be downloaded, the app falls back to the latest bundled year-end and says so.

Corporate actions that break price comparability go in `PRICE_ADJUST` in `ngx_data.py`, keyed by base year (for example `{2025: {"STERLINGNG": 10.0}}` for Sterling's 1-for-10 reconstruction). Add new entries under the new base year as they occur.

## Company profile tab

Tick the box at the left of any row in the market table, then open the **Company profile** tab (or choose a company from the dropdown in that tab). It shows:

- headline figures: latest price, change since the base date, US$ market cap, 52-week range, public vs insider ownership
- NGX's company profile: nature of business, address, phone, email, website, company secretary, auditor, registrar, dates incorporated and listed
- the board of directors as listed by NGX
- the latest trading session (delayed at least 30 minutes)
- shares outstanding at each year-end and today, with jumps of more than 10% in red
- every financial statement filed with NGX, newest first, with its period (Q1–Q3, H1, 9M, full year) and a link to the PDF, plus other disclosures (board meetings, corporate actions, director dealings and so on) in an expander

Sources, in `ngx_profile.py`:

- `https://doclib.ngxgroup.com/REST/api/issuers/companydirectory` returns NGX's whole company directory in one call (cached for 6 hours).
- NGX's document library (`doclib.ngxgroup.com/_api/Web/Lists/GetByTitle('XFinancial_News')`) is queried by the company's ISIN for its filings (cached for 1 hour).

NGX leaves some directory fields blank for some companies (often the board, auditor or registrar); the tab says so rather than guessing. Financial statements are PDFs, so the tab lists and links them instead of extracting numbers. **Refresh** clears both caches.
