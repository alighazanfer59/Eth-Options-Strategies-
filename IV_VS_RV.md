# ETH 45-day implied vol (16-25 delta) vs realized vol

Replicates the "IV overstatement" test from chapter 2 of *The Unlucky Investor's Guide to Options
Trading* on ETH. The book reports that SPY stayed inside its 45-day expected range **87 %** of the
time in 2016-2021, against 68 % in theory.

![chart](results/iv_rv/iv_vs_rv.png)

## Results

*Inside range*: |45-day move| <= IV x sqrt(45/365), the book's test. *IV > RV*: implied vol was above
the realized vol of the following 45 days. Brackets are 95 % block-bootstrap intervals.

| Sample | Start dates | Inside range | IV > RV | Avg IV | Avg RV | IV - RV |
|---|---|---|---|---|---|---|
| Book, SPY 2016-2021 | | 87 % | | | | |
| SPY / VIX, this code (method check) | Jan 2018 - Dec 2021 | 84 % [75, 91] | 80 % | 20.3 | 16.9 | +3.4 |
| ETH / DVOL | Mar 2021 - Nov 2026 | 65 % [56, 73] | 61 % [51, 70] | 73.4 | 69.8 | +3.6 [-1.3, 8.0] |
| **ETH 16-25 delta, Deribit trades** | Nov 2024 - Nov 2026 | **54 % [40, 68]** | **50 % [35, 65]** | 65.6 | 66.6 | -1.0 [-6.8, 4.8] |
| ETH 16-25 delta, Binance chain | May - Oct 2023 | 70 % [44, 93] | 65 % [41, 88] | 40.8 | 38.7 | +2.1 [-4.9, 8.7] |

ETH / DVOL by start year:

| | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|
| Inside range | 73 % | 70 % | 75 % | 68 % | 50 % | 51 % |
| IV - RV | +10.6 | +8.5 | +5.5 | +2.2 | -4.2 | +0.1 |

Where ETH finished relative to the actual 45 DTE strikes (Deribit, Nov 2024 - Nov 2026):

| Strikes | Finished between | Theory | Below the put | Above the call |
|---|---|---|---|---|
| 16 delta | 49 % [35, 64] | 66 % | 33 % | 18 % |
| 20 delta | 42 % [28, 56] | 59 % | 38 % | 20 % |
| 25 delta | 35 % [22, 48] | 49 % | 42 % | 23 % |

This is not the probability of profit: premium collected widens the break-evens beyond the strikes.

## Data

| File | Content |
|---|---|
| `data/options/ETH_IV45_16_25d_deribit.csv` | From actual Deribit trades, 2024-11-21 to 2026-12-20, 752 of 760 days |
| `data/options/ETH_IV45_16_25d_binance.csv` | From Binance chain snapshots, 2023-05-18 to 2023-10-23, 147 days |
| `data/options/ETH_IV45_16_25d_daily.csv` | Every day since 2021-03-24. The `source` column marks real data vs `estimated_from_dvol` |
| `results/iv_rv/eth_45d_daily.csv` | Daily IV, expected move, actual move, realized vol, for your own comparisons |

Columns are IV in % for the 16/20/25 delta put and call at a constant 45 days, plus put, call and combined averages.

## Limits

* **Few independent windows.** 45-day windows overlap, so two years is about 17 independent
  observations and 2021-2026 about 47. Hence the wide intervals.
* **No strike-level data for Mar 2021 - Nov 2024 outside the Binance window.** Deribit's public API
  serves nothing before 2024-11-21. Those 1,199 days are a linear estimate from DVOL
  (fitted on Deribit 2024-26). Checked against Binance 2023, that estimate ran 2.6 points too high.
* DVOL is a 30-day index, like the VIX the book uses, so the DVOL rows are the closest match to the book's method.
* The Deribit series is the average level over each UTC day, from trades at bid and ask, not a closing mark.

## Reproduce

```bash
python fetch_deribit_trades.py trades 2024-11-21 2026-12-20   # about 15 min, 94 MB, resumable
python build_iv45_deribit.py trades
python iv_rv_study.py
```
`build_iv45_binance.py` rebuilds the 2023 file from Binance's public `data/option/daily/EOHSummary/ETHUSDT` zips.
