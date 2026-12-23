"""Short 45 DTE 16-delta ETH strangle, held to expiry (book ch. 3), on Deribit data.

Every day: take the listed expiry closest to 45 days (30-60 allowed) and the listed put and call
strikes closest to 16 delta, price them off that day's trade-fitted smile at the end-of-day index,
settle at Deribit's official delivery price. USD per 1 ETH of contracts; the ETH-paid premium is
treated as converted to USD at entry.
Costs: measured shortfall of real sell-side trades vs the smile, plus Deribit's option fee
(0.03 % of index, max 12.5 % of premium) and delivery fee (0.015 %, same cap) on an ITM leg.
    python strangle_study.py <folder from fetch_deribit_trades.py>
"""
import json
import sys
import warnings
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.special import ndtr, ndtri
from scipy.stats import skew

from asset import ASSET, DELIVERY, IV_DERIBIT, results
from build_iv45_deribit import otm_trades, smile_line

warnings.filterwarnings("ignore", message="obj.round has no effect")
API, OUT, DAY = "https://www.deribit.com/api/v2/public/", results("strangle"), pd.Timedelta(days=1)
DTE_LO, DTE_HI, TARGET, DELTA, BLOCK = 30, 60, 45, 0.16, 45


def api(host, q):
    with urllib.request.urlopen(host + q, timeout=90) as r:
        return json.load(r)["result"]


def deliveries():
    f = Path(DELIVERY)
    if not f.exists():
        rows = []
        for off in range(0, 800, 100):
            rows += api(API, f"get_delivery_prices?index_name={ASSET.lower()}_usd&count=100&offset={off}")["data"]
        pd.DataFrame(rows).drop_duplicates("date").sort_values("date").to_csv(f, index=False)
    return pd.read_csv(f, parse_dates=["date"]).set_index("date").delivery_price


def listings(folder):
    f = Path(folder) / "instruments.csv"
    if not f.exists():
        r = api("https://history.deribit.com/api/v2/public/", f"get_instruments?currency={ASSET}&kind=option&expired=true")
        pd.DataFrame(r)[["instrument_name", "strike", "option_type", "expiration_timestamp",
                         "creation_timestamp"]].to_csv(f, index=False)
    d = pd.read_csv(f)
    d["exp"] = pd.to_datetime(d.expiration_timestamp, unit="ms")
    d["born"] = pd.to_datetime(d.creation_timestamp, unit="ms")
    return d[d.exp > "2024-11-01"]


def price(F, K, sd, call):
    d1 = np.log(F / K) / sd + sd / 2
    c = F * ndtr(d1) - K * ndtr(d1 - sd)
    return c if call else c - F + K


def on_smile(line, F, K, T, call):
    """|delta| and IV of strike(s) K, solved consistently with IV = line(|delta|)."""
    ad = np.full(len(K), 0.2)
    for _ in range(60):
        sd = np.polyval(line, ad) / 100 * np.sqrt(T)
        d1 = np.log(F / K) / sd + sd / 2
        ad = 0.5 * ad + 0.5 * np.clip(ndtr(d1) if call else ndtr(-d1), 0.02, 0.5)
    return ad, np.polyval(line, ad)


def entry(a):
    """Pick and price one day's strangle; also return real trades in the chosen strikes."""
    path, lst = a
    d = otm_trades(path)
    if d is None or d.empty:
        return None
    day = pd.Timestamp(path.name[:10])
    now, S = day + DAY, d.sort_values("timestamp").index_price.iloc[-1]
    lst = lst[lst.born < now]
    exps = [e for e in lst.exp.unique() if DTE_LO <= (e - now) / DAY <= DTE_HI]
    for e in sorted(exps, key=lambda e: abs((e - now) / DAY - TARGET)):
        g = d[d.exp == e]
        lines = {c: smile_line(h.ad.to_numpy(), h.iv.to_numpy()) for c, h in g.groupby("call")}
        if len(lines) == 2 and all(v is not None for v in lines.values()):
            break
    else:
        return None
    T, F = (e - now) / DAY / 365, S * g.basis.median()
    out, real = {"date": day, "expiry": e, "dte": T * 365, "spot": S, "forward": F}, []
    for side, c in (("put", False), ("call", True)):
        K = np.sort(lst[(lst.exp == e) & (lst.option_type == side)].strike.unique())
        ad, iv = on_smile(lines[c], F, K, T, c)
        i = np.abs(ad - DELTA).argmin()
        px = lambda v: price(F, K[i], v / 100 * np.sqrt(T), c)
        out.update({f"{side}_K": K[i], f"{side}_delta": ad[i], f"{side}_iv": iv[i], f"{side}_px": px(iv[i]),
                    f"{side}_vega": (px(iv[i] + .5) - px(iv[i] - .5))})
        t = g[(g.call == c) & (g.K == K[i])]
        real.append(pd.DataFrame({"side": side, "dir": t.direction, "gap": t.iv - np.polyval(lines[c], t.ad)}))
    return out, pd.concat(real).assign(date=day)


