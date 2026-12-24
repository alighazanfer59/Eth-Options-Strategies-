"""Portfolio of short 45 DTE 16-delta ETH strangles under the book's risk rules (tables 3.2, 3.4, ch. 4, 6).

Each day-end: settle / apply the exit rule / margin check, then, if the margin in use is below the
allocation target, open ONE new strangle sized to at most 7 % of equity in margin (BPR).
Allocation target = book table 3.4, with VIX levels mapped to the percentile of today's ETH DVOL within
its own past 365 days, using how often VIX sat in each range (table 3.2). No future data is used.
BPR (book ch. 4, matches all of table 4.1): larger side of max(20 % x S - OTM amount, 10 % x K).
"ETH-scaled" multiplies the 20 % / 10 % by a factor so BPR covers 90 % of losses, the book's own standard
for single stocks, calibrated only on Mar 2021 - Nov 2024, i.e. before the test period.
    python portfolio_study.py <folder from fetch_deribit_trades.py>      (run strangle_study.py first)
"""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.special import ndtr, ndtri

from asset import ASSET, DVOL, IV_DAILY, SPOT, results
from build_iv45_deribit import otm_trades, smile_line
from strangle_study import price

OUT, DAY, START = results("portfolio"), pd.Timedelta(days=1), 100_000.0
HALF_SPREAD = 0.5             # vol points per leg, entry and exit (measured: 0.43 calls, 0.50 puts)
MAX_POS, MIN_POS, SEEDS = 0.07, 0.01, 100
SKIP = "Nothing in low IV, else 30-50%"      # exploratory: chosen after seeing the first results
PCT, ALLOC = [0.43, 0.63, 0.885, 0.955], [0.25, 0.30, 0.35, 0.40, 0.50]   # VIX 15, 20, 30, 40


def day_lines(path):
    d = otm_trades(path)
    if d is None or d.empty:
        return None
    out = {}
    for e, g in d.groupby("exp"):
        for c, h in g.groupby("call"):
            b = smile_line(h.ad.to_numpy(), h.iv.to_numpy())
            if b is not None:
                out[(e, c)] = (b, g.basis.median())
    return pd.Timestamp(path.name[:10]), d.sort_values("timestamp").index_price.iloc[-1], out


def smile_iv(b, F, K, T, call):
    ad = np.full(len(K), 0.2)
    for _ in range(40):
        sd = np.maximum(np.polyval(b, ad), 10) / 100 * np.sqrt(T)
        d1 = np.log(F / K) / sd + sd / 2
        ad = 0.5 * ad + 0.5 * np.clip(ndtr(d1) if call else ndtr(-d1), 0.02, 0.5)
    return np.maximum(np.polyval(b, ad), 10)


def bpr(S, Kp, Kc, m=1.0, maintenance=False):
    """Margin per strangle, on top of the options' own market value.
    "binance": each leg max(a x S - OTM, b x S), legs added; a, b = 15 %, 10 % initial and 7.5 %, 5 % maintenance.
    Matches the figures Binance showed for ETH options in Dec 2026; assumed the same for BTC."""
    if m == "binance":
        a, b = (.075, .05) if maintenance else (.15, .10)
        return (np.maximum(a * S - np.maximum(S - Kp, 0), b * S) + np.maximum(a * S - np.maximum(Kc - S, 0), b * S))
    put = np.maximum(.2 * m * S - np.maximum(S - Kp, 0), .1 * m * Kp)
    call = np.maximum(.2 * m * S - np.maximum(Kc - S, 0), .1 * m * Kc)
    return np.maximum(put, call)


def synth(c):
    """Hold-to-expiry P/L of exact 45-day, 16-delta strangles from the constant-maturity IV file, no costs."""
    S = pd.read_csv(SPOT, parse_dates=["date"]).set_index("date").close
    d = c.join(S.rename("S"))
    d["end"] = S.shift(-45).reindex(d.index)
    z, rt = -ndtri(.16), np.sqrt(45 / 365)
    sp, sc = d.put16_iv / 100 * rt, d.call16_iv / 100 * rt
    d["Kp"], d["Kc"] = d.S * np.exp(-z * sp + sp ** 2 / 2), d.S * np.exp(z * sc + sc ** 2 / 2)
    d["pnl"] = (price(d.S, d.Kp, sp, False) + price(d.S, d.Kc, sc, True)
                - (d.Kp - d.end).clip(lower=0) - (d.end - d.Kc).clip(lower=0))
    return d.dropna(subset=["pnl"])


