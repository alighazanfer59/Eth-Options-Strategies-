"""IV overstatement (The Unlucky Investor's Guide, ch. 2) and IV vs realized vol, 45-day horizon.

Book test : |S(t+45d)/S(t) - 1| <= IV(t) * sqrt(45/365)   (theory: 68%)
Vol test  : IV(t) > annualized realized vol of the next 45 days
Strike test: does ETH finish between the actual 45 DTE x-delta put and call strikes?
"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import norm

H = 45


def series(price_csv, iv, ppy):
    """Daily table; H calendar days ahead. ppy = return observations per year."""
    s = pd.read_csv(price_csv, parse_dates=["date"]).set_index("date").close
    r2 = np.log(s).diff().pow(2).cumsum()
    cal = s.reindex(pd.date_range(s.index[0], s.index[-1])).ffill()
    c2 = r2.reindex(cal.index).ffill()
    n = pd.Series(np.arange(len(s)), s.index).reindex(cal.index).ffill()
    f = lambda x: x.shift(-H)
    d = pd.DataFrame({"spot": s, "iv": iv})
    d["move"] = (f(cal) / cal - 1) * 100
    d["exp_move"] = d.iv * np.sqrt(H / 365)
    d["rv"] = 100 * np.sqrt((f(c2) - c2) / (f(n) - n) * ppy)
    d = d.dropna()
    d["inside"] = d.move.abs() <= d.exp_move
    d["iv_gt_rv"] = d.iv > d.rv
    d["vrp"] = d.iv - d.rv
    return d


def ci(x, reps=2000, seed=0):
    """95% circular block bootstrap (block = 45 rows), because windows overlap."""
    x = np.asarray(x, float)
    rng = np.random.default_rng(seed)
    k = int(np.ceil(len(x) / H))
    i = (rng.integers(0, len(x), (reps, k, 1)) + np.arange(H)) % len(x)
    return np.percentile(x[i.reshape(reps, -1)[:, :len(x)]].mean(1), [2.5, 97.5])


def row(name, d):
    a, b = ci(d.inside) * 100, ci(d.iv_gt_rv) * 100
    v = ci(d.vrp)
    return {"sample": name, "from": d.index[0].date(), "to": d.index[-1].date(), "days": len(d),
            "indep_windows": round((d.index[-1] - d.index[0]).days / H + 1, 1),
            "inside_pct": d.inside.mean() * 100, "inside_lo": a[0], "inside_hi": a[1],
            "iv_gt_rv_pct": d.iv_gt_rv.mean() * 100, "gt_lo": b[0], "gt_hi": b[1],
            "mean_iv": d.iv.mean(), "mean_rv": d.rv.mean(), "mean_vrp": d.vrp.mean(),
            "vrp_lo": v[0], "vrp_hi": v[1]}


def iv_csv(path, col="close"):
    return pd.read_csv(path, parse_dates=["date"]).set_index("date")[col]


COLS = [f"{s}{k}_iv" for s in ("put", "call") for k in (16, 20, 25)] + ["put_band_iv", "call_band_iv", "band_iv"]


def strikes(price, ch, k):
    """Share of days ETH finished beyond / between the k-delta strikes 45 days later."""
    d = series(price, ch.band_iv, 365)
    c = ch.loc[d.index]
    basis = 1 + (c.basis_far.fillna(1) - 1) * H / c.dte_far if "basis_far" in c else 1.0
    F, z = d.spot * basis, -norm.ppf(k / 100)
    sp, sc = (c[f"{x}{k}_iv"] / 100 * np.sqrt(H / 365) for x in ("put", "call"))
    kp, kc = F * np.exp(-z * sp + sp ** 2 / 2), F * np.exp(z * sc + sc ** 2 / 2)
    end = d.spot * (1 + d.move / 100)
    ok = (end >= kp) & (end <= kc)
    lo, hi = ci(ok) * 100
    theory = 1 - norm.cdf(-z + sp) - norm.cdf(-z - sc)      # Black-76 P(between strikes)
    return {"delta": k, "days": len(d), "between_pct": ok.mean() * 100, "lo": lo, "hi": hi,
            "theory_pct": theory.mean() * 100, "below_put_pct": (end < kp).mean() * 100,
            "above_call_pct": (end > kc).mean() * 100,
            "avg_put_otm_pct": (1 - kp / d.spot).mean() * 100, "avg_call_otm_pct": (kc / d.spot - 1).mean() * 100}


def load_chain(src):
    return pd.read_csv(f"data/options/ETH_IV45_16_25d_{src}.csv", parse_dates=["date"]).set_index("date")


def figure(d, src):
    ink, sec, blue, orange = "#191919", "#666666", "#257de0", "#f47230"
    plt.rcParams.update({"font.size": 10, "axes.edgecolor": "#cccccc", "text.color": ink,
                         "axes.labelcolor": sec, "xtick.color": sec, "ytick.color": sec})
    fig, (a, b) = plt.subplots(2, 1, figsize=(11, 8.5), sharex=True)
    d = d.reindex(pd.date_range(d.index[0], d.index[-1]))
    est = src.reindex(d.index).eq("estimated_from_dvol")
    a.plot(d.iv, color=blue, lw=2, label="45-day implied vol, 16-25 delta")
    a.plot(d.rv, color=orange, lw=2, label="Realized vol over the next 45 days")
    a.set_ylabel("Annualized vol, %")
    a.set_title("ETH implied vol vs the vol that followed", loc="left", weight="bold")
    b.fill_between(d.index, -d.exp_move, d.exp_move, color=blue, alpha=.18, lw=0, label="Expected range (IV)")
    b.plot(d.move, color=orange, lw=1.6, label="Actual 45-day move")
    b.set_ylabel("Move after 45 days, %")
    b.set_title("ETH 45-day move vs its expected range", loc="left", weight="bold")
    for ax in (a, b):
        ax.fill_between(d.index, 0, 1, where=est, transform=ax.get_xaxis_transform(), color="#eeeeee",
                        zorder=0, lw=0, label="IV estimated from DVOL (no option data)")
        ax.grid(axis="y", color="#e6e6e6", lw=.7)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
        ax.legend(frameon=False, loc="upper right", ncol=3, fontsize=9)
    a.set_ylim(0, a.get_ylim()[1] * 1.12)
    b.set_ylim(top=b.get_ylim()[1] * 1.15)
    fig.tight_layout()
    fig.savefig("results/iv_rv/iv_vs_rv.png", dpi=160)


if __name__ == "__main__":
    P = "data/ETHUSDT_1d_binance_ext.csv"
    dvol = iv_csv("data/ETH_DVOL_1d_deribit_ext.csv")
    bi, de = load_chain("binance"), load_chain("deribit")

    # continuous daily file: real chain where it exists, else estimated from DVOL
    est, fit = pd.DataFrame(index=dvol.index), {}
    jd = de.join(dvol.rename("dvol"), how="inner")
    jb = bi.join(dvol.rename("dvol"), how="inner")
    for c in COLS:
        m, q = np.polyfit(jd.dvol, jd[c], 1)
        est[c] = m * dvol + q
        fit[c] = {"slope": m, "intercept": q, "corr_deribit": jd[c].corr(jd.dvol),
                  "mae_deribit": (jd[c] - m * jd.dvol - q).abs().mean(),
                  "bias_on_binance_2023": (m * jb.dvol + q - jb[c]).mean(),
                  "mae_on_binance_2023": (m * jb.dvol + q - jb[c]).abs().mean()}
    est["source"] = "estimated_from_dvol"
    for name, ch in (("binance", bi), ("deribit", de)):
        ix = ch.index.intersection(est.index)
        est.loc[ix, COLS], est.loc[ix, "source"] = ch.loc[ix, COLS], name
    est.insert(0, "dvol", dvol)
    est.round(3).to_csv("data/options/ETH_IV45_16_25d_daily.csv")
    print(pd.DataFrame(fit).T.round(3).to_string(), "\n")
    print(est.source.value_counts().to_string(), "\n")

    eth = series(P, dvol, 365)
    spy = series("data/SPY_1d.csv", iv_csv("data/VIX_1d.csv"), 252)
    rows = [row("SPY / VIX, to 2021 (method check)", spy[:"2021-12-31"]),
            row("BTC / DVOL", series("data/BTCUSDT_1d_binance.csv", iv_csv("data/BTC_DVOL_1d_deribit.csv"), 365)),
            row("ETH / DVOL", eth)]
    rows += [row(f"ETH / DVOL {y}", g) for y, g in eth.groupby(eth.index.year)]
    rows += [row(f"ETH / Binance 2023 {c}", series(P, bi[c], 365)) for c in ("put_band_iv", "call_band_iv", "band_iv")]
    rows += [row(f"ETH / Deribit 2024-26 {c}", series(P, de[c], 365)) for c in COLS]
    rows.append(row("ETH / Deribit dates, DVOL instead", eth.loc[eth.index.intersection(de.index)]))
    full = series(P, est.band_iv, 365)
    rows.append(row("ETH / 2021-26 band incl. estimates", full))
    t = pd.DataFrame(rows).round(1)
    t.to_csv("results/iv_rv/summary.csv", index=False)
    print(t.to_string(index=False), "\n")

    chain = pd.concat([bi, de])
    k = pd.DataFrame([{"source": n, **strikes(P, c, x)} for n, c in
                      (("binance_2023", bi), ("deribit_2024_26", de), ("both", chain)) for x in (16, 20, 25)]).round(1)
    k.to_csv("results/iv_rv/strike_test.csv", index=False)
    print(k.to_string(index=False), "\n")

    q = pd.qcut(full.iv, 4)
    g = full.groupby(q, observed=True).agg(days=("iv", "size"), inside_pct=("inside", "mean"),
                                           iv_gt_rv_pct=("iv_gt_rv", "mean"), mean_vrp=("vrp", "mean"))
    g[["inside_pct", "iv_gt_rv_pct"]] *= 100
    g.round(1).to_csv("results/iv_rv/by_iv_quartile.csv")
    print(g.round(1).to_string())
    full.join(est.source).round(4).to_csv("results/iv_rv/eth_45d_daily.csv", index_label="date")
    figure(full, est.source)
