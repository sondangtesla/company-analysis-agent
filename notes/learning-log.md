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

## Fase 2: Review Backend + Workflow n8n Pertama, 2026-12-05

### Petunjuk belajar (urutan baca yang disarankan)

1. **`backend/schemas.py`**: semua output AI divalidasi di sini sebelum disimpan.
   - `StrictModel` memakai `extra="forbid"`, jadi field asing dari LLM langsung ditolak (422).
   - Baca `AssessmentOut`: validator-nya menegakkan aturan bisnis. Enum dibedakan per `review_type`, dan `conditions` wajib hanya untuk `*_WITH_CONDITIONS`.
2. **`backend/reviews.py`**: alur batch dari awal sampai akhir.
   - `create_batch` memakai advisory lock dan memberi 409 untuk ticker yang sedang direview.
   - `dispatch` memanggil webhook n8n. Kalau gagal, batch tetap `queued` dan pesan errornya disimpan.
   - Setelah itu `store_*` per modul, `_complete_batch_if_done`, lalu `record_decisions`. Status hanya boleh maju, tidak pernah mundur.
3. **`backend/news.py`**: event study.
   - `locate_event` menerapkan aturan *after close*: berita yang terbit setelah bursa tutup dihitung ke sesi berikutnya.
   - Abnormal return = R − β·R_IHSG, dengan β diambil dari hari sebelum berita, supaya tidak memakai informasi dari masa depan.
4. **`backend/insights.py`**: embedding dan pencarian cosine di pgvector. `search_past` hanya mencari review yang lebih lama, supaya agen tidak "melihat masa depan".
5. **`backend/mcp_server.py` + `security.py`**: server MCP dipasang di dalam FastAPI.
   - `SecretRequiredASGI` membungkus endpoint `/mcp` dengan pengecekan secret.
   - `hmac.compare_digest` dipakai supaya perbandingan secret tidak bocor lewat waktu eksekusi (*timing attack*).
6. **`backend/relationship.py`**: assessment dan event `relationship_concern` ditulis dalam **satu transaksi**. Assessment tidak mungkin tersimpan tanpa event-nya.
7. **Workflow n8n**:
   - WF-B adalah pola *polling loop*: Wait → GET → Switch → kembali ke Wait, dengan batas waktu.
   - WF-A adalah pola *batch request*: Aggregate → satu POST → Split Out → tulis balik per baris.

### Titik rawan bug

- **Google Sheets Trigger mengubah 0 menjadi kosong** (`cell || ''` di kode n8n). Ditemukan saat tes: `incident_count = 0` ditolak. Karena itu trigger sekarang hanya dipakai sebagai sinyal, dan datanya dibaca ulang lewat *Get Row(s)*. Pelajaran umum: periksa bagaimana node mengubah tipe data. Nilai *falsy* (0, false, "") sering hilang di JavaScript.
- **Mapping Write back bisa ter-reset** setiap kali sheet atau tab diganti di node Google Sheets.
- **Baris sheet bergeser kolom** (BBCA tertulis mulai di kolom yang salah): API menolaknya dengan pesan yang jelas, jadi validasi per baris membantu di sini.
- **Secret beda jendela PowerShell**: `$h` hanya berlaku di jendela tempat ia dibuat, sehingga request di jendela lain mendapat 401. Cheatsheet sekarang membaca secret langsung dari `.env`.
- **Lifespan FastAPI vs pool test**: `owns_pool` mencegah test menutup pool milik orang lain, atau tanpa sengaja beralih ke database utama.
- **Teks query embedding** harus berbentuk sama dengan teks yang disimpan (`insight_text`). Kalau tidak, nilai similarity-nya rendah dan test-nya gagal.

### Kelemahan (untuk dipelajari, tidak diperbaiki sekarang)

