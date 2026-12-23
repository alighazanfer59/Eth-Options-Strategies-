"""Do strangles opened in the low-IV band (DVOL percentile under 43) do worse than the rest?

P/L per strangle as % of spot, after costs. 95 % circular block bootstrap (45-day blocks of entry days).
Main test, fixed before BTC was run: 21 DTE exit.      ASSET=BTC python low_iv_check.py
"""
import numpy as np
import pandas as pd

from asset import ASSET, results
from portfolio_study import ALLOC

d = pd.read_csv(results("portfolio") / "pnl_by_trade.csv", parse_dates=["date"]).set_index("date")
low = (d.cap == ALLOC[0]).to_numpy()
rng, n, B, rows = np.random.default_rng(0), len(d), 45, []
i = (rng.integers(0, n, (10000, int(np.ceil(n / B)), 1)) + np.arange(B)) % n
i = i.reshape(10000, -1)[:, :n]
for r in ("21 DTE", "50% profit", "Hold"):
    x = (d[r] / d.spot * 100).to_numpy()
    w = low[i]
    a = np.where(w, x[i], 0).sum(1) / np.maximum(w.sum(1), 1)
    b = np.where(~w, x[i], 0).sum(1) / np.maximum((~w).sum(1), 1)
    ok = (w.sum(1) > 0) & ((~w).sum(1) > 0)
    q = lambda v: np.percentile(v[ok], [2.5, 97.5])
    rows.append({"exit": r, "low_days": low.sum(), "other_days": (~low).sum(), "low_pop": (x[low] > 0).mean() * 100,
                 "other_pop": (x[~low] > 0).mean() * 100, "low_avg": x[low].mean(), "low_ci": q(a).round(2),
                 "other_avg": x[~low].mean(), "other_ci": q(b).round(2), "gap": x[~low].mean() - x[low].mean(),
                 "gap_ci": q(b - a).round(2), "gap_positive_share": ((b - a)[ok] > 0).mean()})
o = pd.DataFrame(rows).round(2)
o.to_csv(results("portfolio") / "low_iv_check.csv", index=False)
print(ASSET, "\n", o.T.to_string(header=False))