def boot(x, f, reps=4000):
    """95 % circular block bootstrap interval of f, blocks of 45 daily entries."""
    x, rng = np.asarray(x, float), np.random.default_rng(0)
    k = int(np.ceil(len(x) / BLOCK))
    i = (rng.integers(0, len(x), (reps, k, 1)) + np.arange(BLOCK)) % len(x)
    return np.percentile(f(x[i.reshape(reps, -1)[:, :len(x)]]), [2.5, 97.5])


def stats(name, pnl, credit, spot):
    q = np.sort(pnl)[:max(1, int(round(len(pnl) * .05)))]
    a, b = boot(pnl, lambda v: v.mean(1)), boot(pnl > 0, lambda v: v.mean(1)) * 100
    ok = len(pnl) >= 2 * BLOCK        # too few days to bootstrap otherwise
    return {"sample": name, "trades": len(pnl), "pop_pct": (pnl > 0).mean() * 100, "pop_lo": b[0] if ok else np.nan, "pop_hi": b[1] if ok else np.nan,
            "avg_credit": credit.mean(), "avg_pnl": pnl.mean(), "pnl_lo": a[0] if ok else np.nan, "pnl_hi": a[1] if ok else np.nan,
            "pnl_pct_of_credit": pnl.sum() / credit.sum() * 100, "avg_pnl_pct_spot": (pnl / spot).mean() * 100,
            "median_pnl": pnl.median(), "std": pnl.std(), "skew": skew(pnl), "cvar5": q.mean(),
            "worst": pnl.min(), "worst_x_credit": (pnl / credit).min()}


def constant_45(dlv_close):
    """Cross-check: exact 45-day, exact 16-delta strikes from the constant-maturity IV file, no costs."""
    c = pd.read_csv(IV_DERIBIT, parse_dates=["date"]).set_index("date")
    d = c.join(dlv_close.rename("S"), how="inner")
    d["end"] = dlv_close.shift(-TARGET, freq=None).reindex(d.index)
    d = d.dropna(subset=["end"])
    F, z, rt = d.S * (1 + (d.basis_far - 1) * TARGET / d.dte_far), -ndtri(DELTA), np.sqrt(TARGET / 365)
    sp, sc = d.put16_iv / 100 * rt, d.call16_iv / 100 * rt
    Kp, Kc = F * np.exp(-z * sp + sp ** 2 / 2), F * np.exp(z * sc + sc ** 2 / 2)
    cr = price(F, Kp, sp, False) + price(F, Kc, sc, True)
    return cr - (Kp - d.end).clip(lower=0) - (d.end - Kc).clip(lower=0), cr, d.S


