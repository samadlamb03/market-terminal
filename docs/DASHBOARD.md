# Dashboard

A small, password-protected web page for the trend bot (paper trading only). It **only reads** data: it lists orders and prices, and never places or cancels anything.

## What it shows

- **Headline:** the bot's value, the same $10,000 in SPY since the bot started, the gap, and the next monthly review date.
- **Current positions** and **recent trades** (the bot's own filled paper orders from Alpaca).
- **Profit and loss vs SPY:**
  - **Live paper record:** a daily chart since the bot started. SPY includes dividends.
  - **Final exam:** the 2024–2026 holdout backtest, from `docs/results/trend_holdout_equity.csv`.
- **Today's signals:** each fund vs its 200-day average, the decision (hold or T-bills) and a plain-English reason. The bot acts on these only at the month-end review.
- The bot's latest phone messages.

## Run it on your PC

1. Create the password file: copy `dashboard/secrets.example.toml` to `.streamlit/secrets.toml` and set `dashboard_password`. That path is gitignored.
2. Start it from the repo folder:
   ```
   .\.venv\Scripts\python.exe -m streamlit run dashboard\app.py
   ```
3. Open http://localhost:8501 and enter the password.

On the PC, the Alpaca paper keys come from `.env`, as for the bot.

## Online: Streamlit Community Cloud (set up 2026-12-17)

Live at https://market-terminal-trend-bot.streamlit.app (free). It redeploys automatically whenever main changes, including the bot's daily record commits. To set it up again:

1. On share.streamlit.io, sign in with GitHub and choose this repo, branch `main`, file `dashboard/app.py`.
2. In the app's **Settings → Secrets**, paste `dashboard_password`, `ALPACA_API_KEY` and `ALPACA_SECRET_KEY` (paper keys).
3. The page reads the bot's record from `paper_trading/`, which the cloud bot commits daily.

The base URL is always forced to Alpaca's paper endpoint, so the page cannot reach a live account.

## Files

- `dashboard/app.py`: the page (login, layout, charts).
- `dashboard/data.py`: the calculations, tested in `tests/test_dashboard.py`.
- `dashboard/secrets.example.toml`: the secrets template, with no real values.
