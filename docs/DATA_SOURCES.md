# Data sources

Checked 2026-12-08. Prices and limits change; re-check the linked page before paying for anything.
Nothing here has been purchased. No paid plan is used without explicit approval.

## Provider comparison

| Provider | Cost | What you get | Main limits | Source |
|---|---|---|---|---|
| **Alpaca Basic** | $0 | Bars, trades and quotes since 2016 from the full consolidated tape (SIP) for anything older than 15 minutes. Real-time data from IEX only. Paper trading API. | Real-time is one exchange (roughly 2-3% of US volume, per third-party reports). 30 streaming symbols. 200 historical calls/min. | [Alpaca docs](https://docs.alpaca.markets/us/docs/about-market-data-api) |
| **Alpaca Algo Trader Plus** | $99/mo | Same history, plus real-time SIP, unlimited streaming symbols, 10,000 calls/min. | Cost. | [Alpaca docs](https://docs.alpaca.markets/us/docs/about-market-data-api) |
| **Massive (was Polygon.io) Basic** | $0 | End-of-day data, 2 years of history. | 5 calls/min, no trades, quotes or streaming. Too thin for us. | [algodataindex](https://algodataindex.com/vendors/massive/), [finance.dev](https://finance.dev/guides/massive-api-pricing) |
| **Massive Starter / Developer** | $29 / $79 per mo | 5 / 10 years of bars, 15-minute delayed. Developer adds trades. | Still delayed. Little that Alpaca Basic does not already give free. | same |
| **Massive Advanced** | $199/mo | Real-time, 20+ years, trades, quotes, flat files. | Cost. Individual plans are non-professional use only. | same |
| **Databento** | Usage-based from about $0.40-0.50/GB; $125 free credit for new accounts; $199/mo Standard for live data | Exchange-grade tick and order book data. | Sources disagree on exact per-GB rates. Overkill until order-book research (Phase 9). | [databento.com](https://databento.com/), [databento.com/stocks](https://databento.com/stocks) |
| **Sharadar SEP (via Nasdaq Data Link)** | Unverified, reported as low hundreds of dollars per month | Daily prices since 1998 **including delisted companies**, plus fundamentals. | Daily only. I could not find an official price page. | [sharadar.com](https://sharadar.com/) |
| **FRED / ALFRED** | $0 (free key) | Treasury yields, rates, inflation, employment. ALFRED gives the values as first published (point-in-time). | Macro only. | fred.stlouisfed.org |
| **SEC EDGAR** | $0 (no key; needs a contact email in the request header) | Filings with exact acceptance timestamps. 8-K item 2.02 gives a point-in-time earnings announcement time. | 10 requests/second. Parsing work. | sec.gov/edgar |
| **Cboe** | $0 for VIX history download | VIX index history. | Index level only. | cboe.com |
| **Benzinga** | Paid | News feed. | Not needed for the MVP. | â€” |

## Recommendation: start on $0

1. **Alpaca Basic** for all price history, corporate actions, the asset list, and paper trading.
2. **FRED** for rates and macro, **Cboe** for VIX, **EDGAR** for earnings timestamps.
3. Everything stored locally as Parquet files, queried with DuckDB.

## What the free setup cannot do (be honest about these)

| Requirement in the spec | Reality on $0 | What we do instead |
|---|---|---|
| Delisted securities, point-in-time listings | Alpaca's coverage of dead tickers is inconsistent: forum reports show many inactive symbols return no bars ([thread](https://forum.alpaca.markets/t/get-historical-data-for-inactive-stocks/10097)). | Measure the gap ourselves (test known delisted tickers), report it in every backtest as **survivorship bias, results likely overstated**. Sharadar fixes this for daily data if approved later. |
| Historical index constituents | No free reliable source. | Do not use index membership. Build the universe from price and liquidity on each date, which is what the spec prefers anyway. |
| 0.15% spread filter in backtests | Historical quotes exist but pulling them for thousands of symbols over years is impractical at 200 calls/min. Daily high/low estimators (Corwin-Schultz, Abdi-Ranaldo) **were tested and cannot resolve 0.15%**: on simulated stocks with a true 0 bp spread the standard version reports 40-160 bp ([experiment](../research/experiments/spread_estimator_check.py)). | Historical liquidity screen is dollar volume only. Spread rule applied to real quotes at scan time. Backtest cost model calibrated on a sample of real Alpaca quotes by dollar-volume bucket. |
| Real-time intraday signals (strategies A and B) | Free real-time is IEX only. VWAP and relative volume computed from IEX will not match the SIP data the backtest used. | Backtest A and B on SIP history. Paper trade them live only after upgrading to the $99 plan, or accept and document the mismatch. |
| Scanning thousands of symbols live | 30-symbol streaming cap. | Daily scan uses delayed SIP snapshots after the close (fine for swing trading). |
| Trading halts history | Not available free. | Detect by missing bars; never treat a missing bar as zero volume. |
| Data before 2016 | Alpaca starts in 2016. | Covers the 2018 correction, 2020 crash, 2022 bear market. Nothing earlier; disclosed. |

## Price spot-check (2026-12-09)

Alpaca SIP daily bars (raw) compared by hand with Robinhood's daily history, an independent vendor.

| Sample | Opens | Closes |
|---|---|---|
| SPY, Feb 2018 (19 days) | all match | 18 of 19 differ, by up to 0.09% |
| SPY, 23 Mar 2020 | match | 222.68 vs 222.95 (0.12%) |
| SPY, 28 and 31 Aug 2020 | match | 31 Aug: 349.82 vs 349.31 (0.15%) |
| SPY, 2-6 Nov 2020 | all match | 4 of 5 differ, by up to 0.04% |
| SPY, 1-5 Nov 2021 | all match | all match |
| SPY, 1-3 Jun 2022 | all match | 1 of 3 differs by 0.01% |
| SPY, Mar 2023 (23 days) | all match | all match |
| SPY, AAPL, QQQ, 28 Nov 2025 | match | match |
| AAPL, 23 Mar and 28/31 Aug 2020 (around the 4:1 split) | match | match |

Reading: before about 2021, Alpaca's daily close for SPY often looks like the last regular-hours trade rather than the official closing auction price. Errors are small (at most 0.15% in the sample) and opens matched every time. Daily volumes also differ slightly on some days.

Consequences:
- Backtests fill at the next session's **open**, which matched in every sample.
- Close-based signals carry up to about 0.15% noise before 2021. That is negligible for multi-week momentum but would matter for anything trading on the close.
- The split was handled correctly: raw AAPL shows 499.23 then 129.04; the adjusted series is continuous.
- Validation flagged AAPL's raw 31 Aug 2020 drop as an extreme move. That is the expected split, which is why returns are computed on adjusted prices.

## Delisted-stock coverage (2026-12-09)

`scripts/survivorship_check.py`: Alpaca lists 19,130 inactive assets; 2,246 are on the exchanges our universe uses and have ordinary tickers. In a random sample of 300 of those (seed 0), **292 (97%) returned price history**. This is much better than forum reports suggested.

Two caveats that remain:
- **Completeness of the inactive list is unknown.** 2,246 delisted major-exchange names since 2016 may be fewer than actually delisted. Each backtest report still carries a survivorship warning.
- **Ticker reuse.** When a delisted ticker is now used by a different active company, the delisted one is skipped (about 240 names) so two companies' prices never share a file. Those delisted names are missing from the data.

Delisted names are downloaded with `python scripts/backfill.py --include-inactive`.

## Adjusted prices: we build our own (2026-12-09)

Alpaca's split- and dividend-adjusted history produced **negative prices** for IP and JTAI. IP's total return from 2016 came out at âˆ’201%, which is impossible. Cause: spin-offs (IP spun off Sylvamo in 2021 and another company on 7 Dec 2026) were not adjusted with the new company's price.

Decision: adjusted prices are computed in-house (`trading/data/adjust.py`) from **raw bars + Alpaca's corporate-actions records** (splits, reverse splits, stock dividends, cash dividends, spin-offs), using the CRSP-style factor (P âˆ’ D) / P with P = prior raw close. Spin-offs are valued at the new company's first close. Events that would give a non-positive factor, a "dividend" above 50% of the price, or a spin-off with no price are **not applied**; they are logged in `storage/adjustment_log.parquet` and the surrounding days are flagged `suspect`.

Sample check, total return 2016 to Dec 2026, ours vs Alpaca: SPY +324.4% / +324.4%, AAPL +1395.7% / +1395.8%, NFLX +440.7% / +440.5%, KO +219.5% / +221.3%, IP **+52.1% / âˆ’201.0%**.

### Reconciliation with Alpaca's adjusted series (2026-12-14)

Every symbol's daily returns from our `adj` series were compared with Alpaca's `all` series. Each fix below was found by investigating the largest disagreements:

| Step | Symbols identical (within 0.5%) on every day | What was wrong |
|---|---|---|
| First full build | 71.7% | alpaca-py's `CorporateActionsRequest` has a default `limit=1000` that **silently truncates**. In each 100-symbol batch, symbols late in the alphabet got no dividends (AGNC showed âˆ’57% since 2016 instead of +68%). Fixed with `limit=None` and a warning on round row counts. |
| Uncapped | 91.7% | **Ticker changes.** Dividends are filed under the ticker in use at the time (BNY's pre-rename dividends sit under BK). Fixed by following rename chains (DOC â† PEAK â† HCP) and taking each event only from the ticker valid on its date. |
| Renames followed | 94.1% | **Mergers filed as renames** (GNTY "renamed" to GBCI when Glacier acquired Guaranty). For each of 1,522 renamed symbols both interpretations are built and the one closer to Alpaca's returns is kept: 517 followed, 1,005 treated as mergers (`storage/rename_choices.parquet`). |
| Final | **94.3% of all symbols; 89.8% of tradeable symbols identical, 97.2% within one day** | 230 symbols (72 of 2,567 eligible on 2026-12-08) still differ on 2+ days. With only two sources we can't tell which is right, so they are listed in `storage/disputed_adjustments.parquet` and **excluded from the universe by default**. |

Totals applied: 271k cash dividends, 3.4k splits, 92 spin-offs. Skipped and flagged: 38 implausible dividends, 87 spin-offs with no price for the new company.

Limitation: excluding disputed symbols removes about 3% of the tradeable universe, skewed toward companies with mergers, renames and spin-offs.

### Same company under two tickers

Alpaca files a renamed company's old history under the new ticker as well. Before Primo Water's PRMW became PRMB (2024-11-11), both tickers carried identical bars, so the company was counted twice. Universe rule 7 keeps the ticker in use on the day (30 duplicate rows on 2024-06-28, none in 2026).

### Point-in-time limits of the asset list

Alpaca's asset list (exchange, status) is a snapshot of **today**, not of past dates. A stock that moved from Nasdaq to OTC last year is shown as OTC for all of history. Symbols with prices but no exchange on today's list are excluded (fail-safe). Names are today's too, so a reused ticker inherits the new owner's name: ANSS was Ansys until its 2025 acquisition, and is now a leveraged ETF, so the leveraged-fund rule wrongly drops Ansys from past universes. A true point-in-time security master would need a paid source.

Which series to use:
- `raw` â€” what traded. Universe filters (price, dollar volume) and fill prices.
- `adj` â€” our adjusted series. Returns, indicators, signals.
- `all` â€” Alpaca's adjusted series. Cross-check only.

## Earnings dates from SEC EDGAR (2026-12-17)

Code: `trading/data/earnings.py`. The contact email goes in `.env` as `SEC_CONTACT_EMAIL`; it is sent to SEC only, never committed.

- **Past dates:** 8-K filings with Item 2.02 ("Results of Operations"). The reaction day is the filing date, or the next session if the filing was accepted after the 4:00 pm close. Only filings made on or before the decision day are used.
- **Upcoming dates are estimates.** EDGAR records only filings that have already happened. The estimate is the same quarter's release a year earlier plus 52 weeks, falling back to the typical gap between releases.
- **Accuracy, measured** on the 108 signals of 2024-06-28 that had an estimate, against the date each company actually reported next:

  | Distance from the real date | Share of stocks |
  |---|---|
  | Median | 1 session |
  | Within 3 sessions | 79% |
  | Within 5 sessions | 95% |

  The worst was 147 sessions (a company that changed its schedule). That is why the skip treats ±5 sessions around an estimate as possible earnings days.
- **Not covered:** funds, and foreign companies that report on 6-K or 20-F (on 2024-06-28: 30 of 138 signals, e.g. TSM, AZN, HSBC, SMH, IVW). Those signals say the skip could not be applied.
- **Limits:**
  - SEC's ticker map lists today's tickers only, so renamed or delisted companies are missed in old dates.
  - The backtests (Strategy C) did not apply the skip: earnings checks were left to the risk engine.
- **Requests:** about one per shortlisted stock, cached in `storage/earnings/`, at most 5 a second (SEC's limit is 10).

## Budget tiers (monthly)

| Tier | Market data | Broker | Hosting / storage | Total | What it unlocks |
|---|---|---|---|---|---|
| Free | Alpaca Basic, FRED, EDGAR | Alpaca paper | Your PC | $0 | Everything except live intraday paper trading and survivorship-free tests |
| Budget (<$50) | Same | Same | Small always-on server ($5-10) | ~$10 | Bot runs without your PC on. No data plan under $50 adds much. |
| Enhanced (<$150) | Alpaca Algo Trader Plus ($99) | Same | Server ($10) | ~$110 | Honest live paper trading of intraday strategies |
| Professional | Massive Advanced ($199) or Databento Standard ($199), plus Sharadar | Same | Server, managed database | $400+ | Survivorship-free daily history, 20+ years, tick data |

## Paper trading limits

Alpaca's paper account does not simulate dividends and uses IEX market data for fills ([docs](https://docs.alpaca.markets/docs/paper-trading)). Simulated fills do not model queue position or market impact, so paper results will look better than live ones. This is logged as a known limitation in every report.