def calibrate():
    """Scale factor so BPR covers 90 % of losing trades, pre-test data only."""
    c = pd.read_csv(IV_DAILY, parse_dates=["date"]).set_index("date")
    d = synth(c[:pd.Timestamp("2024-11-20") - 45 * DAY])
    L = d.pnl < 0
    cover = lambda m: (-d.pnl[L] <= bpr(d.S, d.Kp, d.Kc, m)[L]).mean()
    grid = np.arange(1, 8, .1)
    m = next(x for x in grid if cover(x) >= .90)
    return round(float(m), 1), cover(1.0), int(L.sum())


def mark_all(t, lines, settle):
    """Per entry x day: cost to buy back (mid), closing cost, spot. NaN outside the holding period."""
    days = sorted(lines)
    ix = {d: i for i, d in enumerate(days)}
    mid, cost = np.full((len(t), len(days)), np.nan), np.full((len(t), len(days)), np.nan)
    spot = np.array([lines[d][0] for d in days])
    for e, g in t.groupby("expiry"):
        rows, last, stale = g.i.to_numpy(), {}, 0
        for d in days[ix[g.index[0]]:]:
            T = (e - d - DAY) / DAY / 365
            if T <= 0:
                break
            S = lines[d][0]
            for c in (False, True):
                if (e, c) in lines[d][1]:
                    last[c] = lines[d][1][(e, c)]
            m, k = 0, 0
            for c in (False, True):
                K = g["call_K" if c else "put_K"].to_numpy()
                b, basis = last[c]
                # the forward premium shrinks to zero at expiry when a stale day is carried
                F = S * basis if (e, c) in lines[d][1] else S
                iv = smile_iv(b, F, K, T, c)
                p = np.maximum(price(F, K, iv / 100 * np.sqrt(T), c), 0)
                vega = price(F, K, (iv + .5) / 100 * np.sqrt(T), c) - price(F, K, (iv - .5) / 100 * np.sqrt(T), c)
                m, k = m + p, k + HALF_SPREAD * vega + np.minimum(.0003 * S, .125 * p)
            on = g.index <= d
            mid[rows[on], ix[d]], cost[rows[on], ix[d]] = m[on], k[on]
    return days, ix, spot, mid, cost


def exit_table(t, days, ix, mid, cost, rule):
    """Exit day index and cash paid per unit for every entry, given the exit rule."""
    xd, paid = np.zeros(len(t), int), np.zeros(len(t))
    for r in t.itertuples():
        e_ix = ix[r.expiry.normalize()]                       # settles 08:00 that day
        fee = sum(min(.00015 * r.settle, .125 * x) for x in (r.put_loss, r.call_loss))
        xd[r.i], paid[r.i] = e_ix, r.put_loss + r.call_loss + fee
        for j in range(ix[r.Index] + 1, e_ix):
            dte = (r.expiry - days[j] - DAY) / DAY
            out = mid[r.i, j] + cost[r.i, j]
            if (rule == "21 DTE" and dte <= 21) or (rule == "50% profit" and r.net - out >= .5 * r.net):
                xd[r.i], paid[r.i] = j, out
                break
    return xd, paid


def simulate(t, days, spot, mid, cost, xd, paid, target, m, allowed=None, log=None):
    """Daily equity. target = array of allocation caps by day, m = BPR factor."""
    entry_at = {d: i for d, i in zip(t.day_ix, t.i) if allowed is None or allowed[d]}
    Kp, Kc, net = t.put_K.to_numpy(), t.call_K.to_numpy(), t.net.to_numpy()
    cash, pos, eq, used_pct, n, calls = START, {}, np.full(len(days), np.nan), np.zeros(len(days)), 0, 0
    for j in range(len(days)):
        for i in [i for i in pos if xd[i] == j]:
            cash -= pos.pop(i) * paid[i]
        S = spot[j]
        i = np.fromiter(pos, int, len(pos))
        q = np.fromiter(pos.values(), float, len(pos))
        E = cash - (q * mid[i, j]).sum()
        used = (q * bpr(S, Kp[i], Kc[i], m)).sum()
        need = (q * bpr(S, Kp[i], Kc[i], m, maintenance=True)).sum()
        if len(i) and need > E:                               # margin call: everything is bought back
            cash -= (q * (mid[i, j] + cost[i, j])).sum()
            pos, used, calls, E = {}, 0.0, calls + 1, cash
        if E <= 0:
            eq[j:] = 0
            return eq, used_pct, n, calls
        k = entry_at.get(j)
        if k is not None:
            size = min(MAX_POS, target[j] - used / E)
            if size >= MIN_POS:
                x = size * E / bpr(S, Kp[k], Kc[k], m)
                pos[k] = x
                cash += x * net[k]
                E += x * (net[k] - mid[k, j])
                used += size * E
                n += 1
                if log is not None:
                    log.append(x * (net[k] - paid[k]))
        eq[j], used_pct[j] = E, used / E
    return eq, used_pct, n, calls


