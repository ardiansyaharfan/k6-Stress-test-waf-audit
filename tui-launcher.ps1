$ErrorActionPreference = "SilentlyContinue"
Set-Location $PSScriptRoot

$menuItems = @(
    @{
        Title = "White-Box REST API Audit (Local FastAPI - Full Rubrik)"
        Tag   = "RUBRIK DOSEN"
        Color = "Green"
        Desc  = "Menyalakan FastAPI lokal, menembak 100 VU (300+ RPS), uji anti race-condition stok obat, audit kode statis AST, dan membuka Unified Dashboard."
    },
    @{
        Title = "Black-Box Web Stress Test (Standar NFR: 100 VU)"
        Tag   = "EXTERNAL NFR"
        Color = "Cyan"
        Desc  = "Menguji website/server eksternal dengan 100 VU (sleep 0.1s) untuk mengukur Throughput (RPS), Latency p95, dan membuka Adaptive Dashboard."
    },
    @{
        Title = "Black-Box Brutal Stress Test (800 VU - Uji Timeout)"
        Tag   = "BRUTAL LOAD"
        Color = "Red"
        Desc  = "Menggempur target eksternal dengan 800 VU (sleep 0.1s) untuk melihat titik jenuh server dan rasio HTTP 5xx / Timeout."
    },
    @{
        Title = "WAF Audit: Rate-Limit & Bot Detection"
        Tag   = "WAF SECURITY"
        Color = "Yellow"
        Desc  = "Mengukur seberapa cepat firewall/WAF memblokir trafik (HTTP 403/429) menggunakan rotasi User-Agent browser dan jeda acak. Pilih profil intensitas: Smoke/Load/Stress/Spike/Brutal/Cari Limit."
    },
    @{
        Title = "WAF Audit: Origin Server Isolation (Cek Bypass IP)"
        Tag   = "ORIGIN CHECK"
        Color = "Magenta"
        Desc  = "Menembak domain langsung ke IP asli server (mengabaikan DNS WAF) untuk memastikan origin server tidak bocor ke publik."
    },
    @{
        Title = "Keluar dari Program"
        Tag   = "EXIT"
        Color = "DarkGray"
        Desc  = "Menutup K6 Interactive TUI Launcher."
    }
)

# Profil intensitas untuk WAF Audit: Rate-Limit (menu index 3).
# Key harus cocok dengan PROFILES di waf-audit.js
$stressProfiles = @(
    @{ Key = "smoke";      Label = "Smoke  (Cepat - 30 detik, target ~5 req/s, maks 30 VU, sleep random 1-10s)" }
    @{ Key = "load";       Label = "Load   (Normal - 2 menit, target ~20 req/s, maks 80 VU, sleep random 1-10s)" }
    @{ Key = "stress";     Label = "Stress (Berat - 10 menit, target ~60 req/s, maks 250 VU, sleep random 1-10s) [Default]" }
    @{ Key = "spike";      Label = "Spike  (Lonjakan ekstrem - target ~150 req/s, maks 400 VU, sleep random 1-10s)" }
    @{ Key = "brutal";     Label = "Brutal (Maksimal - 600 VU paralel, sleep tetap 0.1s)" }
    @{ Key = "atom";       Label = "Bom Atom   (1000 VU paralel, sleep 0.3-1.5s)" }
    @{ Key = "nuklir";     Label = "Bom Nuklir (1500 VU paralel, sleep 0.1-0.5s — Batas Aman Laptop)" }
    @{ Key = "cari_limit"; Label = "Cari Limit (VU ekstrim 5000 - murni cari titik jenuh server asli) [RISIKO: laptop berat]" }
)

