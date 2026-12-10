# K6 Performance, Stress & WAF Audit Suite

Suite pengujian kinerja (*load & stress testing*) dan audit keamanan *Web Application Firewall* (WAF) berbasis **Grafana k6** dan **Python**. Dirancang untuk mengukur metrik *Non-Functional Requirements* (NFR) seperti **Throughput (RPS)** dan **Latency (p95/p99)**, menguji ketahanan *rate-limiting*, serta memverifikasi isolasi IP server *origin*.

Launcher utama sekarang **lintas platform** (`tui-launcher.py` + `start-tui.sh`), sehingga bisa dipakai di semua distro Linux — termasuk **Void Linux** — macOS, dan Windows. Tidak ada dependensi Python eksternal; cukup Python 3.8+ dan k6.

---

## Struktur File

```text
k6-Stress-test-waf-audit/
├── README.md                     # Dokumentasi ini
├── .gitignore                    # Mengabaikan hasil run/cache
├── start-tui.sh                  # Entry point Linux/macOS (POSIX sh)
├── tui-launcher.py               # TUI lintas platform (Python stdlib only)
├── install-deps.sh               # Auto-installer k6 + Python per distro
├── waf-audit.js                  # Skrip utama k6 (load test & audit WAF)
├── generate_waf_dashboard.py     # Generator laporan HTML dari hasil JSON k6
├── start-tui.bat                 # Launcher Windows (legacy)
├── tui-launcher.ps1              # TUI PowerShell Windows (legacy)
└── Reports/
    └── waf-dashboard-report.html # Contoh output laporan web dashboard
```

> `start-tui.bat` dan `tui-launcher.ps1` dipertahankan untuk pengguna Windows lama. Untuk pengalaman yang sama di semua OS, gunakan `tui-launcher.py`.

---

## Quick Start — Void Linux

```bash
# 1. Pasang dependensi (otomatis: repo Void, lalu fallback binary resmi)
chmod +x start-tui.sh install-deps.sh
./install-deps.sh

# 2. Jalankan TUI
./start-tui.sh
```

Alternatif manual jika paket `k6` tersedia di repo Void:

```bash
sudo xbps-install -Sy k6 python3
./start-tui.sh
```

Jika `install-deps.sh` memakai fallback binary, k6 dipasang ke `~/.local/bin/k6`. Tambahkan folder itu ke `PATH`:

```bash
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.profile
. ~/.profile
```

Opsional, agar laporan HTML otomatis terbuka di browser:

```bash
sudo xbps-install -Sy xdg-utils
```

---

## Quick Start — Distro Lain

| Distro | Perintah instalasi |
|---|---|
| Void Linux | `sudo xbps-install -Sy k6 python3` |
| Debian / Ubuntu / Mint | `sudo apt update && sudo apt install -y k6 python3` |
| Fedora / RHEL / Rocky | `sudo dnf install -y k6 python3` |
| Arch / Manjaro | `sudo pacman -Sy --noconfirm k6 python` |
| openSUSE | `sudo zypper install -y k6 python3` |
| Alpine | `sudo apk add k6 python3` |
| Gentoo | `sudo emerge net-analyzer/k6 dev-lang/python` |
| macOS | `brew install k6 python@3` |

Jika paket `k6` tidak ada di repo distro, jalankan:

```bash
./install-deps.sh
```

Skrip tersebut mencoba paket distro terlebih dahulu, lalu mengunduh binary resmi k6 dari GitHub (amd64/arm64/armv7/386) ke `~/.local/bin`.

Cek status tanpa mengubah sistem:

```bash
./install-deps.sh --check
```

### Windows

```powershell
python tui-launcher.py
```

Atau jalankan `start-tui.bat` (launcher PowerShell lama). Python 3.8+ dan k6 tetap wajib tersedia di `PATH`.

---

## Menjalankan TUI

```bash
./start-tui.sh
# atau
python3 tui-launcher.py
```