def perf(eq):
    e = pd.Series(eq)
    return (e.iloc[-1] / START - 1) * 100, (e / e.cummax() - 1).min() * 100


def luck(a):
    """Return and drawdown when a random half of the days are unavailable for entry (SEEDS draws)."""
    args, tg, m = a
    out = []
    for seed in range(SEEDS):
        ok = np.random.default_rng(seed).random(len(tg)) < .5
        eq, _, _, calls = simulate(*args, tg, m, ok)
        out.append((*perf(eq), calls))
    return np.array(out)


def pre_test(pct_all):
    """Average hold-to-expiry P/L by allocation cap, Mar 2022 - Nov 2024. IV mostly ESTIMATED from DVOL."""
    c = pd.read_csv(IV_DAILY, parse_dates=["date"]).set_index("date")
    d = synth(c[:pd.Timestamp("2024-11-20") - 45 * DAY]).join(pct_all.rename("pct")).dropna(subset=["pct"])
    d["cap"] = np.array(ALLOC)[np.searchsorted(PCT, d.pct.to_numpy(), side="right")]
    g = (d.pnl / d.S * 100).groupby(d.cap)
    return pd.DataFrame({"days": g.size(), "pop_pct": (d.pnl > 0).groupby(d.cap).mean() * 100, "avg_pnl_pct_spot": g.mean()})