function Show-TuiMenu {
    param([int]$SelectedIndex)

    Clear-Host
    [Console]::CursorVisible = $false

    Write-Host "  ╔════════════════════════════════════════════════════════════════════════╗" -ForegroundColor Cyan
    Write-Host "  ║             K6 PERFORMANCE, STRESS & WAF AUDIT TUI SUITE               ║" -ForegroundColor Cyan
    Write-Host "  ║        Gunakan Panah [↑/↓] untuk memilih • [Enter] Eksekusi            ║" -ForegroundColor DarkCyan
    Write-Host "  ╚════════════════════════════════════════════════════════════════════════╝" -ForegroundColor Cyan
    Write-Host ""

    for ($i = 0; $i -lt $menuItems.Count; $i++) {
        $item = $menuItems[$i]
        $badge = "[$($item.Tag)]".PadRight(15)

        if ($i -eq $SelectedIndex) {
            Write-Host "   ❯ " -NoNewline -ForegroundColor Black -BackgroundColor Cyan
            Write-Host "$badge $($item.Title) " -ForegroundColor Black -BackgroundColor Cyan
        } else {
            Write-Host "     " -NoNewline
            Write-Host "$badge " -NoNewline -ForegroundColor $item.Color
            Write-Host "$($item.Title)" -ForegroundColor Gray
        }
    }

    $current = $menuItems[$SelectedIndex]
    Write-Host ""
    Write-Host "  ┌── DETAIL SKENARIO TERPILIH ────────────────────────────────────────────┐" -ForegroundColor DarkGray

    $words = $current.Desc -split ' '
    $line = "  │ "
    foreach ($w in $words) {
        if (($line.Length + $w.Length + 1) -gt 74) {
            Write-Host ($line.PadRight(75) + "│") -ForegroundColor White
            $line = "  │ " + $w + " "
        } else {
            $line += $w + " "
        }
    }
    if ($line.Trim() -ne "│") {
        Write-Host ($line.PadRight(75) + "│") -ForegroundColor White
    }
    Write-Host "  └────────────────────────────────────────────────────────────────────────┘" -ForegroundColor DarkGray
    Write-Host "   Kontrol: [↑/↓] Navigasi   [Enter] Jalankan   [Esc] Keluar" -ForegroundColor DarkGray
}

function Select-StressProfile {
    $profileIndex = 2
    while ($true) {
        Clear-Host
        Write-Host "  ╔════════════════════════════════════════════════════════════════════════╗" -ForegroundColor Yellow
        Write-Host "  ║          PILIH PROFIL INTENSITAS — WAF RATE-LIMIT AUDIT                ║" -ForegroundColor Yellow
        Write-Host "  ╚════════════════════════════════════════════════════════════════════════╝" -ForegroundColor Yellow
        Write-Host ""
        for ($i = 0; $i -lt $stressProfiles.Count; $i++) {
            $p = $stressProfiles[$i]
            if ($i -eq $profileIndex) {
                Write-Host "   ❯ [$($i+1)] $($p.Label) " -ForegroundColor Black -BackgroundColor Yellow
            } else {
                Write-Host "     [$($i+1)] $($p.Label)" -ForegroundColor Gray
            }
        }
        Write-Host ""
        Write-Host "   Kontrol: [↑/↓] Navigasi   [1-8] Pilih langsung   [Enter] Konfirmasi   [Esc] Batal" -ForegroundColor DarkGray

        $key = [Console]::ReadKey($true)
        switch ($key.Key) {
            "UpArrow"   { $profileIndex = ($profileIndex - 1 + $stressProfiles.Count) % $stressProfiles.Count }
            "DownArrow" { $profileIndex = ($profileIndex + 1) % $stressProfiles.Count }
            "D1" { return $stressProfiles[0].Key }
            "D2" { return $stressProfiles[1].Key }
            "D3" { return $stressProfiles[2].Key }
            "D4" { return $stressProfiles[3].Key }
            "D5" { return $stressProfiles[4].Key }
            "D6" { return $stressProfiles[5].Key }
            "D7" { return $stressProfiles[6].Key }
            "D8" { return $stressProfiles[7].Key }
            "Enter"  { return $stressProfiles[$profileIndex].Key }
            "Escape" { return $null }
        }
    }
}