Navigasi: **↑/↓** pilih menu, **Enter** jalankan, **Esc** keluar. Di sub-menu profil WAF, angka **1–8** bisa dipakai sebagai pintasan.

Menu yang tersedia:

1. **Web Stress Test — NFR 100 VU**
   Menjalankan profil `nfr100` (100 Virtual User, sleep 0.1s, ±5 menit).
2. **Brutal Stress Test — 600 VU**
   Menjalankan profil `brutal` (600 VU paralel, sleep 0.1s).
3. **WAF Rate-Limit & Bot Detection Audit**
   Memilih salah satu dari 8 profil intensitas (`smoke` … `cari_limit`).
4. **Origin Server Isolation Check**
   Menembak IP origin langsung dengan header `Host` domain target.
5. **Cek & Pasang Dependensi**
6. **Keluar**

Setelah pengujian selesai, launcher otomatis:

- menyimpan ringkasan mentah ke `waf-summary.json`,
- menjalankan `generate_waf_dashboard.py`,
- membuka `waf-audit-dashboard.html` di browser (jika `xdg-open`/`open`/`gio` tersedia).

> Pengujian beban hanya boleh dilakukan pada server/domain yang Anda miliki atau yang telah memberi izin tertulis.

---

## Pemakaian CLI (tanpa TUI)

### Audit rate-limit WAF

```bash
k6 run \
  -e MODE=ratelimit \
  -e PROFILE=stress \
  -e DOMAIN=https://domainmu.com \
  --summary-export=waf-summary.json \
  waf-audit.js

WAF_MODE=ratelimit WAF_PROFILE=stress WAF_DOMAIN=https://domainmu.com \
  python3 generate_waf_dashboard.py
```

### Cek isolasi origin

```bash
k6 run \
  -e MODE=origin \
  -e DOMAIN=https://domainmu.com \
  -e ORIGIN_IP=203.0.113.10 \
  --summary-export=waf-summary.json \
  waf-audit.js

WAF_MODE=origin WAF_PROFILE=- WAF_DOMAIN=https://domainmu.com \
  python3 generate_waf_dashboard.py
```

### Path yang diuji

Default: `/`. Untuk beberapa path sekaligus:

```bash
k6 run -e DOMAIN=https://domainmu.com -e PATHS="/,/produk,/login" ... waf-audit.js
```

---

## Profil Beban

| Key | Deskripsi |
|---|---|
| `smoke` | 30 detik, target ~5 req/s, maks 30 VU |
| `load` | 2 menit, target ~20 req/s, maks 80 VU |
| `stress` | 10 menit, target ~60 req/s, maks 250 VU |
| `spike` | Lonjakan ekstrem ~150 req/s, maks 400 VU |
| `brutal` | 600 VU paralel, sleep tetap 0.1s |
| `atom` | 1000 VU paralel, sleep 0.3–1.5s |
| `nuklir` | 1500 VU paralel, sleep 0.1–0.5s (batas aman laptop) |
| `cari_limit` | 5000 VU, mencari titik jenuh server (risiko tinggi) |
| `nfr100` | 100 VU, sleep 0.1s, ±5 menit (dipakai menu NFR) |

Profil `smoke`–`spike` memakai executor `ramping-arrival-rate` (mengontrol RPS langsung). Profil `brutal`–`cari_limit` dan `nfr100` memakai `ramping-vus` (mengontrol jumlah VU paralel).

---

## Penjelasan Komponen

### 1. `waf-audit.js` — Core k6 Engine