- **Edit baris yang sudah diproses tidak terkirim otomatis**: harus dikosongkan dulu lalu dijalankan dengan Manual run. Lebih aman untuk assessment, tapi update watchlist butuh langkah manual.
- **Polling setiap menit** mengunduh revisi sheet lewat Drive API. Untuk sheet besar ini boros; webhook (Apps Script) akan lebih efisien.
- **Token Google kedaluwarsa sekitar 7 hari** selama consent screen masih *Testing*.
- **Abnormal return memakai beta 1 tahun** dari model pasar sederhana, tanpa uji signifikansi. Satu berita bisa terlihat "berdampak" padahal itu hanya noise harian.
- **Toleransi 1% untuk cek angka L3** bersifat arbitrer. Pembulatan laporan dalam miliar atau triliun bisa lolos, atau malah gagal, di tepi batas.
- **Dispatch ke n8n bersifat sekali kirim**: kalau n8n mati, batch tertahan di `queued` sampai dikirim ulang manual lewat `/dispatch`.

## Fase 3: Workflow Review (WF-C, C1–C3) dan Prompt Agen, 2026-12-05 s.d. 2026-12-07

### Petunjuk belajar (urutan baca yang disarankan)

1. **`n8n/prompts/`**: baca prompt sintesis dulu. Perhatikan bahwa outputnya harus berupa JSON yang lolos validasi `AssessmentOut` di backend. Prompt dan skema adalah satu kontrak.
2. **`c1_web_research.json`**: pola *validate–retry*.
   - Agen menulis JSON, lalu backend memvalidasi.
   - Kalau ditolak (422), pesan error dikirim balik ke agen, maksimal 3 kali.
   - Kalau tetap gagal, item ditandai failed lewat endpoint failure.
3. **`c2_document_analysis.json`**: alurnya Drive (PDF terbaru), lalu notebook Gemini, lalu analisis Gemini, lalu POST.
   - Notebook dibuat sebelum analisis, supaya link-nya ikut tersimpan.
   - Hasil analisis ditambahkan ke notebook setelah backend menerima datanya.
4. **`c3_synthesis.json`**: agen memakai tool MCP (`get_review_context`, `get_module_results`, dan lainnya). Agen tidak dikirimi semua data. Ia mengambil sendiri lewat tool, dan secret dicek di `/mcp`.
5. **`wf_c_review.json`**: orkestrasi.
   - Loop per item, dengan sub-workflow C1, C2, dan C3.
   - Setelah semua item selesai: digest, lalu form Gmail *send-and-wait*, lalu POST decisions.
   - Workflow berhenti menunggu di node Gmail sampai form diisi, maksimal 7 hari.
6. **`backend/digest.py`**: HTML digest per kartu ticker. Hanya memakai tag polos, karena n8n menghapus `style` dan `class`.

### Titik rawan bug

- **Slot Header Auth terisi otomatis saat import.** n8n memasang credential Header Auth pertama yang ditemukan. Akibatnya webhook WF-C memakai credential Tavily dan semua dispatch kena 403. Setiap selesai import, cek credential di semua node.
- **Mapping input Execute Workflow hilang** saat sub-workflow dipilih dari daftar. C3 menerima `review_id: null`, POST ke `/items/null/...` kena 404, gagalnya pun tidak bisa dilaporkan, dan batch macet di `running` tanpa error. Pelajaran: kegagalan yang "diam" lebih berbahaya daripada yang merah.
- **Workflow "success" belum tentu hasilnya benar.** Status hijau di n8n hanya berarti tidak ada node yang error. Cek hasilnya di data (status batch dan item).
- **Retry from failed node memakai data lama.** Setelah `.env` diperbaiki, retry tetap membawa alamat email yang lama.
- **Model tidak tersedia memberi 503, bukan 404** (`gemini-3.8-flash`). Retry tidak membantu kalau sumber masalahnya model. Tes langsung dengan permintaan sederhana ("halo").
- **Tavily: nama header adalah `Authorization`** dan nilainya `Bearer tvly-...`. Nama credential tidak sama dengan nama header.
- **PowerShell 5.1:** `Invoke-RestMethod` membaca array JSON sebagai satu objek. Pakai `| ForEach-Object { $_ }` sebelum `Where-Object`.
- **Webhook produksi menjalankan versi yang di-publish.** Save saja tidak cukup.

