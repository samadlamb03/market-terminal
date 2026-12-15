"""Can a daily high/low spread estimator enforce a 0.15% spread filter?

Method: simulate stocks with a KNOWN bid-ask spread (minute-level random walk,
each trade hitting the bid or ask at random), build daily high/low/close bars,
and see what two published estimators report.

  - Corwin & Schultz (2012), negatives floored at 0 per day (the paper's suggestion)
  - Corwin & Schultz, unfloored average
  - Abdi & Ranaldo (2017), close-high-low

Result recorded 2026-12-08 (seed 0/1): the floored estimator reports roughly
40-160 bp for a TRUE spread of 0 bp (it measures volatility, not spread). The
unfloored one is roughly unbiased but off by about +/-15 bp even over 600 days.
Abdi-Ranaldo was similarly noisy. Neither can separate 5 bp from 15 bp.

Decision: no historical spread filter from daily bars. Liquidity is screened by
dollar volume; actual quoted spreads are checked live, and the backtest cost
model is calibrated on a sample of real Alpaca quotes (Phase 4).

Run:  python research/experiments/spread_estimator_check.py
"""
import numpy as np

K = 3 - 2 * np.sqrt(2)


def simulate(spread, vol, days=600, minutes=390, rng=None):
    p = 100 * np.exp(np.cumsum(rng.normal(0, vol / np.sqrt(minutes), days * minutes))).reshape(days, minutes)
    side = rng.choice([-1, 1], size=p.shape)
    trades = p * (1 + side * spread / 2)
    return trades.max(1), trades.min(1), trades[:, -1]


def estimators(h, l, c):
    lh, ll = np.log(h), np.log(l)
    beta = (lh[1:] - ll[1:]) ** 2 + (lh[:-1] - ll[:-1]) ** 2
    gamma = (np.maximum(lh[1:], lh[:-1]) - np.minimum(ll[1:], ll[:-1])) ** 2
    alpha = (np.sqrt(2 * beta) - np.sqrt(beta)) / K - np.sqrt(gamma / K)
    s = 2 * (np.exp(alpha) - 1) / (1 + np.exp(alpha))
    eta, lc = (lh + ll) / 2, np.log(c)
    ar = np.sqrt(max(np.mean(4 * (lc[:-1] - eta[:-1]) * (lc[:-1] - eta[1:])), 0))
    return np.mean(np.maximum(s, 0)), np.mean(s), ar


def main():
    rng = np.random.default_rng(0)
    print(f"{'true':>6} {'vol':>5} | {'CS floored':>10} {'CS raw':>8} {'Abdi-Ranaldo':>12}   (basis points)")
    for spread in [0.0, 0.0005, 0.0015, 0.005]:
        for vol in [0.01, 0.02, 0.04]:
            f, u, a = estimators(*simulate(spread, vol, rng=rng))
            print(f"{spread*1e4:6.1f} {vol:5.2f} | {f*1e4:10.1f} {u*1e4:8.1f} {a*1e4:12.1f}")


if __name__ == "__main__":
    main()
