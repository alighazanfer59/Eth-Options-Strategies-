# Short 45 DTE 16-delta ETH strangle, held to expiry

ETH version of the chapter 3 study in *The Unlucky Investor's Guide to Options Trading*, on real
Deribit contracts. One strangle per day, 663 entries from 2024-11-21 to 2026-10-27, over 24 expiries.
P/L is in USD per 1 ETH of contracts, after costs.

![chart](results/strangle/strangle_pnl.png)

| | ETH, 2024-2026 | SPY in the book, 2005-2021 |
|---|---|---|
| Profitable trades | **56 %** [42, 70] | 81 % |
| Average P/L | **-$77** [-146, -8] | +$44 (per 100 shares) |
| Average P/L / average premium | **-70 %** | +28 % |
| Average premium | $111 | about $157 (44 / 0.28) |
| Std deviation of P/L | $246 (2.2x premium) | $614 (3.9x premium) |
| Skew | -1.0 | |
| Average of the worst 5 % | -$688 | |
| Worst trade | -$1,067 | |

Brackets are 95 % block-bootstrap intervals. Averaging each trade's own percentage instead gives -99 % of premium (the line in the chart).

| Split | Trades | Profitable | Avg premium | Avg P/L |
|---|---|---|---|---|
| Put leg, before costs | 663 | 73 % | $62 | -$51 |
| Call leg, before costs | 663 | 81 % | $48 | -$22 |
| Entered 2024 (Nov-Dec) | 36 | 97 % | $161 | +$139 |
| Entered 2025 | 345 | 57 % | $131 | -$77 |
| Entered 2026 | 282 | 50 % | $80 | -$106 |
| Entry IV 47-65 | 221 | 34 % | $80 | -$172 |
| Entry IV 65-72 | 221 | 64 % | $125 | -$49 |
| Entry IV 72-84 | 221 | 70 % | $127 | -$11 |

Selling each of the 24 expiries once, about 45 days out: 14 wins, 10 losses, -$1,270 in total on
$2,720 of premium (`results/strangle/one_per_expiry.csv`).

## Method

* Expiry: the listed one closest to 45 days, 30-60 allowed (average 45). 43 days, nearly all at month-end, had none.
* Strikes: the listed put and call closest to 16 delta (average 0.16 for both).
* Entry price: that day's IV curve fitted to actual trades, at the end-of-day index. On 84 spot-checked legs the
  median difference from real sell fills was 0.7 %.
* Settlement: Deribit's official delivery price.
* Costs, $4 per strangle on average: real sells filled about 0.4-0.5 vol points below the curve; option fee 0.03 % of
  the index per leg; delivery fee 0.015 % on an in-the-money leg; both fees capped at 12.5 % of the option's value.
* Cross-check with exact 45-day, exact 16-delta strikes, before costs: 56 % profitable, -$78 on average (listed contracts: 56 %, -$73).

## Limits

* Daily entries overlap heavily. This is one two-year stretch with 24 expiries, not 663 independent trades. The book
  suggests about 200 occurrences to reach long-run averages.
* The average loss is only just distinguishable from zero.
* The IV split is made in hindsight on a small sample.
* No early management (50 % profit target, 21 DTE exit), no margin or liquidation modelling. A leveraged account could
  have been closed out before expiry.
* Deribit pays premium in ETH. P/L here assumes it is converted to USD at entry.

Reproduce: `python strangle_study.py trades` after `fetch_deribit_trades.py`. All trades: `results/strangle/trades.csv`.
