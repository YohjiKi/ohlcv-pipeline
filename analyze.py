"""Baca data/*.csv, tulis data/summary.md dan data/summary.json."""
import csv, datetime as dt, json, os

from fetch import COINS, MS

TOP = 30  # baris di summary.md; semua coin ada di summary.json

def load(tf, coin):
    with open(f"data/{tf}/{coin}.csv") as f:
        return [{k: float(v) for k, v in r.items()} for r in csv.DictReader(f)]

def ema(x, n):
    k = 2 / (n + 1)
    out = [sum(x[:n]) / n]
    for v in x[n:]:
        out.append(v * k + out[-1] * (1 - k))
    return out

def rsi(c, n=14):
    d = [b - a for a, b in zip(c, c[1:])]
    g = sum(max(v, 0) for v in d[:n]) / n
    l = sum(max(-v, 0) for v in d[:n]) / n
    for v in d[n:]:
        g = (g * (n - 1) + max(v, 0)) / n
        l = (l * (n - 1) + max(-v, 0)) / n
    return 100.0 if l == 0 else 100 - 100 / (1 + g / l)

def macd_hist(c):
    a, b = ema(c, 12)[14:], ema(c, 26)
    m = [x - y for x, y in zip(a, b)]
    s = ema(m, 9)
    return m[-1] - s[-1], m[-2] - s[-2]

def atr(rows, n=14):
    tr = [max(r["high"] - r["low"], abs(r["high"] - p["close"]), abs(r["low"] - p["close"]))
          for p, r in zip(rows, rows[1:])]
    a = sum(tr[:n]) / n
    for v in tr[n:]:
        a = (a * (n - 1) + v) / n
    return a

def leg(rows):
    """Tentukan leg naik yang valid untuk pullback, dari rentang 200 bar."""
    w = rows[-200:]
    ih = max(range(len(w)), key=lambda i: w[i]["high"])
    il = min(range(len(w)), key=lambda i: w[i]["low"])
    if il < ih:  # low lebih dulu: leg naik L200 -> H200
        return "NAIK", w[il]["low"], w[ih]["high"]
    # high lebih dulu: tren turun. Ukur pullback dari rally SETELAH low
    return "TURUN", w[il]["low"], max(r["high"] for r in w[il:])

def weekly(coin, meta_failed):
    """Tren besar dari 1W. Hanya informasi, tidak mengubah skor."""
    if f"{coin}:1w" in meta_failed or not os.path.exists(f"data/1w/{coin}.csv"):
        return {"trend": "N/A", "rsi": None, "weeks": 0}
    c = [r["close"] for r in load("1w", coin)]
    r = round(rsi(c), 1) if len(c) > 15 else None
    if len(c) < 50:
        return {"trend": "DATA PENDEK", "rsi": r, "weeks": len(c)}
    e20, e50 = ema(c, 20)[-1], ema(c, 50)[-1]
    t = "NAIK" if c[-1] > e20 > e50 else "TURUN" if c[-1] < e20 < e50 else "CAMPUR"
    return {"trend": t, "rsi": r, "weeks": len(c)}

