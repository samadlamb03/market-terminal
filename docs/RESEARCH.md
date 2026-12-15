# Research plan

Published research supports a hypothesis. It does not prove a strategy still works: McLean and Pontiff (2016) found anomaly returns fall by roughly half after publication.

## Evidence by topic

| Topic | Key references | What it says | Relevance |
|---|---|---|---|
| Cross-sectional momentum | Jegadeesh & Titman (1993), *Journal of Finance*; Carhart (1997) | Past 3-12 month winners outperform losers over the next 3-12 months. | Strategy C and F |
| Time-series momentum | Moskowitz, Ooi & Pedersen (2012), *JFE* | An asset's own past 12-month return predicts its next month. | Strategy C, regime filter |
| Momentum crashes | Daniel & Moskowitz (2016); Barroso & Santa-Clara (2015) | Momentum loses badly in sharp rebounds; scaling by volatility helps. | Why C needs a regime filter and volatility sizing |
| Short-term reversal | Jegadeesh (1990); Lo & MacKinlay (1990) | Returns reverse over days to a month, mostly a liquidity effect. | Strategy B; also why C skips the most recent days |
| Intraday momentum | Gao, Han, Li & Zhou (2018), *JFE* | The first half-hour return predicts the last half-hour for the index. | Strategy A and E. Evidence is for indexes, weaker for single stocks. |
| Pairs / stat arb | Gatev, Goetzmann & Rouwenhorst (2006); Engle & Granger (1987) | Distance and cointegration pairs earned returns that have declined since. | Strategy D, research only |
| Volatility forecasting | Engle (1982); Bollerslev (1986) | Volatility clusters and is forecastable. | Position sizing, regimes |
| Factors | Fama & French (1993, 2015) | Size, value, profitability, investment explain cross-section returns. | Benchmarks, alpha/beta |
| Trading costs | Corwin & Schultz (2012); Novy-Marx & Velikov (2016); Almgren & Chriss (2001) | Spreads can be estimated from high/low; costs erase many high-turnover anomalies. | Cost model |
| Overfitting | Bailey & López de Prado (2014) Deflated Sharpe; Harvey, Liu & Zhu (2016); White (2000); López de Prado (2018) *Advances in Financial ML* | Testing many variants inflates the best Sharpe; adjust for the number of trials; use purged cross-validation. | Backtesting rules |

## Honest prior

- Daily momentum (C) has the strongest evidence and survives costs best. It goes first.
- Single-stock intraday breakout and VWAP reversion (A, B) have thin academic support and are very cost-sensitive. Expect them to fail after costs more often than not. A failed, well-documented test is a valid result.
- The targets in the spec (Sharpe above 1.5, drawdown below 10%) are rare for simple long-only strategies. They stay as aspirations and are never tuned toward.

## Order of work

1. Daily data and universe, then Strategy C with the full validation method.
2. 5-minute data for a liquid subset, then A and B.
3. Regime rules (SPY trend, realized volatility, VIX) tested as a filter on each strategy, not assumed helpful.
4. Machine learning only after rule-based baselines exist to beat (Phase 9).
