# Does "sell nothing in low IV" hold up on BTC?

The rule came from ETH results ([PORTFOLIO_RULES.md](PORTFOLIO_RULES.md)), so ETH could not test it. The rule and the main test
were committed (3721b49) before any BTC result was computed. **It held up on BTC**, but BTC over the same two years is not independent evidence.

**Rule:** open nothing while DVOL is below the 43rd percentile of its own past year, otherwise allow 30-50 % margin by IV band.
Same as ETH: 45 DTE 16-delta strangles, 7 % per position, exit at 21 DTE. 666 BTC entry days, 2024-11-21 to 2026-10-27, on
Deribit trades and settlement prices.

![chart](results/portfolio_btc/portfolio.png)

## Main test: P/L per strangle, % of spot, after costs, 21 DTE exit

| | Low IV | Other days | Gap |
|---|---|---|---|
| **BTC** average P/L | -0.90 % [-2.66, 0.48] | +1.59 % [1.06, 1.96] | **+2.49 [1.10, 4.21]** |
| BTC profitable | 66 % (432 days) | 93 % (234 days) | |
| ETH average P/L | -2.61 % [-5.35, -0.28] | +0.29 % [-1.62, 1.95] | +2.90 [-0.14, 6.19] |
| ETH profitable | 56 % (317 days) | 68 % (346 days) | |

95 % block-bootstrap intervals. The BTC gap is also clear of zero with the other two exits (`results/portfolio_btc/low_iv_check.csv`).

## $100k BTC account, 21 DTE exit

Median of 100 runs with a random half of days unavailable [10th-90th percentile].

| Allocation | Book margin | Max drawdown | BTC-scaled margin (2.0x) | Max drawdown |
|---|---|---|---|---|
| **Nothing in low IV, else 30-50 %** | **+64 %** [55, 73] | -12 % | **+27 %** [24, 30] | -6 % |
| 25-50 % by IV | +2 % [-6, 9] | -41 % | +7 % [4, 11] | -17 % |
| Constant 28 % (same average as 25-50 %) | -15 % [-21, -8] | -51 % | +0 % [-3, 4] | -21 % |

With every day available the rule returned +71 % / +28 % with drawdowns of -17 % / -8 %. BTC itself fell 39 %.

## How much this proves

* **Same two years, linked markets.** P/L of same-day BTC and ETH strangles correlates 0.70, and the low-IV flag agrees on 66 % of days.
* **The gap has the same sign in every half-year** where both groups exist, for both coins (average P/L, % of spot, other vs low):

| | 2025 H1 | 2025 H2 | 2026 H1 | 2026 H2 |
|---|---|---|---|---|
| BTC | +1.8 vs +0.9 | +1.5 vs +0.5 | +1.4 vs **-6.5** | +1.4 vs -1.2 |
| ETH | -1.8 vs -4.4 | +1.7 vs -2.3 | +2.9 vs -4.7 | no other days |

* **On BTC the damage came from a few sell-offs** (February, June and August 2026) that hit strangles opened at low IV. In 2025 low-IV
  BTC strangles made a little money, so the rule also gave up profit.
* **Earlier years agree:** Mar 2022 - Nov 2024, BTC, held to expiry, averages -2.5 % of spot in low IV and +0.5 to +4.8 % in the other bands.
  That uses IV estimated from DVOL and no costs.
* The rule was idle for long stretches (most of April to October 2025).
* A 93 % win rate is from 234 overlapping days and 16 expiries. It is not a forecast. Large losses when IV is not low remain possible: ETH lost on those days in 2025 H1.
* Daily checks, no crash slippage, and Deribit's own margin rules are not modelled.

## Reproduce

```bash
export ASSET=BTC
python fetch_deribit_trades.py trades_btc 2024-11-21 2026-12-20    # about 20 min
python build_iv45_deribit.py trades_btc && python prep_btc.py
python strangle_study.py trades_btc && python portfolio_study.py trades_btc
python low_iv_check.py && python iv_bands.py
```