def figure(t):
    ink, sec, blue, orange = "#191919", "#666666", "#257de0", "#f47230"
    plt.rcParams.update({"font.size": 10, "axes.edgecolor": "#cccccc", "text.color": ink,
                         "axes.labelcolor": sec, "xtick.color": sec, "ytick.color": sec})
    fig, (a, b) = plt.subplots(2, 1, figsize=(11, 8.5))
    x = t.pnl / t.credit * 100
    bins = np.arange(np.floor(x.min() / 50) * 50, 151, 50)
    n, _, bars = a.hist(x, bins=bins, color=blue, rwidth=.92)
    for r, l in zip(bars, bins):
        r.set_facecolor(blue if l >= 0 else orange)
    a.axvline(x.mean(), color=ink, lw=1.2, ls="--")
    a.annotate(f"average {x.mean():.0f}%", (x.mean(), a.get_ylim()[1] * .93), xytext=(-6, 0),
               textcoords="offset points", ha="right")
    a.set_title("P/L per strangle, % of premium collected (blue = profit, orange = loss)", loc="left", weight="bold")
    a.set_xlabel("P/L after costs, % of premium")
    a.set_ylabel("Number of entry days")
    m = t.pnl > 0
    for k, c, l in ((m, blue, "Profit"), (~m, orange, "Loss")):
        b.scatter(t.index[k], t.pnl[k], s=16, color=c, label=l, edgecolor="white", lw=.3)
    b.axhline(0, color="#999999", lw=1)
    b.set_title(f"P/L by entry date, USD per 1 {ASSET} strangle", loc="left", weight="bold")
    b.set_ylabel("P/L after costs, USD")
    b.legend(frameon=False, loc="lower right", ncol=2)
    for ax in (a, b):
        ax.grid(axis="y", color="#e6e6e6", lw=.7)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(OUT / "strangle_pnl.png", dpi=160)


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    OUT.mkdir(parents=True, exist_ok=True)
    dlv, lst = deliveries(), listings(folder)
    lst = lst[lst.exp.dt.normalize() <= dlv.index[-1]]      # settled expiries only
    files = sorted(folder.glob("*.csv.gz"))
    with ProcessPoolExecutor() as ex:
        r = [x for x in ex.map(entry, [(f, lst) for f in files], chunksize=16) if x]
    t = pd.DataFrame([x[0] for x in r]).set_index("date").sort_index()
    gaps = pd.concat([x[1] for x in r])
    hs = -gaps[gaps.dir == "sell"].groupby("side").gap.mean()
    print("trades in chosen strikes: IV minus smile\n",
          gaps.groupby(["side", "dir"]).gap.agg(["size", "mean", "median"]).round(2).to_string())
    print("days with a real sell in both strikes:",
          gaps[gaps.dir == "sell"].groupby("date").side.nunique().eq(2).sum(), "of", len(t))

    t["settle"] = dlv.reindex(t.expiry.dt.normalize()).to_numpy()
    assert t.settle.notna().all()
    t["put_loss"], t["call_loss"] = (t.put_K - t.settle).clip(lower=0), (t.settle - t.call_K).clip(lower=0)
    t["credit"] = t.put_px + t.call_px
    t["pnl_gross"] = t.credit - t.put_loss - t.call_loss
    t["cost"] = sum(max(hs[s], 0) * t[f"{s}_vega"] + np.minimum(.0003 * t.spot, .125 * t[f"{s}_px"])
                    + np.minimum(.00015 * t.settle, .125 * t[f"{s}_loss"]) for s in ("put", "call"))
    t["pnl"] = t.pnl_gross - t.cost
    t["iv"] = (t.put_iv + t.call_iv) / 2
    t.round(4).to_csv(OUT / "trades.csv")

    rows = [stats("After costs", t.pnl, t.credit, t.spot), stats("Before costs", t.pnl_gross, t.credit, t.spot),
            stats("Put leg, before costs", t.put_px - t.put_loss, t.put_px, t.spot),
            stats("Call leg, before costs", t.call_px - t.call_loss, t.call_px, t.spot)]
    rows += [stats(f"Entered {y}", g.pnl, g.credit, g.spot) for y, g in t.groupby(t.index.year)]
    rows += [stats(f"IV {q.left:.0f}-{q.right:.0f}", g.pnl, g.credit, g.spot)
             for q, g in t.groupby(pd.qcut(t.iv, 3), observed=True)]
    close = pd.Series({pd.Timestamp(f.name[:10]): pd.read_csv(f, usecols=["index_price", "timestamp"])
                      .sort_values("timestamp").index_price.iloc[-1] for f in files if f.stat().st_size > 200})
    rows.append(stats("Cross-check: exact 45d/16-delta, before costs", *constant_45(close)))
    s = pd.DataFrame(rows).round(1)
    s.to_csv(OUT / "summary.csv", index=False)
    print(s.T.to_string(header=False))

    # one position at a time: each expiry sold once, on the entry day closest to 45 days out
    one = t.assign(k=(t.dte - TARGET).abs()).sort_values("k").groupby("expiry").head(1).sort_index()
    one[["expiry", "dte", "spot", "put_K", "call_K", "credit", "settle", "cost", "pnl"]].round(1).to_csv(OUT / "one_per_expiry.csv")
    print(one[["expiry", "dte", "spot", "put_K", "call_K", "credit", "settle", "pnl"]].round(1).to_string())
    print("sum", one.pnl.sum().round(1), "wins", (one.pnl > 0).sum(), "of", len(one), "credit", one.credit.sum().round(1))
    print(t[["dte", "put_delta", "call_delta", "put_iv", "call_iv", "cost"]].describe().round(3).to_string())
    print("entries", t.index[0], t.index[-1], "expiries", t.expiry.nunique())
    figure(t)
