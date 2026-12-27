"""Tambahkan data Binance USDT-M Futures ke data/summary.md. Jalankan setelah analyze.py."""
import json, os, sys, time, urllib.request

from fetch import COINS, get

API = "https://fapi.binance.com"
TOP = 30

def symbol_for(coin, listed):
    for s in (f"{coin}USDT", f"1000{coin}USDT"):
        if s in listed:
            return s

def one(sym, funding):
    q = f"symbol={sym}&period=1d&limit=8"
    oi = get(f"{API}/futures/data/openInterestHist?{q}")
    ls = get(f"{API}/futures/data/globalLongShortAccountRatio?{q}")
    tk = get(f"{API}/futures/data/takerlongshortRatio?{q}")[-7:]
    k = get(f"{API}/fapi/v1/klines?symbol={sym}&interval=1d&limit=8")
    # OI dihitung dalam jumlah koin, supaya tidak ikut naik hanya karena harga naik
    oi_chg = (float(oi[-1]["sumOpenInterest"]) / float(oi[0]["sumOpenInterest"]) - 1) * 100
    px_chg = (float(k[-1][4]) / float(k[0][4]) - 1) * 100
    buy = sum(float(x["buyVol"]) for x in tk)
    sell = sum(float(x["sellVol"]) for x in tk)
    return {"funding_pct": float(funding) * 100, "oi_7d_pct": oi_chg, "price_7d_pct": px_chg,
            "ls_ratio": float(ls[-1]["longShortRatio"]), "taker_buy_sell_7d": buy / sell}

def notes(d):
    n = []
    if d["funding_pct"] > 0.05: n.append("long overheat")
    if d["funding_pct"] < -0.03: n.append("short padat")
    if d["ls_ratio"] > 2.5: n.append("akun long padat")
    if d["oi_7d_pct"] > 5:
        n.append("posisi baru, harga naik" if d["price_7d_pct"] > 0 else "posisi baru, harga turun")
    elif d["oi_7d_pct"] < -5:
        n.append("posisi ditutup, harga naik" if d["price_7d_pct"] > 0 else "posisi ditutup, harga turun")
    if d["taker_buy_sell_7d"] > 1.05: n.append("pembeli agresif")
    if d["taker_buy_sell_7d"] < 0.95: n.append("penjual agresif")
    return ", ".join(n) or "netral"

def save_csv(path, head, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(head + "\n" + "".join(",".join(map(str, r)) + "\n" for r in rows))

def export_chart_data(pick, listed):
    """Candle 4h futures (90 hari) + riwayat funding untuk coin terpilih, dipakai membuat grafik."""
    keep = set()
    for coin in pick:
        sym = symbol_for(coin, listed)
        if not sym:
            continue
        div = 1000 if sym.startswith("1000") else 1  # samakan dengan harga spot
        try:
            k = get(f"{API}/fapi/v1/klines?symbol={sym}&interval=4h&limit=541")
            fr = get(f"{API}/fapi/v1/fundingRate?symbol={sym}&limit=90")
        except Exception as e:
            print(f"chart {coin}: {e}", file=sys.stderr)
            continue
        now = time.time() * 1000
        save_csv(f"data/futures_4h/{coin}.csv", "time,open,high,low,close,volume_usd",
                 [[x[0], *(float(v) / div for v in x[1:5]), float(x[7])] for x in k if x[6] < now])
        save_csv(f"data/funding/{coin}.csv", "time,funding_pct",
                 [[x["fundingTime"], round(float(x["fundingRate"]) * 100, 6)] for x in fr])
        keep.add(f"{coin}.csv")
        time.sleep(0.3)
    for d in ("data/futures_4h", "data/funding"):  # buang coin yang sudah tidak terpilih
        for name in os.listdir(d) if os.path.isdir(d) else []:
            if name not in keep:
                os.remove(f"{d}/{name}")

def main():
    rows = json.load(open("data/summary.json"))["coins"]
    pick = [r["coin"] for i, r in enumerate(rows) if i < TOP or r["layak"] or r["coin"] in COINS]
    out = ["", "## Derivatif (Binance USDT-M Futures)", ""]
    result = {}
    try:
        prem = {x["symbol"]: x["lastFundingRate"] for x in get(f"{API}/fapi/v1/premiumIndex")}
    except Exception as e:
        out.append(f"TIDAK TERSEDIA: {e}")
        prem = None
    if prem is not None:
        out += ["| Coin | Funding | OI 7h | Harga 7h | L/S | Taker B/S 7h | Catatan |", "|---|---|---|---|---|---|---|"]
        failed = []
        for coin in pick:
            sym = symbol_for(coin, prem)
            if not sym:
                continue
            try:
                d = one(sym, prem[sym])
            except Exception as e:
                print(f"{coin}: {e}", file=sys.stderr)
                failed.append(coin)
                continue
            result[coin] = d
            out.append(f"| {coin} | {d['funding_pct']:+.4f}% | {d['oi_7d_pct']:+.1f}% | {d['price_7d_pct']:+.1f}% | "
                       f"{d['ls_ratio']:.2f} | {d['taker_buy_sell_7d']:.2f} | {notes(d)} |")
            time.sleep(0.3)  # jaga batas permintaan /futures/data
        out += ["", f"Gagal diambil: {', '.join(failed) or '-'}"]
    with open("data/summary.md", "a") as f:
        f.write("\n".join(out) + "\n")
    with open("data/futures.json", "w") as f:
        json.dump({"updated_ms": int(time.time() * 1000), "coins": result}, f, indent=1)
    if prem is not None:
        export_chart_data(pick, prem)

if __name__ == "__main__":
    main()
