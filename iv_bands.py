"""IV of the strangles actually sold (30-60 DTE, ~16 delta) with DVOL, IV rank, IV percentile and band.

IV percentile (book eq. 3.1): share of the previous 365 days with DVOL below today's.
IV rank (book eq. 3.2): (today - 1y low) / (1y high - 1y low), on daily DVOL closes.
    python iv_bands.py          (run strangle_study.py first)
"""
import numpy as np
import pandas as pd

from asset import DVOL, results
from portfolio_study import ALLOC, PCT

t = pd.read_csv(results("strangle") / "trades.csv", parse_dates=["date", "expiry"]).set_index("date")
v = pd.read_csv(DVOL, parse_dates=["date"]).set_index("date").close
r = v.rolling(366)
ivp = r.apply(lambda x: (x[:-1] < x[-1]).mean(), raw=True)
lo, hi = r.min(), r.max()
d = t[["expiry", "dte", "spot", "put_K", "call_K", "put_iv", "call_iv"]].copy()
d["strangle_iv"] = t.iv
d["dvol"], d["dvol_1y_low"], d["dvol_1y_high"] = v, lo, hi
d["iv_percentile"], d["iv_rank"] = ivp * 100, (v - lo) / (hi - lo) * 100
d["margin_cap_pct"] = np.array(ALLOC)[np.searchsorted(PCT, ivp.reindex(d.index).to_numpy(), side="right")] * 100
d["pnl_hold"] = t.pnl
assert d.notna().all().all()
num = d.select_dtypes("number").columns
d[num] = d[num].round(2)
d.to_csv(results("portfolio") / "iv_by_trade_day.csv")

cols = ["put_iv", "call_iv", "strangle_iv", "dvol", "iv_percentile", "iv_rank", "dte"]
print(d[cols].describe().round(1).to_string(), "\n")
print("latest:", d.index[-1].date(), "\n")
g = d.groupby("margin_cap_pct")
b = pd.DataFrame({"days": g.size(), "mean_iv": g.strangle_iv.mean(), "min_iv": g.strangle_iv.min(), "max_iv": g.strangle_iv.max(),
                  "mean_dvol": g.dvol.mean(), "min_dvol": g.dvol.min(), "max_dvol": g.dvol.max(),
                  "mean_percentile": g.iv_percentile.mean(), "mean_rank": g.iv_rank.mean()}).round(1)
b.to_csv(results("portfolio") / "iv_bands.csv")
print(b.to_string(), "\n")
print(d.groupby(d.index.year)[cols].mean().round(1).to_string(), "\n")
n = v.index[-1]
print("now", n.date(), "dvol", v[n], "ivp", round(ivp[n] * 100, 1), "ivr", round((v[n] - lo[n]) / (hi[n] - lo[n]) * 100, 1), "1y", lo[n], hi[n])
w = v[-365:]
print("DVOL needed today for each band (43/63/88.5/95.5):", w.quantile(PCT).round(1).tolist())