def figure(days, curves, target, dvol, factor):
    ink, sec = "#191919", "#666666"
    same = next(k[2] for k in curves if "same average" in k[2])
    col = {"IV-scaled 25-50%": "#257de0", same: "#f47230", SKIP: "#00b894"}
    plt.rcParams.update({"font.size": 10, "axes.edgecolor": "#cccccc", "text.color": ink,
                         "axes.labelcolor": sec, "xtick.color": sec, "ytick.color": sec})
    fig, ax = plt.subplots(3, 1, figsize=(11, 11), sharex=True, height_ratios=[3, 3, 1.4])
    for a, mname, ttl in ((ax[0], "book", "Margin formula exactly as in the book"),
                          (ax[1], "eth", f"Margin scaled {factor}x to {ASSET}'s moves")):
        for k, c in col.items():
            a.plot(days, curves[(mname, "21 DTE", k)] / 1000, color=c, lw=2, label=k)
        a.axhline(100, color="#999999", lw=1)
        a.set_ylim(bottom=0)
        a.set_ylabel("Account, $ thousand")
        a.set_title(f"{ttl}: $100k account, strangles closed at 21 days left", loc="left", weight="bold")
        a.legend(frameon=False, ncol=3, loc="lower left")
    ax[2].step(days, target * 100, color="#257de0", lw=2, where="post")
    ax[2].set_ylim(0, 60)
    ax[2].set_ylabel("Max margin, %")
    ax[2].set_title("Allocation cap from the IV rule", loc="left", weight="bold")
    for a in ax:
        a.grid(axis="y", color="#e6e6e6", lw=.7)
        a.set_axisbelow(True)
        a.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(OUT / "portfolio.png", dpi=160)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor() as ex:
        lines = {x[0]: x[1:] for x in ex.map(day_lines, sorted(Path(sys.argv[1]).glob("*.csv.gz")), chunksize=16) if x}
    t = pd.read_csv(results("strangle") / "trades.csv", parse_dates=["date", "expiry"]).set_index("date")
    last = t.expiry.max().normalize()
    lines = {d: v for d, v in lines.items() if d <= last}
    t["i"] = range(len(t))
    t["net"] = t.credit - sum(HALF_SPREAD * t[f"{s}_vega"] + np.minimum(.0003 * t.spot, .125 * t[f"{s}_px"])
                              for s in ("put", "call"))
    days, ix, spot, mid, cost = mark_all(t, lines, None)
    t["day_ix"] = [ix[d] for d in t.index]
    chk = mid[t.i, t.day_ix] / t.credit
    print("entry mark / entry credit:", chk.describe()[["min", "50%", "max"]].round(4).to_dict())

    dv = pd.read_csv(DVOL, parse_dates=["date"]).set_index("date").close
    pct_all = dv.rolling(366).apply(lambda x: (x[:-1] < x[-1]).mean(), raw=True)
    pct = pct_all.reindex(days)
    iv_target = np.array(ALLOC)[np.searchsorted(PCT, pct.to_numpy(), side="right")]
    print("days at each cap:", pd.Series(iv_target).value_counts().sort_index().to_dict())

    factor, cov, nl = calibrate()
    b1, b2 = bpr(t.spot, t.put_K, t.call_K), bpr(t.spot, t.put_K, t.call_K, factor)
    L = t.pnl < 0
    cover = {"factor": factor, "pre_test_losses": nl, "pre_test_cover_book": cov * 100,
             "test_cover_book": (-t.pnl[L] <= b1[L]).mean() * 100, "test_cover_eth": (-t.pnl[L] <= b2[L]).mean() * 100,
             "bpr_book_pct_spot": (b1 / t.spot).mean() * 100, "bpr_eth_pct_spot": (b2 / t.spot).mean() * 100}
    pd.Series(cover).round(1).to_csv(OUT / "margin_check.csv", header=["value"])
    print(pd.Series(cover).round(1).to_string(), "\n")

    exits = {r: exit_table(t, days, ix, mid, cost, r) for r in ("Hold", "21 DTE", "50% profit")}
    rows = []
    for r, (xd, paid) in exits.items():
        p = t.net - paid
        rows.append({"exit": r, "pop_pct": (p > 0).mean() * 100, "avg_pnl": p.mean(), "pct_of_credit": p.sum() / t.credit.sum() * 100,
                     "std": p.std(), "cvar5": np.sort(p)[:33].mean(), "worst": p.min(), "avg_days": (xd - t.day_ix).mean(),
                     **{f"avg_pnl_iv_tercile_{k+1}": g.mean() for k, g in p.groupby(pd.qcut(t.iv, 3, labels=False))},
                     **{f"avg_pnl_cap_{int(c*100)}": g.mean() for c, g in p.groupby(iv_target[t.day_ix])}})
    e = pd.DataFrame(rows).round(1)
    e.to_csv(OUT / "exits_per_trade.csv", index=False)
    pd.DataFrame({"spot": t.spot, "cap": iv_target[t.day_ix], **{r: t.net - paid for r, (_, paid) in exits.items()}}
                 ).round(4).to_csv(OUT / "pnl_by_trade.csv")
    print(e.T.to_string(header=False), "\n")

    pt = pre_test(pct_all).round(1)
    pt.to_csv(OUT / "iv_rule_2022_2024.csv")
    print("Before the test period (estimated IV):\n", pt.to_string(), "\n")

    log, (xd, paid) = [], exits["Hold"]                       # accounting check
    eq = simulate(t, days, spot, mid, cost, xd, paid, np.full(len(days), .15), 1.0, log=log)
    assert eq[3] or abs(eq[0][-1] - START - sum(log)) < 1e-6 * START

    avg = round(float(iv_target.mean()), 3)
    same = f"Constant {avg*100:.0f}% (same average)"
    sizing = {"IV-scaled 25-50%": iv_target, same: np.full(len(days), avg),
              SKIP: np.where(iv_target == ALLOC[0], 0, iv_target), "Constant 15%": np.full(len(days), .15), "Constant 65%": np.full(len(days), .65)}
    rows, curves, jobs = [], {}, []
    for mname, m in (("book", 1.0), ("eth", factor), ("binance", "binance")):
        for r, (xd, paid) in exits.items():
            for k, tg in sizing.items():
                args = (t, days, spot, mid, cost, xd, paid)
                eq, u, n, calls = simulate(*args, tg, m)
                curves[(mname, r, k)] = eq
                ret, dd = perf(eq)
                rows.append({"margin": mname, "exit": r, "sizing": k, "return_pct": ret, "max_dd_pct": dd, "trades": n,
                             "margin_calls": calls, "avg_margin_used_pct": u.mean() * 100})
                jobs.append((args, tg, m))
    with ProcessPoolExecutor() as ex:
        sims = list(ex.map(luck, jobs))
    for w, a in zip(rows, sims):
        w.update(luck_p10=np.percentile(a[:, 0], 10), luck_median=np.median(a[:, 0]), luck_p90=np.percentile(a[:, 0], 90),
                 luck_dd_median=np.median(a[:, 1]), luck_profitable_pct=(a[:, 0] > 0).mean() * 100, luck_calls=a[:, 2].mean())
    # same random days, IV-scaled minus the constant cap of equal average size
    for h in range(0, len(sims), len(sizing)):
        d = sims[h][:, 0] - sims[h + 1][:, 0]
        print(rows[h]["margin"], rows[h]["exit"], "IV rule beats equal-size constant in", (d > 0).mean().round(2),
              "of draws, median gap", np.median(d).round(1), "pts")
    p = pd.DataFrame(rows).round(1)
    p.to_csv(OUT / "summary.csv", index=False)
    print(p.to_string(index=False))
    print(f"{ASSET} buy & hold:", round((spot[-1] / spot[0] - 1) * 100, 1), "| period", days[0].date(), days[-1].date())
    pd.DataFrame({" | ".join(k): v for k, v in curves.items()}, index=days).assign(iv_cap=iv_target, dvol_pct=pct).round(4).to_csv(OUT / "equity.csv", index_label="date")
    figure(days, curves, iv_target, dv, factor)
