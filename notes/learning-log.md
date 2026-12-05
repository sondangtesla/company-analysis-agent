# Learning Log

## Fase 1: Fondasi & Data Pipeline (IDX), 2026-12-04

### Petunjuk belajar (urutan baca yang disarankan)

1. **`backend/pipeline/runner.py`**: pintu masuk seluruh pipeline. Baca `execute_run` → `process_ticker`. Polanya: harga diambil **sekali** untuk semua ticker + IHSG, lalu setiap ticker diproses dalam **transaksi sendiri**. Kalau satu ticker gagal, transaksinya di-rollback dan ticker lain tetap jalan (status run jadi `partial`).
2. **`backend/pipeline/prices.py`**:
   - `last_completed_session` memakai kalender `XIDX`. Bar hari ini baru dianggap ada setelah 15:50 WIB.
   - `fetch_start` adalah inti "catch-up": watermark = `max(trade_date)` per ticker. Run mana pun yang jalan berikutnya otomatis menutup celah data.
3. **`backend/pipeline/fetch_statements.py` + `silver_statements.py`**:
   - Bronze = data mentah apa adanya (append-only), dengan `payload_hash`.
   - Silver hanya ditulis ulang kalau hash berubah. Itulah sebabnya run kedua hanya butuh 4 detik.
4. **`backend/pipeline/gold_ratios.py`**:
   - `extract_inputs` memetakan label yfinance ke nama standar. Perhatikan label *direct method* IDX: `cash_flowsfromusedin_operating_activities_direct` (Finding F1.2).
   - `compute_period` berisi rumus dan flag. `risk_signal` adalah aturan D1.8.
5. **`backend/pipeline/gold_market.py`**: semua jendela dihitung dalam **sesi bursa**, bukan hari kalender (21/63/252). Drawdown dihitung dengan `np.maximum.accumulate` di dalam jendela.
6. **`backend/pipeline/gold_scores.py`**: skor metrik = interpolasi linear antara anchor "baik" (100) dan "buruk" (0). Fungsi `metric_score` bekerja untuk dua arah, misalnya DER (makin kecil makin baik) dan ROE (makin besar makin baik). Aspek tanpa data dibuang dan bobotnya dinormalisasi ulang.
7. **`backend/pipeline/change_detection.py`**: selalu membandingkan dengan **baseline terakhir**, bukan dengan kemarin. Run pertama hanya membuat baseline (D1.9).
8. **`backend/migrations/002_weak_fundamentals.sql`**: urutan `case when` di view adalah urutan prioritas D1.18. Mengubah urutan baris berarti mengubah aturan bisnis.
9. **Test**:
   - `tests/test_gold_*.py` adalah contoh *table-driven test* untuk tepi ambang (misalnya CR tepat 1,0 tidak memicu flag).
   - `tests/test_integration.py` menunjukkan cara me-*mock* yfinance (`monkeypatch` pada `prices._download` dan `fetch_statements.fetch_raw`).

### Titik rawan bug

- **Floating point di ambang**: 80/100 − 1 = −0,19999999999999996, sehingga `<= -0.20` gagal. Sudah diberi toleransi `_EPS` di `gold_market.py`. Pola yang sama bisa muncul di ambang lain.
- **Label yfinance berubah**: kalau Yahoo mengganti nama baris, rasio jadi `None` tanpa error. Satu-satunya jejaknya adalah `missing_required_item` di `silver.data_quality_issues`.
- **Kunci tanggal**: `silver.price_history.trade_date` bertipe `date`, sedangkan frame pandas memakai index objek `date`. Kalau tercampur dengan `Timestamp`, `reindex` benchmark menghasilkan NaN semua.
- **Lock satu run**: memakai `pg_advisory_xact_lock` + cek status `queued/running`. Kalau server mati di tengah run, run itu tertahan sampai startup berikutnya (`fail_stale_runs`).
- **`.env` dibaca dua cara**: lokal lewat `load_dotenv`, di Docker lewat `env_file`. Variabel yang ada di `.env` mengalahkan default di `docker-compose.yml`, contohnya `FASTAPI_BASE_URL`.

### Kelemahan (untuk dipelajari, tidak diperbaiki sekarang)

- **Ticker yang sudah HIGH sejak awal tidak pernah memicu event.** Contohnya EXCL dan JSMR: baseline pertama sudah HIGH, jadi tidak ada "perburukan". Mereka hanya muncul lewat `weak_fundamentals`.
- **Saham disuspensi terlihat "aman"**: WIKA mendapat skor risiko 100 karena harganya datar. Sinyal pasar tidak bisa membedakan stabil dari tidak diperdagangkan (Finding F1.5).
- **Skor tidak disesuaikan sektor**: margin tipis AMRT normal untuk ritel, tapi tetap dihukum. ROE UNVR 171% hanya dipotong di 100.
- **Skor harian memakai fundamental terbaru yang sama setiap hari.** Perubahan skor harian sebenarnya hanya digerakkan harga.
- **Background task in-process**: kalau container restart, run hilang dan ditandai gagal. Tidak ada antrean yang tahan restart.
- **Data-quality issue bisa terduplikasi**: setiap kali hash laporan berubah, semua issue periode lama ditulis ulang.
- **Satu transaksi per ticker cukup panjang**: termasuk panggilan yfinance untuk laporan keuangan. Koneksi Neon terbuka selama panggilan jaringan.
- **Kuartalan IDX tidak lengkap**: yfinance kadang melewatkan kuartal, misalnya TLKM tanpa 2025-06-30, sehingga muncul `partial_period` dan pertumbuhan YoY kuartalan bisa kosong.

### Tambahan kuant (2026-12-05)

**Petunjuk belajar**
- **Altman Z''** ada di `gold_ratios.altman_z`. Rumusnya memakai empat rasio terhadap total aset atau total liabilitas. Konstanta +3,25 adalah versi pasar berkembang (Altman 2005). Zona ditentukan di `altman_zone`. Pahami arti tiap komponen:
  - modal kerja = likuiditas,
  - laba ditahan = umur dan akumulasi laba,
  - EBIT = produktivitas aset,
  - ekuitas/liabilitas = bantalan sebelum bangkrut.
- **Beta** ada di `gold_market.compute_signals`. Rumusnya `cov(r_saham, r_IHSG) / var(r_IHSG)` dalam jendela bergulir 252 sesi. Beta 1,3 artinya kalau IHSG turun 1%, saham ini rata-rata turun 1,3%.
- **Sinyal relatif**: volatilitas relatif berupa rasio (normalnya > 1 karena indeks terdiversifikasi), sedangkan drawdown relatif berupa selisih (negatif = lebih dalam dari pasar).
- **`calc_version`**: begitu versi di `config.py` naik, runner menghitung ulang gold dari silver. Inilah gunanya lapisan medallion: tidak perlu memanggil API lagi.

**Kelemahan**
- Altman awalnya dikalibrasi untuk perusahaan non-keuangan di pasar lain. Zonanya belum pernah diuji ke kasus gagal bayar di IDX.
- Beta dihitung dengan regresi biasa tanpa penyesuaian (misalnya Blume) dan sensitif terhadap hari tanpa transaksi. Saham yang disuspensi (WIKA) mendapat beta 0.
- Flag baru otomatis membuka event untuk ticker lama. Setiap perubahan aturan berdampak ke antrean review analis.
