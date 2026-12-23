"""Which underlying the Deribit study scripts run on: ASSET=ETH (default) or ASSET=BTC."""
import os
from pathlib import Path

ASSET = os.environ.get("ASSET", "ETH")
assert ASSET in ("ETH", "BTC")
IV_DERIBIT = f"data/options/{ASSET}_IV45_16_25d_deribit.csv"
IV_DAILY = f"data/options/{ASSET}_IV45_16_25d_daily.csv"
DVOL = f"data/{ASSET}_DVOL_1d_deribit_ext.csv"
SPOT = f"data/{ASSET}USDT_1d_binance_ext.csv"
DELIVERY = f"data/{ASSET}_delivery_deribit.csv"


def results(name):
    return Path("results") / (name if ASSET == "ETH" else f"{name}_{ASSET.lower()}")
