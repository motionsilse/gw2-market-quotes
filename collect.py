"""Collect public Trading Post price summaries. Publish only complete observations."""
import gzip
import hashlib
import json
import math
import os
import time
import zlib
from datetime import datetime, timezone
from http.client import IncompleteRead
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

API = "https://api.guildwars2.com/v2/commerce/prices"


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def collect(output):
    started = now()
    stats = {"requests": 0, "apiBodyBytes": 0, "retries": 0}
    last_start = 0

    def get(url):
        nonlocal last_start
        for attempt in range(4):
            time.sleep(max(0, last_start + 0.65 - time.monotonic()))
            last_start = time.monotonic()
            stats["requests"] += 1
            request = Request(url, headers={"Accept-Encoding": "gzip", "User-Agent": "GW2Guide-Prices/1.0 (+https://trade.guildwar.win/)"})
            try:
                with urlopen(request, timeout=20) as response:
                    body = response.read()
                    stats["apiBodyBytes"] += len(body)
                    if response.headers.get("Content-Encoding") == "gzip":
                        body = gzip.decompress(body)
                    return json.loads(body)
            except (URLError, TimeoutError, ConnectionError, IncompleteRead, EOFError,
                    gzip.BadGzipFile, zlib.error, UnicodeDecodeError, json.JSONDecodeError) as error:
                if isinstance(error, HTTPError) and error.code not in (408, 429, 500, 502, 503, 504):
                    raise
                if attempt == 3:
                    raise
                retry = error.headers.get("Retry-After", "") if isinstance(error, HTTPError) else ""
                if retry.isdecimal() and int(retry) > 120:
                    raise
                stats["retries"] += 1
                time.sleep(max(2 ** (attempt + 1), int(retry) if retry.isdecimal() else 0))

    ids = get(API)
    if not isinstance(ids, list) or len(ids) < 26000 or any(type(i) is not int or i <= 0 for i in ids) or len(set(ids)) != len(ids):
        raise ValueError("Invalid tradeable item index")
    quotes = {}
    ids.sort()
    for start in range(0, len(ids), 200):
        chunk = ids[start:start+200]
        rows = get(API + "?ids=" + ",".join(map(str, chunk)))
        if len(rows) != len(chunk) or {r["id"] for r in rows} != set(chunk):
            raise ValueError("Incomplete price batch")
        for row in rows:
            bid, ask = row["buys"], row["sells"]
            values = [bid["unit_price"], ask["unit_price"], bid["quantity"], ask["quantity"]]
            if any(type(n) is not int or not 0 <= n <= 2**53-1 for n in values):
                raise ValueError("Invalid quote")
            quotes[row["id"]] = values
    body = json.dumps(quotes, separators=(",", ":")).encode()
    meta = {"schema": 1, "started": started, "at": now(), "rows": len(quotes),
            "sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body)}
    output.mkdir(exist_ok=True)
    (output / "quotes.json").write_bytes(body)
    (output / "latest.json").write_text(json.dumps(meta, separators=(",", ":")), encoding="utf-8")
    # Pages requires a landing document.
    (output / "index.html").write_text('<!doctype html><meta charset=utf-8><title>Guild Wars 2 market prices</title><a href="latest.json">Latest price observation</a>')
    stats.update(meta, run=os.getenv("GITHUB_RUN_ID"), payloadGzipBytes=len(gzip.compress(body, compresslevel=6)),
                 publishedInputBytes=sum(p.stat().st_size for p in output.iterdir() if p.is_file()),
                 expectedBatches=math.ceil(len(ids)/200))
    Path("collection.json").write_text(json.dumps(stats), encoding="utf-8")
    print(json.dumps(stats), flush=True)


if __name__ == "__main__":
    collect(Path("public"))