function Invoke-SelectedOption {
    param([int]$Choice)
    [Console]::CursorVisible = $true
    Clear-Host

    switch ($Choice) {
        0 {
            Write-Host "▶ Menjalankan White-Box Local REST API Audit (Full Rubrik Dosen)..." -ForegroundColor Green
            $targetUrl = "http://127.0.0.1:8000/api/v1/dispense"
            $apiProc = Start-Process -FilePath "python" -ArgumentList "-m uvicorn api_server:app --host 127.0.0.1 --port 8000 --log-level warning" -PassThru -WindowStyle Hidden
            Start-Sleep -Seconds 3

            $env:K6_WEB_DASHBOARD = "true"
            $env:TARGET_URL = $targetUrl
            Write-Host "  Live Dashboard k6 aktif di: http://localhost:5665" -ForegroundColor Cyan
            k6 run -e URL="$targetUrl" -e MODE="nfr" --summary-export=k6-summary.json universal-k6.js

            python generate_universal_dashboard.py
            if ($apiProc) { Stop-Process -Id $apiProc.Id -Force }
            if (Test-Path "unified-audit-dashboard.html") { Start-Process "unified-audit-dashboard.html" }
        }
        1 {
            $url = (Read-Host "Masukkan URL Target (contoh: https://test.k6.io)").Trim()
            if ($url -notmatch "^https?://") { $url = "https://$url" }
            $env:K6_WEB_DASHBOARD = "true"
            $env:TARGET_URL = $url
            Write-Host "  Live Dashboard k6 aktif di: http://localhost:5665" -ForegroundColor Cyan
            k6 run -e URL="$url" -e MODE="nfr" --summary-export=k6-summary.json universal-k6.js
            python generate_universal_dashboard.py
            if (Test-Path "unified-audit-dashboard.html") { Start-Process "unified-audit-dashboard.html" }
        }
        2 {
            $url = (Read-Host "Masukkan URL Target untuk Brutal Test (800 VU)").Trim()
            if ($url -notmatch "^https?://") { $url = "https://$url" }
            $env:K6_WEB_DASHBOARD = "true"
            $env:TARGET_URL = $url
            Write-Host "  Live Dashboard k6 aktif di: http://localhost:5665" -ForegroundColor Cyan
            k6 run -e URL="$url" -e MODE="brutal" --summary-export=k6-summary.json universal-k6.js
            python generate_universal_dashboard.py
            if (Test-Path "unified-audit-dashboard.html") { Start-Process "unified-audit-dashboard.html" }
        }
        3 {
            $domain = (Read-Host "Masukkan Domain Web Milikmu (contoh: https://domainmu.com)").Trim()
            if ($domain -notmatch "^https?://") { $domain = "https://$domain" }

            $profileKey = Select-StressProfile
            if (-not $profileKey) {
                Write-Host "`nDibatalkan." -ForegroundColor DarkGray
                return
            }

            Clear-Host
            Write-Host "▶ Menjalankan WAF Rate-Limit Audit — profil: $profileKey" -ForegroundColor Yellow
            Remove-Item -ErrorAction SilentlyContinue "waf-summary.json"
            k6 run -e MODE=ratelimit -e PROFILE="$profileKey" -e DOMAIN="$domain" --summary-export=waf-summary.json waf-audit.js

            $env:WAF_MODE = "ratelimit"
            $env:WAF_PROFILE = $profileKey
            $env:WAF_DOMAIN = $domain
            python generate_waf_dashboard.py
            if (Test-Path "waf-audit-dashboard.html") { Start-Process "waf-audit-dashboard.html" }
        }
        4 {
            $domain = (Read-Host "Masukkan Domain Web Milikmu (contoh: https://domainmu.com)").Trim()
            if ($domain -notmatch "^https?://") { $domain = "https://$domain" }
            $originIp = (Read-Host "Masukkan IP Asli Server/VPS").Trim()
            Remove-Item -ErrorAction SilentlyContinue "waf-summary.json"
            k6 run -e MODE=origin -e DOMAIN="$domain" -e ORIGIN_IP="$originIp" --summary-export=waf-summary.json waf-audit.js

            $env:WAF_MODE = "origin"
            $env:WAF_PROFILE = "-"
            $env:WAF_DOMAIN = $domain
            python generate_waf_dashboard.py
            if (Test-Path "waf-audit-dashboard.html") { Start-Process "waf-audit-dashboard.html" }
        }
    }

    Write-Host "`nTekan [Enter] untuk kembali ke Menu Utama..." -ForegroundColor Cyan
    [void](Read-Host)
}

# Main Event Loop
$selected = 0
try {
    while ($true) {
        Show-TuiMenu -SelectedIndex $selected
        $key = [Console]::ReadKey($true)

        switch ($key.Key) {
            "UpArrow"   { $selected = ($selected - 1 + $menuItems.Count) % $menuItems.Count }
            "DownArrow" { $selected = ($selected + 1) % $menuItems.Count }
            "Enter"     {
                if ($selected -eq ($menuItems.Count - 1)) { break }
                Invoke-SelectedOption -Choice $selected
            }
            "Escape"    { break }
        }
        if (($key.Key -eq "Enter" -and $selected -eq ($menuItems.Count - 1)) -or $key.Key -eq "Escape") {
            break
        }
    }
} finally {
    [Console]::CursorVisible = $true
    Clear-Host
}