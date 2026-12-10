# K6 Performance, Stress & WAF Audit Suite

Suite pengujian kinerja (*load & stress testing*) dan audit keamanan *Web Application Firewall* (WAF) berbasis **Grafana k6**, **PowerShell TUI**, dan **Python**. Dirancang untuk mengukur metrik *Non-Functional Requirements* (NFR) seperti **Throughput (RPS)** dan **Latency (p95/p99)**, menguji ketahanan *rate-limiting*, serta memverifikasi isolasi IP server *origin*.

---

## Struktur File & Penjelasan Fungsi Kode

```text
k6-performance-waf-audit/
├── README.md                     # Dokumentasi utama yang tampil di halaman GitHub
├── .gitignore                    # Mengabaikan file cache/log sementara
├── start-tui.bat                 # Launcher sekali klik untuk Windows
├── tui-launcher.ps1              # Antarmuka menu interaktif (TUI) PowerShell
├── waf-audit.js                  # Skrip utama pengujian beban & audit WAF (k6)
├── generate_waf_dashboard.py     # Generator laporan dashboard HTML dari hasil JSON k6
└── reports/
    └── waf-dashboard-report.html # Contoh output grafik laporan web dashboard k6
```

### 1. `start-tui.bat` (Windows Entry Point)
File batch ringan sebagai pintu masuk sekali klik (*double-click*) di Windows agar pengguna tidak perlu membuka terminal secara manual atau mengatur *Execution Policy* PowerShell secara global.
* **`powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tui-launcher.ps1"`**: Menjalankan skrip PowerShell utama dengan melewati pembatasan kebijakan eksekusi skrip sementara, serta menggunakan `%~dp0` agar direktori kerja selalu mengarah ke folder lokasi file ini berada.

---

### 2. `tui-launcher.ps1` (Interactive Terminal User Interface)
Orkestrator utama berbasis PowerShell yang menyediakan navigasi menu interaktif di terminal, mengatur *environment variables*, mengeksekusi perintah `k6`, dan otomatis membuka laporan HTML setelah pengujian selesai.

* **`$menuItems` & `$stressProfiles`**: Struktur array objek yang menyimpan daftar skenario pengujian (White-Box Local API, Black-Box NFR 100 VU, Brutal 800 VU, WAF Rate-Limit Audit, Origin Isolation Check) beserta 8 profil intensitas beban (`smoke` hingga `cari_limit`).
* **`Show-TuiMenu`**: Merender antarmuka menu interaktif di terminal menggunakan karakter *box-drawing*, mendukung navigasi tombol panah (`↑`/`↓`), menyorot opsi aktif, serta membungkus teks deskripsi skenario secara otomatis agar pas di kotak terminal.
* **`Select-StressProfile`**: Menampilkan sub-menu pemilihan tingkat intensitas beban khusus untuk pengujian *WAF Rate-Limit Audit* (mendukung navigasi panah maupun pintasan angka `1`–`8`).
* **`Invoke-SelectedOption`**: Mengeksekusi skenario yang dipilih pengguna:
  * Menyalakan server lokal FastAPI via `uvicorn` (pada mode White-Box) dan menghentikannya kembali setelah tes selesai.
  * Mengaktifkan *live web dashboard* k6 (`K6_WEB_DASHBOARD=true`) dan mengekspor hasil ringkasan ke file JSON (`--summary-export`).
  * Memanggil skrip Python generator dashboard (`generate_waf_dashboard.py` / `generate_universal_dashboard.py`) dan membuka file `.html` hasilnya langsung di browser.

---

### 3. `waf-audit.js` (Core k6 Load & WAF Audit Engine)
Skrip pengujian inti yang dijalankan oleh **k6** untuk mensimulasikan trafik pengguna, mendeteksi pemblokiran WAF/CDN, serta mengecek kebocoran IP asli (*origin*).

* **Konfigurasi Status & Custom Metrics**:
  * `http.setResponseCallback(...)`: Menginstruksikan k6 agar menganggap kode `200–399` serta blokir WAF (`403`, `429`) sebagai respons jaringan yang valid diterima, sehingga metrik bawaan `http_req_failed` murni menghitung kegagalan server (`5xx`) dan *timeout* koneksi (`status 0`).
  * Metrik kustom (`waf_blocked_403`, `waf_blocked_429`, `waf_challenge_detected`, `waf_requests_passed`, `origin_server_error_5xx`, `client_timeout_or_conn_err`, `waf_time_to_first_block`, `waf_block_rate`, `origin_leak_detected`): Memisahkan setiap jenis perilaku server dan WAF secara granular.
