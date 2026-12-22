"""Constant-maturity 45-day ETH IV at 16/20/25 delta from Binance option-chain snapshots.

Source: Binance's public archive, data/option/daily/EOHSummary/ETHUSDT (exists only for
2023-05-18 .. 2023-10-23). OTM options only. Each day's value is the median of its last six
hourly snapshots, so one bad mark cannot set it. 2023-08-17 (flash crash, ~21:45 UTC) stays
elevated and is flagged: the quotes themselves were dislocated.
    python build_iv45_binance.py <folder with the EOHSummary zips>
"""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

TARGET = 45.0
DELTAS = (0.16, 0.20, 0.25)
COLS = ["date", "hour", "symbol", "delta", "mark_iv"]


def one_day(path):
    d = pd.read_csv(path, usecols=COLS)
    snaps = [snapshot(g) for h, g in d.groupby("hour") if h > d.hour.max() - 6]
    snaps = pd.DataFrame([x for x in snaps if x])
    if snaps.empty:
        return None
    out = snaps.iloc[-1].copy()
    ivs = [c for c in snaps if c.endswith("_iv")]
    out[ivs] = snaps[ivs].median()
    out["n_snapshots"] = len(snaps)
    out["flag"] = "flash_crash" if out["date"] == pd.Timestamp("2023-08-17") else ""
    return out.to_dict()


def snapshot(d):
    d = d.drop_duplicates("symbol").copy()
    ts = pd.Timestamp(d.date.iloc[0]) + pd.Timedelta(hours=int(d.hour.iloc[0]))
    p = d.symbol.str.split("-", expand=True)
    d["exp"] = pd.to_datetime(p[1], format="%y%m%d") + pd.Timedelta(hours=8)
    d["K"], d["cp"] = p[2].astype(float), p[3]
    d["dte"] = (d.exp - ts) / pd.Timedelta(days=1)
    d["ad"] = d.delta.abs()
    d = d[(d.dte > 5) & d.ad.between(0.02, 0.5) & d.mark_iv.between(0.05, 4)]
    rows = {}
    for (dte, cp), g in d.groupby(["dte", "cp"]):
        g = g.sort_values("ad").drop_duplicates("ad")
        # every target delta must be bracketed by listed strikes: no extrapolation
        if len(g) >= 2 and g.ad.iloc[0] <= DELTAS[0] and g.ad.iloc[-1] >= DELTAS[-1]:
            for x in DELTAS:
                rows.setdefault(dte, {})[f"{cp}{round(x*100)}"] = np.interp(x, g.ad, g.mark_iv)
    s = pd.DataFrame(rows).T.sort_index().dropna()
    lo, hi = s[s.index <= TARGET], s[s.index >= TARGET]
    if lo.empty or hi.empty:
        return None
    a, b = lo.index[-1], hi.index[0]
    w = 0 if a == b else (TARGET - a) / (b - a)
    # linear in total variance between the two expiries that bracket 45 days
    iv = np.sqrt(((1 - w) * lo.iloc[-1] ** 2 * a + w * hi.iloc[0] ** 2 * b) / TARGET)
    out = {"date": ts.normalize(), "snapshot_utc": ts, "dte_near": a, "dte_far": b}
    out.update({("put" if k[0] == "P" else "call") + k[1:] + "_iv": v * 100 for k, v in iv.items()})
    return out


if __name__ == "__main__":
    files = sorted(Path(sys.argv[1]).glob("*.zip"))
    with ProcessPoolExecutor() as ex:
        r = [x for x in ex.map(one_day, files) if x]
    df = pd.DataFrame(r).sort_values("date")
    for side in ("put", "call"):
        df[f"{side}_band_iv"] = df[[f"{side}{k}_iv" for k in (16, 20, 25)]].mean(axis=1)
    df["band_iv"] = df[["put_band_iv", "call_band_iv"]].mean(axis=1)
    num = df.select_dtypes("number").columns
    df[num] = df[num].round(3)
    df.to_csv("data/options/ETH_IV45_16_25d_binance.csv", index=False)
    print(len(files), "files ->", len(df), "days with 45 DTE bracketed")
    print(df.describe().T[["mean", "min", "max"]].round(2).to_string())
