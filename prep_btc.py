"""BTC inputs matching the ETH ones: price and DVOL extended to 2026-12-20, and the daily 45-day IV file
(real Deribit trades from 2024-11-21, before that estimated from DVOL). Run with ASSET=BTC after build_iv45_deribit.py."""
import io
import json
import urllib.request
import zipfile

import numpy as np
import pandas as pd

from asset import ASSET, DVOL, IV_DAILY, IV_DERIBIT, SPOT

assert ASSET == "BTC"
END = pd.Timestamp("2026-12-20")
rd = lambda f: pd.read_csv(f, parse_dates=["date"]).set_index("date")
get = lambda u: urllib.request.urlopen(u, timeout=60).read()


def extend(old, new, f):
    c = old.join(new, rsuffix="_n", how="inner")
    e = pd.concat([old, new[new.index > old.index[-1]]])[:END]
    gaps = len(pd.date_range(e.index[0], e.index[-1])) - len(e)
    print(f, "overlap", len(c), "max close diff", (c.close - c.close_n).abs().max(), "missing days", gaps, "last", e.index[-1].date())
    e.to_csv(f)
    return e


k = []
base = "https://data.binance.vision/data/spot/"
for u in [f"monthly/klines/BTCUSDT/1d/BTCUSDT-1d-{m}" for m in ("2026-10", "2026-11")] + \
         [f"daily/klines/BTCUSDT/1d/BTCUSDT-1d-2026-12-{d:02d}" for d in range(1, 21)]:
    k.append(pd.read_csv(zipfile.ZipFile(io.BytesIO(get(base + u + ".zip"))).open(u.split("/")[-1] + ".csv"), header=None))
k = pd.concat(k)
k.index = pd.to_datetime(k[0], unit="us").dt.normalize().rename("date")
k = k[[1, 2, 3, 4, 5]].set_axis(["open", "high", "low", "close", "volume"], axis=1).sort_index()
extend(rd("data/BTCUSDT_1d_binance.csv"), k, SPOT)

ms = lambda s: int(pd.Timestamp(s).timestamp() * 1000)
r = json.loads(get(f"https://www.deribit.com/api/v2/public/get_volatility_index_data?currency=BTC&start_timestamp={ms('2026-09-01')}"
                   f"&end_timestamp={ms(END)}&resolution=1D"))["result"]["data"]
v = pd.DataFrame(r, columns=["date", "open", "high", "low", "close"])
v["date"] = pd.to_datetime(v.date, unit="ms")
v = extend(rd("data/BTC_DVOL_1d_deribit.csv"), v.set_index("date").sort_index(), DVOL).close

d = rd(IV_DERIBIT)
cols = [c for c in d if c.endswith("_iv")]
j = d.join(v.rename("dvol"), how="inner")
est = pd.DataFrame({c: np.polyval(np.polyfit(j.dvol, j[c], 1), v) for c in cols}, index=v.index)
est["source"] = "estimated_from_dvol"
ix = d.index.intersection(est.index)
est.loc[ix, cols], est.loc[ix, "source"] = d.loc[ix, cols], "deribit"
est.insert(0, "dvol", v)
est.round(3).to_csv(IV_DAILY)
print(est.source.value_counts().to_dict(), "band vs DVOL corr", round(j.band_iv.corr(j.dvol), 3))
