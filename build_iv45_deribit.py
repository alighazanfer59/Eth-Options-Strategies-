"""Daily constant-maturity 45-day ETH IV at 16/20/25 delta from actual Deribit trades.

Per day and expiry: recover the forward from each trade's own (price, IV) pair, compute Black-76
deltas, keep OTM trades, and fit a robust line of IV on |delta| separately for puts and calls.
Then interpolate in total variance between the two expiries bracketing 45 days.
A value is the average level over the UTC day, not a closing mark.
    python build_iv45_deribit.py <folder from fetch_deribit_trades.py>
"""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.special import ndtr

TARGET, DELTAS, MIN_TRADES = 45.0, (0.16, 0.20, 0.25), 5
YEAR_MS = 365 * 86_400_000


def implied_forward(px, K, sd, call):
    """Solve px = Black76(F, K) / F for F (Deribit quotes premium in ETH)."""
    lo, hi = np.full(len(K), -3.0), np.full(len(K), 3.0)  # x = ln(F/K)
    for _ in range(50):
        x = (lo + hi) / 2
        d1 = x / sd + sd / 2
        c = ndtr(d1) - np.exp(-x) * ndtr(d1 - sd)
        v = np.where(call, c, c - 1 + np.exp(-x))
        up = np.where(call, v < px, v > px)   # call rises with F, put falls
        lo, hi = np.where(up, x, lo), np.where(up, hi, x)
    return K * np.exp((lo + hi) / 2)


def smile_line(ad, iv):
    """(slope, intercept) of IV on |delta|, with two rounds of outlier trimming."""
    keep = np.ones(len(ad), bool)
    for _ in range(3):
        if keep.sum() < MIN_TRADES or np.ptp(ad[keep]) < 0.05:
            return None
        b = np.polyfit(ad[keep], iv[keep], 1)
        res = np.abs(iv - np.polyval(b, ad))
        keep = res <= 4 * 1.4826 * np.median(res[keep]) + 0.25
    if ad[keep].min() > 0.20 or ad[keep].max() < 0.20:   # must straddle the band centre
        return None
    return b


def otm_trades(path):
    """One day's trades with forward basis, expiry and |delta| (0.08-0.38 only)."""
    d = pd.read_csv(path)
    if d.empty:
        return None
    p = d.instrument_name.str.split("-", expand=True)
    K, call = p[2].astype(float).to_numpy(), (p[3] == "C").to_numpy()
    exp = pd.to_datetime(p[1], format="%d%b%y") + pd.Timedelta(hours=8)
    T = ((exp - pd.Timestamp(0)) / pd.Timedelta(milliseconds=1) - d.timestamp).to_numpy() / YEAR_MS
    ok = (T > 7 / 365) & (T < 150 / 365) & d.iv.between(5, 400).to_numpy()
    d, K, call, exp, T = d[ok].copy(), K[ok], call[ok], exp[ok], T[ok]
    sd = d.iv.to_numpy() / 100 * np.sqrt(T)
    d["basis"] = implied_forward(d.price.to_numpy(), K, sd, call) / d.index_price
    d["exp"], d["call"] = exp, call
    F = d.index_price * d.groupby("exp").basis.transform("median")
    d1 = np.log(F / K) / sd + sd / 2
    d["ad"] = np.where(call, ndtr(d1), ndtr(-d1))
    d["K"] = K
    return d[d.ad.between(0.08, 0.38)]


def one_day(path):
    d = otm_trades(path)
    if d is None:
        return None
    day = pd.Timestamp(Path(path).name[:10])
    rows, cnt, basis = {}, {}, {}
    for (e, c), g in d.groupby(["exp", "call"]):
        line = smile_line(g.ad.to_numpy(), g.iv.to_numpy())
        if line is not None:
            s = np.polyval(line, DELTAS)
            dte = (e - day) / pd.Timedelta(days=1) - 0.5   # mid-day
            for x, v in zip(DELTAS, s):
                rows.setdefault(dte, {})[f"{'call' if c else 'put'}{round(x*100)}_iv"] = v
            cnt[dte] = cnt.get(dte, 0) + len(g)
            basis[dte] = g.basis.median()
    s = pd.DataFrame(rows).T.sort_index()
    if s.shape[1] < 6:
        return None
    s = s.dropna()
    lo, hi = s[s.index <= TARGET], s[s.index > TARGET]
    if lo.empty or hi.empty:
        return None
    a, b = lo.index[-1], hi.index[0]
    w = (TARGET - a) / (b - a)
    iv = np.sqrt(((1 - w) * lo.iloc[-1] ** 2 * a + w * hi.iloc[0] ** 2 * b) / TARGET)
    return {"date": day, "dte_near": a, "dte_far": b, "n_trades": cnt[a] + cnt[b],
            "basis_far": basis[b], **iv}


if __name__ == "__main__":
    files = sorted(Path(sys.argv[1]).glob("*.csv.gz"))
    with ProcessPoolExecutor() as ex:
        r = [x for x in ex.map(one_day, files, chunksize=8) if x]
    df = pd.DataFrame(r).sort_values("date")
    for side in ("put", "call"):
        df[f"{side}_band_iv"] = df[[f"{side}{k}_iv" for k in (16, 20, 25)]].mean(axis=1)
    df["band_iv"] = df[["put_band_iv", "call_band_iv"]].mean(axis=1)
    num = df.select_dtypes("number").columns
    df[num] = df[num].round(4)
    df.to_csv("data/options/ETH_IV45_16_25d_deribit.csv", index=False)
    print(len(files), "files ->", len(df), "days")
    print(df[num].describe().T[["mean", "min", "50%", "max"]].round(3).to_string())
