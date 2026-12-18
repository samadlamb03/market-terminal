"""Trend bot dashboard (paper trading only). Run:  streamlit run dashboard/app.py

Password and keys come from .streamlit/secrets.toml (gitignored) or the hosting service's
secrets settings, never from the code. The page only reads: it never places or cancels orders."""
import hmac
import os
import sys
from datetime import date, timedelta
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

st.set_page_config(page_title="Trend bot (paper)", page_icon="📈", layout="wide")


def _secret(name: str, default: str = "") -> str:
    try:
        return str(st.secrets.get(name, default))
    except FileNotFoundError:          # no secrets.toml at all
        return default


# Keys from Streamlit secrets reach the bot's settings loader as environment variables.
for key in ("ALPACA_API_KEY", "ALPACA_SECRET_KEY"):
    if _secret(key) and not os.environ.get(key):
        os.environ[key] = _secret(key)
os.environ["ALPACA_BASE_URL"] = "https://paper-api.alpaca.markets"   # paper only, always


def logged_in() -> bool:
    expected = _secret("dashboard_password")
    if not expected:
        st.error("No password is set. Add `dashboard_password` to `.streamlit/secrets.toml` "
                 "(see `dashboard/secrets.example.toml`). The page stays locked until then.")
        return False
    if st.session_state.get("ok"):
        return True
    st.title("Trend bot (paper)")
    with st.form("login"):
        pw = st.text_input("Password", type="password")
        if st.form_submit_button("Open"):
            if hmac.compare_digest(pw.encode(), expected.encode()):
                st.session_state.ok = True
                st.rerun()
            st.error("Wrong password.")
    return False


if not logged_in():
    st.stop()

import altair as alt  # noqa: E402  (imported after the password check)
import polars as pl  # noqa: E402

from dashboard import data  # noqa: E402
from trading.bot import core  # noqa: E402


@st.cache_data(ttl=900, show_spinner="Getting prices from Alpaca...")
def market(start: date):
    return tuple(df.with_columns(pl.col("session").cast(pl.Date)) for df in data.prices(start))


@st.cache_data(ttl=900, show_spinner="Getting the bot's orders...")
def orders(start: date):
    return data.alpaca_orders(start)


today = date.today()
state = data.load_state()
started = data.bot_start()
try:
    adj, raw = market(today - timedelta(days=420))
    fills = data.fills_table(orders(started))
    live_ok = True
except Exception as e:                      # keys missing or Alpaca down: still show the saved record
    st.warning(f"Live prices unavailable ({type(e).__name__}). Showing the saved record only.")
    live_ok = False

st.title("Trend bot: paper trading")
st.caption("A simple, rules-based bot that holds five index funds while they trend up and moves to "
           "T-bills when they don't. It trades a $10,000 slice of an **Alpaca paper account (fake money)**. "
           "This page only reads data.")

# ---------- headline numbers ----------
last_day = adj["session"].max() if live_ok else None
prices = ({s: raw.filter((pl.col("symbol") == s) & (pl.col("session") == last_day))["close"][0]
           for s in state.holdings} if live_ok else {})
value = core.equity(state, prices) if live_ok else None
curve = (data.equity_curve(fills, raw, adj.filter(pl.col("symbol") == "SPY").select("session", "close"), start=started)
         if live_ok else None)

c1, c2, c3, c4 = st.columns(4)
if live_ok and curve.height:
    bot_v, spy_v = curve["bot"][-1], curve["spy"][-1]
    c1.metric("Bot value", f"${bot_v:,.0f}", f"{bot_v / core.RULES.capital - 1:+.2%} since start")
    c2.metric("Same money in SPY", f"${spy_v:,.0f}", f"{spy_v / core.RULES.capital - 1:+.2%} since start")
    gap = bot_v - spy_v
    c3.metric("Bot minus SPY", f"{'+' if gap >= 0 else '−'}${abs(gap):,.0f}")
c4.metric("Next monthly review", f"{data.next_review(today):%a %b %d}",
          "PAUSED by drawdown limit" if state.paused else "running", delta_color="off")
st.caption(f"Started {started:%b %d, %Y}. Prices as of the {last_day:%b %d} close." if live_ok
           else f"Started {started:%b %d, %Y}.")