### Kelemahan (untuk dipelajari, tidak diperbaiki sekarang)

- **Token OpenAI untuk agen C1/C3 tidak tercatat**, karena node AI Agent tidak mengeluarkan jumlah token. Biaya hanya terlihat di dashboard OpenAI.
- **Link form dan laporan memakai localhost**, jadi hanya bisa dibuka dari laptop yang menjalankan Docker.
- **Jalur retry 422 belum pernah teruji di kondisi nyata**: semua run lolos di percobaan pertama.
- **Tidak ada polling status sumber notebook**: notebook bisa saja belum selesai memproses PDF saat link-nya dibuka.
- **Nama model bisa diarahkan diam-diam oleh penyedia**: Google melaporkan versi 3.6 walaupun yang diminta 3.5. Hasil bisa berubah tanpa ada perubahan di workflow.
- **Batch bisa macet di `running`** kalau sub-workflow gagal sebelum tahu `review_id`-nya. Batch itu baru ditutup oleh timeout D3.8 (`REVIEW_TIMEOUT_MINUTES`), jadi analis menunggu lama tanpa tahu penyebabnya.

## Fase 4: Dashboard, 2026-12-07 s.d. 2026-12-08

### Petunjuk belajar (urutan baca yang disarankan)

1. **`frontend/src/lib/api.ts` dan `api-types.ts`**: dashboard tidak menulis tipe sendiri. Tipe di-generate dari OpenAPI FastAPI (`npm run gen:api`). Kalau model Pydantic berubah, generate ulang, lalu `tsc` langsung menunjukkan bagian yang rusak.
2. **`frontend/src/app/` lalu `components/`**: satu folder per halaman. Halaman memuat data, komponen hanya menampilkan. Mulai dari `batches/batch-view.tsx`: polling 10 detik, tombol batal dengan konfirmasi, dan link ke halaman keputusan.
3. **`backend/digest.py`**: email HTML dibuat dengan tabel dan style inline, karena klien email (Gmail) tidak membaca CSS modern. Bandingkan dengan dashboard yang memakai Tailwind.
4. **`backend/reviews.py`**, tiga fungsi baru:
   - `cancel_batch`: menghentikan eksekusi n8n lewat API publiknya, lalu menandai batch.
   - `store_failure`: kegagalan L3 tidak menggagalkan item.
   - `reuse_document_analysis`: memakai ulang hasil L3 berdasarkan md5 file.
5. **`docs/n8n-guide-phase4.md` §9–§11**: cara memasang perubahan yang sama di n8n. Bandingkan setiap bagian dengan draft JSON-nya.
6. **`docs/llm-usage-and-cost.md`**: dari mana biaya per review berasal, dan mana yang terukur atau hanya perkiraan.

### Titik rawan bug

- **Kode error dari Gemini punya arti berbeda-beda:**
  - **429**: kuota habis atau permintaan terlalu besar untuk batas token per menit.
  - **403**: API key ditolak (project belum mengaktifkan API, atau key dibatasi).
  - **404**: model tidak tersedia.
  - **400**: permintaan tidak valid, misalnya PDF terlalu besar.

  Hanya 429 dan 503 yang layak di-retry. n8n membuang detail error dari Gemini, jadi nama kuota yang habis tidak terlihat.
