"""Download every option trade of one asset (ASSET=ETH by default, or BTC) (price, IV, index) from Deribit's public history API.

One gzipped CSV per UTC day; finished days are skipped, so it can be re-run to resume.
As of Dec 2026 the API serves nothing before late November 2024.
    python fetch_deribit_trades.py <out folder> <first day> <last day>
"""
import csv
import gzip
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from asset import ASSET

URL = "https://history.deribit.com/api/v2/public/get_last_trades_by_currency_and_time?"
COLS = ["trade_id", "timestamp", "instrument_name", "iv", "index_price", "mark_price", "price",
        "direction", "amount"]


def get(**p):
    for k in range(6):
        try:
            with urllib.request.urlopen(URL + urllib.parse.urlencode(p), timeout=60) as r:
                return json.load(r)["result"]
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            time.sleep(2 ** k)
    raise RuntimeError(f"gave up on {p}")


def fetch_day(d, out):
    f = out / f"{d}.csv.gz"
    if f.exists():
        return 0
    start = int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp() * 1000)
    end, seen = start + 86_400_000 - 1, {}
    while True:
        r = get(currency=ASSET, kind="option", start_timestamp=start, end_timestamp=end,
                count=10000, sorting="asc")
        before = len(seen)
        seen.update((t["trade_id"], t) for t in r["trades"])
        if not r["has_more"] or len(seen) == before:
            break
        start = r["trades"][-1]["timestamp"]
    tmp = f.with_suffix(".tmp")
    with gzip.open(tmp, "wt", newline="") as h:
        w = csv.DictWriter(h, COLS, extrasaction="ignore")
        w.writeheader()
        w.writerows(seen.values())
    tmp.rename(f)
    return len(seen)


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    a, b = map(date.fromisoformat, sys.argv[2:4])
    days = [a + timedelta(i) for i in range((b - a).days + 1)]
    with ThreadPoolExecutor(4) as ex:
        n = list(ex.map(lambda d: fetch_day(d, out), days))
    print(len(days), "days,", sum(n), "new trades")
