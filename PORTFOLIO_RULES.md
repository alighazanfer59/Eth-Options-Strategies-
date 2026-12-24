# ETH strangles with the book's portfolio risk rules

A $100k account selling 45 DTE 16-delta ETH strangles on Deribit data, 2024-11-21 to 2026-11-27, with the
position-sizing rules of *The Unlucky Investor's Guide to Options Trading*.

![chart](results/portfolio/portfolio.png)

## Rules

| Rule | Book | Here |
|---|---|---|
| Max margin in use | 25 / 30 / 35 / 40 / 50 % at VIX 0-15 / 15-20 / 20-30 / 30-40 / 40+ (table 3.4) | Same caps, at DVOL percentile 0-43 / 43-63 / 63-88.5 / 88.5-95.5 / 95.5+ of its own past year |
| Position size | at most 5-7 % of capital | one new strangle a day while there is room, at most 7 % each |
| Margin (BPR) | larger side of max(20 % x price - OTM amount, 10 % x strike) | as is, and scaled 2.6x for ETH (below) |
| Exit | expiry, 21 DTE, or 50 % profit (ch. 6) | all three, checked once a day |

The percentiles come from how often VIX was in each range (table 3.2: 43 % below 15, 83 % below 25, 94 % below 35).
VIX 20, 30 and 40 are interpolated. Only data up to the entry day is used.

**Margin scaling.** The book says margin should cover about 95 % of losses for ETFs and 90 % for stocks. Its formula covers
only **56 %** of ETH's losses. Multiplying its 20 % / 10 % moves by 2.6 reaches 90 % on Mar 2021 - Nov 2024, before the test. In
the test it covered 97 %. Margin per strangle goes from 13 % to 35 % of ETH's price, so positions are 2.6x smaller.

## Results, 21 DTE exit

Median over 100 runs in which a random half of days is unavailable for entry; brackets are the 10th-90th percentile.

| Allocation | Return, book margin | Max drawdown | Return, ETH-scaled margin | Max drawdown |
|---|---|---|---|---|
| **Book rule, 25-50 % by IV** | **-49 %** [-57, -35] | -62 % | **-16 %** [-19, -9] | -25 % |
| Constant 30 % (same average) | -62 % [-69, -51] | -71 % | -22 % [-26, -14] | -29 % |
| Constant 15 % | -30 % [-37, -23] | -39 % | -10 % [-13, -7] | -14 % |
| Constant 65 % | -24 % [-54, +3] | -59 % | -27 % [-38, -19] | -43 % |
| *Exploratory:* nothing in low IV, else 30-50 % | +30 % [+14, +45] | -36 % | +12 % [+7, +16] | -15 % |

ETH itself fell 51 % over the period. Idle cash earns nothing here. The chart shows the single run with every day available.
All combinations, including the other exits, are in `results/portfolio/summary.csv`.

## Findings

1. **The book's rules cut the damage but did not make it profitable.**
2. **Scaling by IV helped** with the 21 DTE exit: it beat a constant allocation of the same average size in 99-100 % of runs. With hold to expiry it did not (16 % and 46 %).
3. **Low IV is where the money was lost.** Average P/L per strangle by allocation cap on the entry day:

| Cap (IV level) | 25 % (low) | 30 % | 35 % | 40 % | 50 % (high) |
|---|---|---|---|---|---|
| 2024-26, 21 DTE exit | -$71 | -$6 | +$21 | +$42 | +$29 |
| 2024-26, held to expiry | -$133 | -$39 | -$40 | +$40 | +$3 |
| 2022-24, held to expiry, % of ETH price, no costs, IV mostly estimated | -2.2 % | +1.1 % | +3.1 % | +5.0 % | +4.8 % |

4. **Closing at 21 DTE cut the average loss** from $77 to $25 per strangle and the worst-5 % average from $688 to $486.
   The 50 % profit target won 79 % of trades but still lost $28 on average, because losers ran to expiry.

## With Binance's margin

Each short leg needs max(15 % x index - OTM amount, 10 % x index) plus its market value; maintenance uses 7.5 % / 5 %. Put and call
are added, with no offset. A 16-delta strangle therefore needs about 20 % of ETH's price plus premium, between the book's 13 % and the
ETH-scaled 35 %. In this run, everything is closed when maintenance margin exceeds equity. Median return, 21 DTE exit:

| Allocation | ETH | Max drawdown | BTC (same formula assumed) | Max drawdown |
|---|---|---|---|---|
| Nothing in low IV, else 30-50 % | +21 % [12, 28] | -25 % | +38 % [33, 42] | -8 % |
| 25-50 % by IV | -31 % [-37, -19] | -45 % | +5 % [1, 10] | -26 % |
| Constant, same average | -41 % [-47, -30] | -51 % | -5 % [-9, -1] | -32 % |
| Constant 65 % | -74 % [-90, -62] | -84 % | -22 % [-34, -7] | -61 % |

The exchange allows far more size than is safe: ETH losses exceed this margin more often than the ETH-scaled one.

## Limits

* **The "nothing in low IV" variant was added after seeing the first results.** The 2022-24 row supports the idea,
  but uses mostly estimated IV. It needs a forward test before being trusted.
* One two-year period, 24 expiries, one underlying. The random runs measure entry timing luck, not a different market.
* The highest-IV bands have few days (40 % cap: 41, 50 % cap: 30).
* Checks happen once a day. A margin call here closes everything at that day's fitted price plus normal costs; in a real
  crash fills would be worse. Deribit's own margin rules are not modelled.
* In the last week of a contract, prices use the last available IV curve.

Reproduce: `python portfolio_study.py trades` after `fetch_deribit_trades.py` and `strangle_study.py`.

## IV data

`python iv_bands.py` writes `results/portfolio/iv_by_trade_day.csv` (IV sold, DVOL, IV rank, IV percentile and cap for each of
the 663 entry days) and `results/portfolio/iv_bands.csv` (summary per band).
