"""Phase 2 tests. These use small hand-made price tables to check the LOGIC of
the code. They are test fixtures, not market data, and are never used for research.
"""
from datetime import date, timedelta

import polars as pl
import pytest

from trading.config import PAPER_URL, Secrets, UniverseConfig
from trading.data import calendar, storage
from trading.data.ingest import needs_full_refresh
from trading.data.validation import validate_daily
from trading.universe.filters import add_liquidity_features, eligible_on


# ---------- safety ----------
def test_live_url_is_rejected():
    with pytest.raises(ValueError, match="Live trading is disabled"):
        Secrets(alpaca_base_url="https://api.alpaca.markets", _env_file=None)


def test_paper_url_is_accepted():
    assert Secrets(alpaca_base_url=PAPER_URL + "/", _env_file=None).alpaca_base_url == PAPER_URL
    assert Secrets(alpaca_base_url=PAPER_URL + "/v2", _env_file=None).alpaca_base_url == PAPER_URL


def test_live_url_with_v2_is_still_rejected():
    with pytest.raises(ValueError):
        Secrets(alpaca_base_url="https://api.alpaca.markets/v2", _env_file=None)


# ---------- calendar ----------
def test_calendar_knows_holidays_and_early_closes():
    assert not calendar.is_session(date(2025, 12, 25))      # Christmas
    assert calendar.is_session(date(2025, 11, 28))          # day after Thanksgiving
    assert calendar.is_early_close(date(2025, 11, 28))      # closes 1pm ET
    assert calendar.previous_session(date(2025, 11, 28)) == date(2025, 11, 26)
    assert calendar.previous_session(date(2025, 11, 29)) == date(2025, 11, 28)  # Saturday


# ---------- validation ----------
def _bars(sym, days, close=10.0, volume=1_000_000):
    return pl.DataFrame({
        "symbol": sym, "session": days,
        "open": close, "high": close * 1.01, "low": close * 0.99, "close": close,
        "volume": volume,
    })


def test_validation_flags_gap_without_filling_it():
    days = [d for d in calendar.sessions(date(2025, 3, 3), date(2025, 3, 14)) if d != date(2025, 3, 7)]
    rep = validate_daily(_bars("TST", days))
    assert rep.ok
    assert rep.missing_sessions == [date(2025, 3, 7)]
    assert rep.rows == len(days)  # nothing invented


def test_validation_fails_bad_ohlc_and_duplicates():
    days = calendar.sessions(date(2025, 3, 3), date(2025, 3, 7))
    df = _bars("TST", days).with_columns(
        pl.when(pl.col("session") == days[1]).then(5.0).otherwise(pl.col("high")).alias("high"))
    df = pl.concat([df, df.head(1)])
    rep = validate_daily(df)
    assert not rep.ok and rep.bad_ohlc == 1 and rep.duplicates == 1


# ---------- adjusted-history restatement ----------
def test_restatement_detected():
    old = pl.DataFrame({"session": [date(2025, 3, 3)], "close": [100.0]})
    same = pl.DataFrame({"session": [date(2025, 3, 3)], "close": [100.0]})
    split = pl.DataFrame({"session": [date(2025, 3, 3)], "close": [50.0]})
    assert not needs_full_refresh(old, same)
    assert needs_full_refresh(old, split)


# ---------- storage ----------
def test_storage_roundtrip_and_lineage(tmp_path):
    days = calendar.sessions(date(2025, 3, 3), date(2025, 3, 7))
    df = _bars("TST", days)
    storage.write_bars(pl.concat([df, df]), "TST", "raw", "test", root=tmp_path)
    back = storage.read_bars("TST", "raw", root=tmp_path)
    assert back.height == len(days)                 # duplicates removed
    m = storage.load_manifest(tmp_path)["raw/TST"]
    assert m["rows"] == len(days) and m["source"] == "test"
    assert len(storage.dataset_version(tmp_path)) == 12


def test_corrupt_file_is_quarantined_not_fatal(tmp_path, capsys):
    p = storage.bars_path("BAD", "raw", tmp_path)
    p.parent.mkdir(parents=True)
    p.write_bytes(b"half a parquet file")          # what a crash mid-write used to leave
    assert storage.read_bars("BAD", "raw", tmp_path) is None
    assert not p.exists() and p.with_suffix(".corrupt").exists()
    assert "will re-download" in capsys.readouterr().out


def test_damaged_manifest_is_rebuilt(tmp_path):
    days = calendar.sessions(date(2025, 3, 3), date(2025, 3, 7))
    storage.write_bars(_bars("TST", days), "TST", "raw", "alpaca:sip:daily", root=tmp_path)
    (tmp_path / "manifest.json").write_text("")    # damaged
    m = storage.load_manifest(tmp_path)
    assert m["raw/TST"]["rows"] == len(days)


