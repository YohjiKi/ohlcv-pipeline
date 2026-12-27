"""Unduh OHLCV 1w, 1d & 4h (hanya candle yang sudah tutup). Tanpa API key, stdlib saja."""
import csv, json, os, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

COINS = "BTC ETH SOL XRP LINK SUI AVAX NEAR INJ RENDER TAO VIRTUAL ENA ONDO OP UNI ATOM PENGU".split()
MAX_COINS = int(os.environ.get("MAX_COINS", "500"))
STABLE = set("USDC FDUSD TUSD USDP DAI BUSD USDE USD1 PYUSD RLUSD XUSD BFUSD EUR EURI GBP TRY BRL AEUR PAXG WBTC WBETH BNSOL".split())
MS = {"1w": 604_800_000, "1d": 86_400_000, "4h": 14_400_000}
LIMIT = {"1w": 201, "1d": 1000, "4h": 600}  # candle terakhir belum tutup, dibuang
MIN_ROWS = {"1w": 1, "1d": 60, "4h": 60}  # coin baru boleh punya sejarah mingguan pendek
EXPORT_BARS = 540  # candle 4h yang dikirim ke GitHub (90 hari), watchlist saja

def get(url):
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "ohlcv-pipeline"})
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.load(r)
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))

def binance(coin, tf):  # spot, endpoint data publik
    d = get(f"https://data-api.binance.vision/api/v3/klines?symbol={coin}USDT&interval={tf}&limit={LIMIT[tf]}")
    return [[int(k[0]), *map(float, k[1:5]), float(k[7])] for k in d]

def okx(coin, tf):  # perpetual swap, maks 300 candle per permintaan
    bar = {"1w": "1Wutc", "1d": "1Dutc", "4h": "4H"}[tf]
    d = get(f"https://www.okx.com/api/v5/market/candles?instId={coin}-USDT-SWAP&bar={bar}&limit=300")["data"]
    return sorted([int(k[0]), *map(float, k[1:5]), float(k[7])] for k in d)

def closed(rows, tf, now_ms):
    return [r for r in rows if r[0] + MS[tf] <= now_ms]

def universe():
    """18 coin watchlist + pasangan USDT Binance spot dengan volume 24 jam terbesar."""
    try:
        t = get("https://data-api.binance.vision/api/v3/ticker/24hr")
    except Exception as e:
        print(f"daftar coin gagal diambil, pakai watchlist saja: {e}", file=sys.stderr)
        return list(COINS)
    t = sorted(t, key=lambda x: float(x["quoteVolume"]), reverse=True)
    info = get("https://data-api.binance.vision/api/v3/exchangeInfo?permissions=SPOT")
    live = {s["symbol"] for s in info["symbols"] if s["status"] == "TRADING"}
    out = list(COINS)
    for x in t:
        s = x["symbol"]
        base = s[:-4]
        if (s.endswith("USDT") and base.isascii() and base.isalnum() and base not in STABLE
                and s in live and float(x["quoteVolume"]) >= 1_000_000 and base not in out):
            out.append(base)
    return out[:max(MAX_COINS, len(COINS))]

def one(job):
    coin, tf, now = job
    for name, fn in (("binance_spot", binance), ("okx_swap", okx)):
        try:
            rows = closed(fn(coin, tf), tf, now)
            if len(rows) < MIN_ROWS[tf] or rows[-1][0] + 2 * MS[tf] < now:
                raise ValueError("data kurang atau basi")
            break
        except Exception as e:
            print(f"{coin} {tf} {name}: {e}", file=sys.stderr)
    else:
        return coin, tf, None
    with open(f"data/{tf}/{coin}.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow("time open high low close volume_usd".split())
        w.writerows(rows)
    return coin, tf, name

def export_candles(failed):
    """Salin candle 4h watchlist ke data/candles/ agar ikut di-push (untuk chart)."""
    os.makedirs("data/candles", exist_ok=True)
    for coin in COINS:
        out = f"data/candles/{coin}.csv"
        if f"{coin}:4h" in failed:  # jangan biarkan file basi
            if os.path.exists(out):
                os.remove(out)
            continue
        with open(f"data/4h/{coin}.csv") as f:
            lines = f.read().splitlines()
        with open(out, "w") as f:
            f.write("\n".join(lines[:1] + lines[1:][-EXPORT_BARS:]) + "\n")

def main():
    now = int(time.time() * 1000)
    coins = universe()
    meta = {"updated_ms": now, "coins": coins, "sources": {}, "failed": []}
    for tf in MS:
        os.makedirs(f"data/{tf}", exist_ok=True)
    jobs = [(c, tf, now) for tf in MS for c in coins]
    with ThreadPoolExecutor(max_workers=6) as pool:
        for coin, tf, src in pool.map(one, jobs):
            if src:
                meta["sources"][f"{coin}:{tf}"] = src
            else:
                meta["failed"].append(f"{coin}:{tf}")
    export_candles(meta["failed"])
    with open("data/meta.json", "w") as f:
        json.dump(meta, f, indent=1)
    if len(meta["failed"]) > len(coins):  # lebih dari separuh gagal
        sys.exit("Terlalu banyak unduhan gagal")

if __name__ == "__main__":
    main()
