# Pipeline OHLCV (VPS)

Unggah isi folder ini ke repo GitHub publik, lalu ikuti langkah VPS (run.sh + cron).
CSV tetap di VPS (lihat .gitignore); yang dikirim ke GitHub: meta.json, summary.md, summary.json, futures.json, dan candles/ (4h, 540 candle, watchlist).

- Jumlah coin: variabel lingkungan MAX_COINS (bawaan 500), diurutkan dari volume 24 jam Binance spot.
- Sumber: Binance spot, cadangan OKX swap.
- Skor dan aturan "layak" belum di-backtest.