* **`PROFILES` & `options`**: Mendefinisikan 8 profil beban menggunakan dua strategi *executor* k6:
  * `ramping-arrival-rate`: Mengontrol laju *request per detik* (RPS) secara langsung (profil `smoke`, `load`, `stress`, `spike`).
  * `ramping-vus`: Meningkatkan jumlah *Virtual Users* (VU) secara paralel dari 600 hingga 5.000 VU untuk mencari titik jenuh server (profil `brutal`, `atom`, `nuklir`, `cari_limit`).
* **`humanHeaders()`**: Membentuk *HTTP request headers* menyerupai browser asli (rotasi acak `User-Agent` desktop/mobile, `Accept-Language`, dan header `Sec-Fetch-*`) agar pengujian deteksi bot berjalan realistis.
* **`classifyResponse(res)`**: Mengklasifikasikan setiap respons HTTP ke dalam lima kategori: `timeout` (status 0), `server_error` (HTTP 5xx), `blocked` (HTTP 403/429), `challenged` (mendeteksi sinyal halaman *JS Challenge* / *Captcha* / *Turnstile* pada *response body*), dan `passed` (HTTP 200–399).
* **`profileSleep(consecutiveBlocks)`**: Mengatur jeda (*think time*) antar-request, baik jeda tetap (`fixedSleep`), jeda acak, maupun penambahan waktu mundur (*backoff*) otomatis ketika terjadi pemblokiran beruntun.
* **`runRateLimitAudit()`**: Alur eksekusi untuk mode *rate-limit* yang mengirim permintaan `HTTP GET`, mencatat waktu blokir pertama sejak tes dimulai (`waf_time_to_first_block`), dan memvalidasi respons server.
* **`runOriginIsolationCheck()`**: Mengirim permintaan langsung ke alamat `ORIGIN_IP` melalui protokol `HTTP` dan `HTTPS` dengan menyertakan header `Host` domain target untuk memastikan server asli tidak dapat diakses langsung tanpa melewati WAF/CDN.
* **`handleSummary(data)` & `textSummary(data)`**: Memformat hasil akhir pengujian ke tampilan teks ringkas di terminal (`stdout`) sekaligus menyimpannya ke file `waf-audit-summary.json`.

---

### 4. `generate_waf_dashboard.py` (HTML NFR & Audit Report Generator)
Skrip Python tanpa dependensi eksternal (*standard library only*) yang membaca file `waf-summary.json` hasil `--summary-export` k6 dan mengubahnya menjadi laporan halaman web statis (`waf-audit-dashboard.html`) yang siap dilampirkan sebagai bukti empiris NFR.

* **`load_summary(path)`**: Membaca dan memvalidasi file `waf-summary.json` agar skrip berhenti dengan pesan error yang jelas jika file tidak ditemukan atau kosong akibat pengujian gagal.
* **`metric(data, name, field, default)`**: Mengekstrak nilai metrik dari struktur JSON ekspor k6 (mendukung format *flat* maupun format *nested* di dalam objek `values`).
* **`fmt_ms(v)`, `badge_text(ok)`, `badge_class(ok)`**: Fungsi utilitas untuk memformat satuan milidetik serta menentukan label dan warna status kelulusan (`✅ Memenuhi` atau `❌ Tidak Memenuhi`).
* **`main()`**:
  * Mengambil seluruh metrik utama (Throughput RPS, total request, latency `min/avg/med/p90/p95/p99/max`, distribusi kode HTTP `200`/`403`/`429`/`5xx`, serta waktu blokir pertama).
  * Mengevaluasi kelulusan target NFR resmi (`NFR_TARGET_RPS = 300` dan `NFR_TARGET_LATENCY_MS = 1500`) langsung dari nilai numerik mentah.
  * Menyusun poin **Analisis Otomatis** (termasuk deteksi kebocoran IP *origin* atau titik jenuh server) dan paragraf **Kesimpulan** siap salin, lalu menuliskannya ke `waf-audit-dashboard.html`.

---

### 5. `reports/waf-dashboard-report.html` (Contoh Artefak Laporan Web Dashboard k6)
File laporan HTML mandiri (*self-contained*) yang dihasilkan otomatis oleh fitur *k6 Web Dashboard*. Di dalamnya terdapat antarmuka visualisasi grafik deret waktu (*time-series* berbasis pustaka `uPlot`) serta data metrik pengujian terkompresi (format Base64 + Gzip) yang tertanam langsung di dalam tag `<script id="data">`.

---

## Prasyarat & Cara Menjalankan

1. **Instalasi Tool**:
   * [Grafana k6](https://k6.io/docs/get-started/installation/) (pastikan perintah `k6` terdaftar di `PATH`)
   * [Python 3.8+](https://www.python.org/)
   * Windows PowerShell 5.1+ / PowerShell 7+
2. **Menjalankan Suite**:
   * Klik dua kali **`start-tui.bat`**, atau jalankan lewat PowerShell:
     ```powershell
     .\start-tui.bat
     ```
   * Pilih skenario menggunakan tombol panah `↑`/`↓` lalu tekan `Enter`.