- **Satu laporan tahunan sekitar 245 ribu token.** Permintaan sebesar itu bisa melewati batas token per menit paket gratis walaupun kuota hariannya masih ada. Tes dengan pesan pendek tidak membuktikan PDF-nya akan lolos.
- **Kuota dihitung per project Google Cloud, bukan per API key.** Membandingkan hasil dua key dari project berbeda tidak menjawab apa-apa.
- **Node HTTP baru di n8n defaultnya GET.** Node yang dibuat dengan copy-paste mewarisi pengaturan node asalnya. Selalu cek method setelah membuat node.
- **Dropdown model di n8n menampilkan semua model**, termasuk yang tidak bisa dipakai akunmu. Model yang muncul di daftar belum tentu bisa dipanggil.
- **Template literal di JavaScript menelan backslash:** `\(` di dalam backtick menjadi `(`. Untuk regex di dalam template, pakai `String.raw`.
- **Keputusan "Akhiri kemitraan" bersifat final:** ticker berstatus `terminated` tidak bisa di-review lagi (422). Hati-hati memilihnya saat tes.
- **Status yang kubaca bisa sudah basi.** Cek ulang status batch tepat sebelum menyimpulkan sesuatu belum selesai.

### Kelemahan (untuk dipelajari, tidak diperbaiki sekarang)

- **Tanpa login:** halaman keputusan menyimpan `decided_by` = `DIGEST_RECIPIENT`. Siapa pun yang membuka link itu di mesin yang sama bisa memutuskan.
- **Pemakaian ulang hasil L3 tidak memandang model.** Hasil dari model yang lebih lemah (Flash-Lite) akan dipakai ulang oleh model yang lebih kuat, kecuali md5-nya dibersihkan manual (D4.25).
- **Pesan flag diterjemahkan dengan mencocokkan kalimat bahasa Inggris.** Kalau kalimat di pipeline diubah, terjemahannya diam-diam kembali ke bahasa Inggris.
- **Biaya OpenAI masih perkiraan** (D3.32), dan harga di `.env` belum dicocokkan dengan harga resmi.
- **PDF besar (> 20 MB) ditolak Gemini.** Belum ada pemilihan halaman (ada di backlog).
- **Email dan dashboard hanya bisa dibuka di localhost** (D4.11).

## Fase 5: Hardening & demo, 2026-12-08 s.d. 2026-12-14

### Petunjuk belajar (urutan baca yang disarankan)

1. `backend/page_selection.py`: mulai dari `route_for`, lalu `read_outline`, lalu `select_pages`.
2. `backend/tests/test_page_selection.py`: tiap aturan punya contoh kasusnya.
3. `docs/evaluation.md`: apa yang sudah terbukti dan apa batasnya.

### Titik rawan bug

- **Membaca struktur PDF dengan regex rapuh.** Judul catatan yang tidak terbaca membuat daftar terpotong; karena itu ada alasan `notes_truncated`.
- **"Tidak ditemukan" di checklist bukan berarti tidak ada di laporan.** Artinya tidak ada di halaman yang dikirim.
- **Pemakaian ulang hasil bergantung pada checksum berkas.** Ganti berkas di Drive berarti Gemini dipanggil lagi.
- **Satu pengecekan kecil bisa menggugurkan seluruh laporan.** Laporan XLSMART ditolak karena judul arus kas terpotong tata letak dua kolom. Pelajaran: jangan gagal tertutup pada tebakan format; beri jalur cadangan berlapis (aturan, lalu pencarian judul oleh Python, lalu model menunjuk bab dan Python memverifikasi) dan catat jalur mana yang dipakai (`page_selection.method`).

### Kelemahan (untuk dipelajari, tidak diperbaiki sekarang)

- **Sitasi halaman tidak diverifikasi mesin.**
- **Jalur approval tidak pernah berhasil sekali pun dari ujung ke ujung,** jadi dimatikan. Fitur yang bergantung pada layanan luar perlu diuji lebih awal.
- **Konsistensi 9 dari 9 hanya pada tiga perusahaan berisiko tinggi,** jadi tidak membuktikan ketepatan.