- **Tanpa dependensi remote.** Helper `randomItem()` dan `randomIntBetween()` sekarang ditulis lokal, jadi skrip tetap jalan saat offline atau ketika akses ke `jslib.k6.io` diblokir.
- **`http.setResponseCallback(...)`** menganggap `200–399`, `403`, dan `429` sebagai respons yang sah diterima. Metrik `http_req_failed` jadi murni menghitung error server (`5xx`) dan timeout (status `0`).
- **Metrik kustom:** `waf_blocked_403`, `waf_blocked_429`, `waf_challenge_detected`, `waf_requests_passed`, `origin_server_error_5xx`, `client_timeout_or_conn_err`, `waf_time_to_first_block`, `waf_block_rate`, `origin_leak_detected`.
- **`humanHeaders()`** merotasi User-Agent browser desktop/mobile, `Accept-Language`, dan header `Sec-Fetch-*`.
- **`classifyResponse(res)`** memisahkan `timeout`, `server_error`, `blocked`, `challenged`, dan `passed`.
- **`runRateLimitAudit()`** mencatat waktu blokir pertama dan memberi jeda/backoff saat diblokir beruntun.
- **`runOriginIsolationCheck()`** menguji `http://IP` dan `https://IP` dengan header `Host` domain.
- **`handleSummary()`** menampilkan ringkasan teks dan menulis `waf-audit-summary.json`.

### 2. `generate_waf_dashboard.py` — Report Generator

Standard library only. Membaca `waf-summary.json` hasil `--summary-export`, lalu menulis `waf-audit-dashboard.html` berisi:

- verdict NFR Throughput ≥ 300 RPS dan Latency p95 ≤ 1500 ms,
- detail latency (`min/avg/med/p90/p95/p99/max`),
- distribusi HTTP 200 / 403 / 429 / 5xx / timeout,
- waktu blokir pertama dan block rate,
- analisis otomatis serta kesimpulan siap salin.

Mode dan profil laporan diambil dari environment `WAF_MODE`, `WAF_PROFILE`, dan `WAF_DOMAIN` (launcher sudah mengisinya otomatis).

### 3. `tui-launcher.py` — TUI Lintas Platform

Hanya memakai standard library Python:

- navigasi panah di Linux/macOS (`termios`) dan Windows (`msvcrt`),
- fallback mode nomor untuk terminal non-interaktif/SSH tanpa TTY,
- deteksi `k6` di `PATH` maupun `~/.local/bin/k6`,
- membuka laporan dengan `xdg-open`, `gio`, `wslview`, `open`, atau `startfile` sesuai OS.

### 4. `install-deps.sh` — Auto Installer

Mendeteksi distro lewat `/etc/os-release`, lalu memakai `xbps-install`, `apt`, `dnf`, `pacman`, `zypper`, `apk`, `emerge`, atau `brew`. Jika paket k6 tidak tersedia, skrip mengunduh rilis resmi k6 dari GitHub dan memasangnya ke `~/.local/bin/k6`.

---

## Output

| File | Keterangan |
|---|---|
| `waf-summary.json` | Ringkasan mentah k6 (`--summary-export`) |
| `waf-audit-summary.json` | Ringkasan dari `handleSummary()` k6 |
| `waf-audit-dashboard.html` | Laporan HTML siap dilampirkan |
| `Reports/waf-dashboard-report.html` | Contoh artefak laporan |

File hasil run sudah masuk `.gitignore`.

---

## Troubleshooting

**`k6: command not found`**

```bash
# Void Linux
sudo xbps-install -Sy k6
# atau fallback binary
./install-deps.sh
export PATH="$HOME/.local/bin:$PATH"
```

**Laporan tidak terbuka otomatis**

Buka `waf-audit-dashboard.html` manual, atau pasang `xdg-utils`:

```bash
sudo xbps-install -Sy xdg-utils
```

**`Permission denied` saat menjalankan launcher**

```bash
chmod +x start-tui.sh install-deps.sh tui-launcher.py
```

**Terminal menampilkan karakter aneh**

TUI otomatis memakai glyph ASCII jika encoding bukan UTF-8. Pastikan locale `C.UTF-8`/`en_US.UTF-8`:

```bash
export LANG=C.UTF-8
```

**Threshold k6 gagal (exit code 99)**

Itu normal: k6 keluar dengan kode `99` ketika threshold latency/error terlampaui. Ringkasan dan dashboard tetap dibuat.