# ---------- positions and trades ----------
left, right = st.columns(2)
with left:
    st.subheader("Current positions")
    if live_ok:
        st.dataframe(data.positions_table(state, prices), hide_index=True, use_container_width=True,
                     column_config={"price": st.column_config.NumberColumn(format="dollar"),
                                    "value": st.column_config.NumberColumn(format="dollar")})
    if not state.holdings:
        st.info("All cash for now. The bot buys at its first monthly review, after the close on "
                f"{data.next_review(today):%b %d}; orders fill at the next morning's open.")
with right:
    st.subheader("Recent trades")
    if live_ok and fills.height:
        st.dataframe(fills.reverse().head(20), hide_index=True, use_container_width=True,
                     column_config={"price": st.column_config.NumberColumn(format="dollar"),
                                    "amount": st.column_config.NumberColumn(format="dollar")})
    else:
        st.info("No trades yet.")

# ---------- P&L vs SPY ----------
st.subheader("Profit and loss vs SPY")
tab_live, tab_test, tab_long = st.tabs(["Live paper record", "Final exam (2024–2026 backtest)",
                                        "10 years (2017–2026, bot's own code)"])


def line_chart(df: pl.DataFrame, names: dict[str, str]):
    long = df.unpivot(index="session", on=list(names), variable_name="series", value_name="value") \
             .with_columns(pl.col("series").replace(names))
    short = df.height < 60                   # a few weeks: label days; years: label months
    axis = alt.Axis(format="%b %d" if short else "%b %Y",
                    values=df["session"].to_list() if df.height <= 10 else alt.Undefined)
    return alt.Chart(long.to_pandas()).mark_line(point=short).encode(
        x=alt.X("session:T", title=None, axis=axis),
        y=alt.Y("value:Q", title="Value of $10,000", scale=alt.Scale(zero=False), axis=alt.Axis(format="$,.0f")),
        color=alt.Color("series:N", title=None, legend=alt.Legend(orient="top")),
        tooltip=[alt.Tooltip("session:T", title="Date"), "series:N", alt.Tooltip("value:Q", format="$,.2f")],
    ).properties(height=320)


with tab_live:
    if live_ok and curve.height > 1:
        st.altair_chart(line_chart(curve, {"bot": "Trend bot", "spy": "SPY (buy and hold)"}), use_container_width=True)
    else:
        st.info("The live record is only a few days old. The chart fills in from here.")
with tab_test:
    h = data.holdout_curve()
    st.altair_chart(line_chart(h, {"trend_strategy": "Trend strategy", "spy_buy_and_hold": "SPY (buy and hold)"}),
                    use_container_width=True)
    st.caption("Untouched test period, run once. Trend strategy: +7.1% a year, worst drop 9.0%. "
               "SPY: +16.8% a year, worst drop 18.8%. It gave up return in exchange for about half the drawdown.")
with tab_long:
    st.altair_chart(line_chart(data.replay_curve(), {"trend_bot": "Trend bot", "spy_buy_and_hold": "SPY (buy and hold)"}),
                    use_container_width=True)
    st.caption("The live bot's own code replayed through ten years, with trading costs and no rule changes. "
               "Bot: +5.3% a year, worst drop 9.8%. SPY: +14.2% a year, worst drop 33.8%. "
               "In the 2020 crash the bot fell 5.3% vs SPY's 33.8%. The bot matches the research engine to within 0.9%.")

# ---------- today's signals ----------
st.subheader("Today's signals")
if live_ok:
    st.caption(f"Each fund vs its 200-day average at the {last_day:%b %d} close. "
               "The bot only acts on these at the monthly review.")
    sig = data.fund_signals(adj)
    st.dataframe(sig.drop("reason"), hide_index=True, use_container_width=True)
    st.markdown("\n".join(f"- **{r['fund']}**: {r['reason']}" for r in sig.iter_rows(named=True)))

msgs = data.recent_messages()
if msgs:
    with st.expander("The bot's latest messages"):
        for stamp, text in msgs:
            st.markdown(f"**{stamp}**  \n{text}")

st.divider()
st.caption("Paper trading only: no real money. Not investment advice. "
           "Code: github.com/samadlamb03/market-terminal")