def analyze(coin, btc_ret30):
    d, h = load("1d", coin), load("4h", coin)
    c, c4 = [r["close"] for r in d], [r["close"] for r in h]
    price = c4[-1]
    trend, lo, hi = leg(d)
    rng = hi - lo
    gp_low, gp_high = hi - 0.786 * rng, hi - 0.618 * rng
    a = atr(d)
    stop = gp_low - a
    target = hi - 0.382 * rng  # konservatif (sama dengan T2 briefing lama)
    rr = (target - price) / (price - stop) if price >= gp_low and target > price else 0.0
    zone = "IN ZONE" if gp_low <= price <= gp_high else (
        "DI ATAS" if price > gp_high else "DI BAWAH")
    dist = 0.0 if zone == "IN ZONE" else (
        (price / gp_high - 1) if price > gp_high else (price / gp_low - 1)) * 100
    hist, prev = macd_hist(c4)
    vol = [r["volume_usd"] for r in d]
    vr = vol[-1] / (sum(vol[-21:-1]) / 20)
    checks = {
        "zona": zone == "IN ZONE",
        "rsi_1d<55": rsi(c) < 55,
        "4h>ema20": price > ema(c4, 20)[-1],
        "macd_4h_naik": hist > prev,
        "volume>1x": vr > 1,
        "kuat_vs_btc": (c[-1] / c[-31] - 1) * 100 > btc_ret30,
        "rr>=2": rr >= 2,
    }
    return {
        "coin": coin, "price": price, "trend": trend, "zone": zone, "dist_pct": round(dist, 1),
        "gp_low": gp_low, "gp_high": gp_high, "stop": stop, "target": target, "rr": round(rr, 1),
        "rsi_1d": round(rsi(c), 1), "rsi_4h": round(rsi(c4), 1), "atr_pct": round(a / price * 100, 1),
        "vol_ratio": round(vr, 2), "rs_btc_30d": round((c[-1] / c[-31] - 1) * 100 - btc_ret30, 1),
        "score": sum(checks.values()), "checks": checks,
        "layak": all(checks[k] for k in ("zona", "rsi_1d<55", "rr>=2", "4h>ema20")),
        "last_4h_close_ms": int(h[-1]["time"]) + MS["4h"],
    }

def fmt(v):
    return f"{v:,.0f}" if v >= 1000 else f"{v:.4g}"

def main():
    meta = json.load(open("data/meta.json"))
    btc = [r["close"] for r in load("1d", "BTC")]
    btc_ret30 = (btc[-1] / btc[-31] - 1) * 100
    rows, skipped = [], []
    for coin in meta.get("coins", COINS):
        # jangan pakai file lama untuk koin yang gagal diunduh
        if any(f in meta["failed"] for f in (coin + ":1d", coin + ":4h")):
            skipped.append(coin)
            continue
        try:
            row = analyze(coin, btc_ret30)
            row["w1"] = weekly(coin, meta["failed"])
            rows.append(row)
        except Exception as e:
            skipped.append(f"{coin} ({e})")
    rows.sort(key=lambda r: (not r["layak"], -r["score"], abs(r["dist_pct"])))
    stamp = dt.datetime.fromtimestamp(meta["updated_ms"] / 1000, dt.timezone(dt.timedelta(hours=7)))
    out = [f"# Ringkasan OHLCV — diperbarui {stamp:%Y-%m-%d %H:%M} WIB",
           f"updated_ms: {meta['updated_ms']}",
           f"Setup layak: {', '.join(r['coin'] for r in rows if r['layak']) or 'tidak ada'}",
           f"Dianalisis: {len(rows)} coin | Dilewati: {len(skipped)} (rincian di summary.json)",
           f"Watchlist dilewati: {', '.join(c for c in COINS if any(s.split()[0] == c for s in skipped)) or '-'}", "",
           "| Coin | Harga | Leg | Zona (jarak) | Entry | SL | Target | R/R | RSI 1D/4H | Vol | RS BTC 30h | Skor | Layak | Tren 1W | RSI 1W | Minggu |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    shown = [r for i, r in enumerate(rows) if i < TOP or r['layak'] or r['coin'] in COINS]
    for r in shown:
        out.append(f"| {r['coin']} | {fmt(r['price'])} | {r['trend']} | {r['zone']} ({r['dist_pct']:+}%) | "
                   f"{fmt(r['gp_low'])}–{fmt(r['gp_high'])} | {fmt(r['stop'])} | {fmt(r['target'])} | {r['rr']} | "
                   f"{r['rsi_1d']}/{r['rsi_4h']} | {r['vol_ratio']}x | {r['rs_btc_30d']:+}% | {r['score']}/7 | "
                   f"{'YA' if r['layak'] else '-'} | {r['w1']['trend']} | {r['w1']['rsi'] or '-'} | {r['w1']['weeks']} |")
    open("data/summary.md", "w").write("\n".join(out) + "\n")
    json.dump({"updated_ms": meta["updated_ms"], "skipped": skipped, "coins": rows},
              open("data/summary.json", "w"), indent=1)

if __name__ == "__main__":
    main()