# ---------- universe ----------
CFG = UniverseConfig(min_history_sessions=30, dollar_volume_window=5)
DAYS = calendar.sessions(date(2025, 1, 2), date(2025, 3, 31))


def _assets(*syms, exchange="NASDAQ"):
    return pl.DataFrame({"symbol": list(syms), "name": list(syms), "exchange": exchange})


def test_universe_filters():
    liquid = _bars("LIQ", DAYS, close=50.0, volume=1_000_000)        # $50M/day
    cheap = _bars("CHP", DAYS, close=3.0, volume=50_000_000)         # under $5
    thin = _bars("THN", DAYS, close=50.0, volume=10_000)             # $0.5M/day
    raw = pl.concat([liquid, cheap, thin])
    res = eligible_on(add_liquidity_features(raw, CFG), _assets("LIQ", "CHP", "THN"), DAYS[-1], CFG)
    elig = dict(zip(res["symbol"], res["eligible"]))
    assert elig == {"LIQ": True, "CHP": False, "THN": False}


def test_universe_excludes_otc_and_short_history():
    raw = pl.concat([_bars("OTCX", DAYS, 50.0), _bars("NEW", DAYS[-10:], 50.0)])
    assets = pl.concat([_assets("OTCX", exchange="OTC"), _assets("NEW")])
    res = eligible_on(add_liquidity_features(raw, CFG), assets, DAYS[-1], CFG)
    assert not any(res["eligible"])


def test_universe_excludes_disputed_adjustments():
    raw = pl.concat([_bars("GOOD", DAYS, 50.0), _bars("DISP", DAYS, 55.0)])
    feats = add_liquidity_features(raw, CFG)
    res = eligible_on(feats, _assets("GOOD", "DISP"), DAYS[-1], CFG, {"DISP"})
    assert dict(zip(res["symbol"], res["eligible"])) == {"GOOD": True, "DISP": False}
    off = CFG.model_copy(update={"exclude_disputed_adjustments": False})
    assert eligible_on(feats, _assets("GOOD", "DISP"), DAYS[-1], off, {"DISP"})["eligible"].all()


def test_universe_keeps_one_ticker_per_company():
    raw = pl.concat([_bars("OLD", DAYS, 50.0), _bars("NEW", DAYS, 50.0), _bars("OTHER", DAYS, 60.0)])
    feats = add_liquidity_features(raw, CFG)
    renames = pl.DataFrame({"old_symbol": ["OLD"], "new_symbol": ["NEW"], "date": [DAYS[-1] + timedelta(days=30)]})
    res = eligible_on(feats, _assets("OLD", "NEW", "OTHER"), DAYS[-1], CFG, None, renames)
    assert dict(zip(res["symbol"], res["eligible"])) == {"OLD": True, "NEW": False, "OTHER": True}


@pytest.mark.parametrize("name,leveraged", [
    ("Direxion Daily Semiconductor Bull 3X Shares", True),
    ("GraniteShares ETF Trust GraniteShares 2x Long NVDA Daily ETF", True),
    ("ProShares UltraPro QQQ", True),
    ("ProShares Short S&P500", True),
    ("iShares Core S&P 500 ETF", False),
    ("VanEck Semiconductor ETF", False),
    ("ProShares UltraPro Short QQQ", True),
    ("Vanguard Short-Term Bond ETF", False),                 # short maturity, not short exposure
    ("JPMorgan Ultra-Short Income ETF", False),
    ("PIMCO Enhanced Short Maturity Active Exchange-Traded Fund", False),
    ("Daily Journal Corporation Common Stock", False),       # a company, not a fund
    ("Essex Property Trust, Inc", False),
])
def test_leveraged_fund_names(name, leveraged):
    from trading.universe.filters import is_leveraged_fund
    assert pl.select(is_leveraged_fund(pl.lit(name))).item() is leveraged


def test_universe_needs_bar_on_the_day():
    raw = _bars("GONE", DAYS[:-1], 50.0)     # no bar on the last day (halted / stale)
    res = eligible_on(add_liquidity_features(raw, CFG), _assets("GONE"), DAYS[-1], CFG)
    assert res.height == 0


def test_universe_has_no_lookahead():
    """Eligibility on day D must not change when data after D is added."""
    base = _bars("LIQ", DAYS, 50.0)
    # After day 40 volume collapses. Day-40 eligibility must ignore that future.
    future_crash = base.with_columns(
        pl.when(pl.col("session") > DAYS[40]).then(1).otherwise(pl.col("volume")).alias("volume"))
    a = eligible_on(add_liquidity_features(base, CFG), _assets("LIQ"), DAYS[40], CFG)
    b = eligible_on(add_liquidity_features(future_crash, CFG), _assets("LIQ"), DAYS[40], CFG)
    assert a.select("eligible", "med_dollar_volume").equals(b.select("eligible", "med_dollar_volume"))
