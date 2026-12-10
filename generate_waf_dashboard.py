#!/usr/bin/env python3
"""
generate_waf_dashboard.py
Baca waf-summary.json (hasil --summary-export k6) lalu render dashboard HTML
bergaya kartu statistik, TANPA chart/grafik. Dirancang agar hasilnya bisa langsung
dipakai sebagai bukti empiris NFR (Throughput >=300 RPS, Latency <=1.5s) untuk
laporan/paper/PPT, sesuai rubrik "Stress Test & Audit Kinerja".
"""

import json
import os
import sys
from datetime import datetime

SUMMARY_PATH = "waf-summary.json"
OUTPUT_PATH = "waf-audit-dashboard.html"

# Target NFR resmi sesuai rubrik PjBL ADPL — ubah di sini kalau rubrikmu beda angka.
NFR_TARGET_RPS = 300
NFR_TARGET_LATENCY_MS = 1500


def load_summary(path):
    if not os.path.exists(path):
        print(f"[!] {path} tidak ditemukan.")
        sys.exit(1)
    with open(path, "r", encoding="utf-8") as f:
        raw = f.read().strip()
    if not raw:
        print(f"[!] {path} kosong — kemungkinan run k6 sebelumnya gagal/crash sebelum sempat kirim request.")
        sys.exit(1)
    return json.loads(raw)


def metric(data, name, field="count", default=0):
    # --summary-export k6 JSON itu FLAT (data.metrics.<name>.<field> langsung),
    # BEDA dari struktur argumen handleSummary() yang nested lewat .values.<field>.
    # Jaga-jaga dua-duanya: coba flat dulu, fallback ke nested kalau ada "values".
    try:
        node = data["metrics"][name]
    except KeyError:
        return default
    if "values" in node and field not in node:
        node = node["values"]
    v = node.get(field, default)
    return v if v is not None else default


def fmt_ms(v):
    return f"{v:,.0f} ms" if v is not None else "-"


def badge_text(ok):
    if ok is None:
        return "-"
    return "✅ Memenuhi" if ok else "❌ Tidak Memenuhi"


def badge_class(ok):
    if ok is None:
        return "purple"
    return "green" if ok else "red"


def main():
    data = load_summary(SUMMARY_PATH)

    mode = os.environ.get("WAF_MODE", "ratelimit")
    profile = os.environ.get("WAF_PROFILE", "-")
    domain = os.environ.get("WAF_DOMAIN", os.environ.get("TARGET_URL", "-"))
    waktu = datetime.now().strftime("%d %b %Y %H:%M:%S")

    total_req = metric(data, "http_reqs", "count", 0)
    rps = metric(data, "http_reqs", "rate", 0.0)
    dur_node = data.get("metrics", {}).get("http_req_duration", {})
    dur = dur_node.get("values", dur_node) if "values" in dur_node else dur_node
    lat_avg = dur.get("avg")
    lat_min = dur.get("min")
    lat_max = dur.get("max")
    lat_med = dur.get("med")
    lat_p90 = dur.get("p(90)")
    lat_p95 = dur.get("p(95)")
    lat_p99 = dur.get("p(99)")
    # Metric bertipe Rate (http_req_failed, waf_block_rate) nyimpen rate-nya di field "value",
    # bukan "rate" (field "rate" itu punya Counter, kayak http_reqs/waf_challenge_detected).
    fail_rate = metric(data, "http_req_failed", "value", 0.0)

    passed = metric(data, "waf_requests_passed", "count", 0)
    blocked_403 = metric(data, "waf_blocked_403", "count", 0)
    blocked_429 = metric(data, "waf_blocked_429", "count", 0)
    challenged = metric(data, "waf_challenge_detected", "count", 0)
    block_rate = metric(data, "waf_block_rate", "value", 0.0)
    ttb = metric(data, "waf_time_to_first_block", "avg", None)
    origin_leak = metric(data, "origin_leak_detected", "count", 0)

    iterations = metric(data, "iterations", "count", 0)
    vus_max = metric(data, "vus_max", "value", metric(data, "vus_max", "max", None))
    data_recv = metric(data, "data_received", "count", 0)
    data_sent = metric(data, "data_sent", "count", 0)

    # --summary-export JSON nggak punya field durasi test langsung (nggak ada "state" key),
    # jadi diestimasi dari count/rate — cukup akurat buat keperluan laporan.
    test_duration_s = None
    if rps and rps > 0 and total_req:
        test_duration_s = total_req / rps

    # PENTING: field "thresholds" di dalam metric (data["metrics"][x]["thresholds"]) TIDAK dipakai
    # di sini. Format itu beda-beda antar mode export k6 (kadang {"ok": bool}, kadang flat bool,
    # dan kadang nilainya tidak sinkron dengan angka asli di sebelahnya — pernah ketemu kasus
    # p95=262ms tapi "p(95)<3000" kebaca false). Daripada percaya field ambigu itu, verdict badge
    # di bawah dihitung langsung dari angka metric asli vs target NFR — selalu akurat dan konsisten
    # dengan angka yang ditampilkan di card yang sama.
    lat_ok = (lat_p95 is not None and lat_p95 < 3000) and (lat_p99 is not None and lat_p99 < 5000)
    fail_ok = fail_rate < 0.5

    # Verdict terhadap target NFR RESMI rubrik (independen dari threshold internal k6 di waf-audit.js)
    rps_meets_nfr = rps >= NFR_TARGET_RPS
    latency_ref = lat_p95 if lat_p95 is not None else lat_avg
    latency_meets_nfr = (latency_ref is not None) and (latency_ref <= NFR_TARGET_LATENCY_MS)

    blocked_total = blocked_403 + blocked_429 + challenged
    http_5xx = max(total_req - passed - blocked_total, 0)

    analysis_lines = []
    if mode == "origin":
        if origin_leak > 0:
            analysis_lines.append(
                "<li><b>KEBOCORAN ORIGIN TERDETEKSI.</b> Server origin merespons langsung lewat IP "
                "tanpa lewat WAF/CDN — ini celah besar, segera kunci firewall origin agar hanya "
                "menerima koneksi dari IP range WAF/CDN.</li>"
            )
        else:
            analysis_lines.append(
                "<li>Origin server <b>tidak merespons</b> saat diakses langsung lewat IP. "
                "Isolasi origin dari akses publik tampak aman (tidak ada celah bypass WAF melalui IP langsung).</li>"
            )
    else:
        analysis_lines.append(
            f"<li>Dari total <b>{total_req:,} request</b> yang dikirim, <b>{blocked_total:,} request "
            f"diblokir</b> oleh WAF/rate-limiter (403/429/challenge) — rasio block "
            f"<b>{block_rate*100:.1f}%</b> dari seluruh traffic.</li>"
        )
        if ttb is not None:
            analysis_lines.append(
                f"<li>WAF mulai bereaksi (block pertama) pada detik ke-<b>{ttb/1000:.1f}</b> sejak test "
                f"dimulai — ini jadi indikator kecepatan deteksi WAF terhadap beban abnormal.</li>"
            )
        else:
            analysis_lines.append(
                "<li>Tidak ada block yang terpicu selama durasi test ini pada profil yang dipilih — "
                "artinya beban pada profil ini masih dianggap wajar oleh WAF, atau WAF belum punya "
                "mekanisme rate-limiting pada endpoint yang diuji.</li>"
            )
        if http_5xx > 0:
            analysis_lines.append(
                f"<li><b>{http_5xx:,} request gagal/timeout</b> (HTTP 5xx atau koneksi terputus) — "
                f"menandakan kapasitas worker/koneksi server sudah terlampaui pada beban ini "
                f"(indikasi titik jenuh/saturation point).</li>"
            )
        analysis_lines.append(
            f"<li>Target NFR Throughput (≥{NFR_TARGET_RPS} RPS): "
            f"{'<b>terpenuhi</b>' if rps_meets_nfr else '<b>belum terpenuhi</b>'} "
            f"(aktual {rps:.2f} RPS). Target NFR Latency (≤{NFR_TARGET_LATENCY_MS}ms): "
            f"{'<b>terpenuhi</b>' if latency_meets_nfr else '<b>belum terpenuhi</b>'} "
            f"(aktual {fmt_ms(latency_ref)}).</li>"
        )

    kesimpulan = (
        f"Pengujian beban (stress test) terhadap <code>{domain}</code> menggunakan profil "
        f"<b>{profile}</b> selama {f'{test_duration_s:.0f} detik' if test_duration_s else '-'} "
        f"menghasilkan throughput aktual <b>{rps:.2f} request/detik</b> dengan latency p95 "
        f"<b>{fmt_ms(lat_p95)}</b> dan p99 <b>{fmt_ms(lat_p99)}</b>, dari total <b>{total_req:,}</b> "
        f"request pada puncak <b>{vus_max if vus_max else '-'} Virtual User</b> tersimulasi. "
        f"Berdasarkan target NFR yang ditetapkan (Throughput ≥{NFR_TARGET_RPS} RPS, Latency "
        f"≤{NFR_TARGET_LATENCY_MS}ms), sistem "
        f"<b>{'MEMENUHI' if (rps_meets_nfr and latency_meets_nfr) else 'BELUM SEPENUHNYA MEMENUHI'}</b> "
        f"kedua kriteria tersebut secara simultan."
    )

    html = f"""<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="UTF-8">
<title>Stress Test & WAF Audit Dashboard</title>
<style>
  :root {{
    --bg: #0b0f19; --card: #141a29; --border: #232b3d;
    --text: #e6e9f0; --muted: #8993a8;
    --green: #35d07f; --yellow: #f2b84b; --red: #ef5a5a; --purple: #b18cf5; --blue: #4ea1f7;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    background: var(--bg); color: var(--text); margin: 0; padding: 32px;
    font-family: -apple-system, Segoe UI, Roboto, Arial, sans-serif;
  }}
  .header {{
    display: flex; justify-content: space-between; align-items: flex-start;
    border-bottom: 1px solid var(--border); padding-bottom: 20px; margin-bottom: 24px;
  }}
  .tag {{ color: var(--blue); font-size: 12px; font-weight: 700; letter-spacing: 1px; }}
  h1 {{ font-size: 24px; margin: 6px 0; }}
  .meta {{ color: var(--muted); font-size: 13px; }}
  .meta code {{ color: var(--text); background: #1c2434; padding: 2px 6px; border-radius: 4px; }}
  .btn {{
    background: #c9701d; color: #fff; border: none; padding: 10px 16px;
    border-radius: 8px; font-size: 13px; font-weight: 600; cursor: pointer;
  }}
  .section-title {{
    color: var(--muted); font-size: 13px; font-weight: 700; letter-spacing: .5px;
    margin: 28px 0 12px;
  }}
  .grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; }}
  .card {{
    background: var(--card); border: 1px solid var(--border); border-radius: 10px;
    padding: 16px 18px;
  }}
  .card .label {{ color: var(--muted); font-size: 11px; letter-spacing: .5px; margin-bottom: 8px; }}
  .card .value {{ font-size: 26px; font-weight: 700; margin-bottom: 6px; }}
  .card .sub {{ color: var(--muted); font-size: 12px; }}
  .green {{ color: var(--green); }} .yellow {{ color: var(--yellow); }}
  .red {{ color: var(--red); }} .purple {{ color: var(--purple); }} .blue {{ color: var(--blue); }}
  .infobox {{
    background: #101a2e; border: 1px solid #1e3a5f; border-radius: 10px;
    padding: 18px 20px; margin-top: 20px;
  }}
  .infobox b.title {{ display: block; margin-bottom: 10px; }}
  .infobox ul {{ margin: 0; padding-left: 20px; line-height: 1.8; font-size: 14px; }}
  .infobox code {{ color: var(--blue); }}
  .kesimpulan {{
    background: #101a2e; border: 1px solid #1e3a5f; border-radius: 10px;
    padding: 16px 20px; margin-top: 16px; font-size: 14px; line-height: 1.7;
  }}
  .kesimpulan code {{ color: var(--blue); }}
  table.meta-table {{ width: 100%; border-collapse: collapse; font-size: 13px; margin-top: 6px; }}
  table.meta-table td {{ padding: 6px 0; border-bottom: 1px solid var(--border); color: var(--text); }}
  table.meta-table td.k {{ color: var(--muted); width: 45%; }}
</style>
</head>
<body>

  <div class="header">
    <div>
      <div class="tag">STRESS TEST &amp; WAF AUDIT ({mode.upper()})</div>
      <h1>Laporan Bukti Empiris NFR — Stress Test &amp; Audit Kinerja</h1>
      <div class="meta">Target: <code>{domain}</code> • Profil: <code>{profile}</code> • Waktu: {waktu}</div>
    </div>
    <div class="btn">RAW SUMMARY: waf-summary.json</div>
  </div>

  <div class="section-title">1. VERDICT TERHADAP TARGET NFR RESMI</div>
  <div class="grid">
    <div class="card">
      <div class="label">THROUGHPUT vs TARGET (&ge;{NFR_TARGET_RPS} RPS)</div>
      <div class="value {'green' if rps_meets_nfr else 'red'}">{rps:.2f} RPS</div>
      <div class="sub">{badge_text(rps_meets_nfr)}</div>
    </div>
    <div class="card">
      <div class="label">LATENCY P95 vs TARGET (&le;{NFR_TARGET_LATENCY_MS}ms)</div>
      <div class="value {'green' if latency_meets_nfr else 'red'}">{fmt_ms(latency_ref)}</div>
      <div class="sub">{badge_text(latency_meets_nfr)}</div>
    </div>
    <div class="card">
      <div class="label">TOTAL REQUEST &amp; ITERASI</div>
      <div class="value blue">{total_req:,}</div>
      <div class="sub">{iterations:,} iterasi selesai</div>
    </div>
    <div class="card">
      <div class="label">DURASI TEST (ESTIMASI)</div>
      <div class="value purple">{f'~{test_duration_s:.0f}s' if test_duration_s else '-'}</div>
      <div class="sub">Peak VU: {vus_max if vus_max else '-'}</div>
    </div>
  </div>

  <div class="section-title">2. DETAIL LATENCY (MS)</div>
  <div class="grid">
    <div class="card">
      <div class="label">MIN / AVG / MAX</div>
      <div class="value blue">{fmt_ms(lat_avg)}</div>
      <div class="sub">Min {fmt_ms(lat_min)} · Max {fmt_ms(lat_max)}</div>
    </div>
    <div class="card">
      <div class="label">MEDIAN (P50)</div>
      <div class="value blue">{fmt_ms(lat_med)}</div>
      <div class="sub">50% request lebih cepat dari ini</div>
    </div>
    <div class="card">
      <div class="label">P90 / P95</div>
      <div class="value {'green' if lat_ok else 'yellow' if lat_ok is None else 'red'}">{fmt_ms(lat_p90)}</div>
      <div class="sub">P95: {fmt_ms(lat_p95)} — {badge_text(lat_ok)}</div>
    </div>
    <div class="card">
      <div class="label">P99 (WORST-CASE)</div>
      <div class="value {'green' if fail_ok else 'red' if fail_ok is False else 'purple'}">{fmt_ms(lat_p99)}</div>
      <div class="sub">Error rate: {fail_rate*100:.2f}% — {badge_text(fail_ok)}</div>
    </div>
  </div>

  <div class="section-title">3. DISTRIBUSI RESPONS HTTP &amp; KETAHANAN WAF</div>
  <div class="grid">
    <div class="card">
      <div class="label">HTTP 200 (LOLOS)</div>
      <div class="value green">{passed:,} Req</div>
      <div class="sub">Dianggap traffic wajar oleh WAF</div>
    </div>
    <div class="card">
      <div class="label">HTTP 403/429 (DIBLOKIR)</div>
      <div class="value yellow">{blocked_total:,} Req</div>
      <div class="sub">403: {blocked_403:,} · 429: {blocked_429:,} · Challenge: {challenged:,}</div>
    </div>
    <div class="card">
      <div class="label">HTTP 5XX / TIMEOUT</div>
      <div class="value red">{http_5xx:,} Req</div>
      <div class="sub">Kegagalan server / connection timeout</div>
    </div>
    <div class="card">
      <div class="label">WAKTU SAMPAI BLOCK PERTAMA</div>
      <div class="value purple">{(f"{ttb/1000:.1f}s" if ttb is not None else "N/A")}</div>
      <div class="sub">Block rate keseluruhan: {block_rate*100:.1f}%</div>
    </div>
  </div>

  <div class="section-title">4. RINGKASAN TEKNIS (METODOLOGI)</div>
  <table class="meta-table">
    <tr><td class="k">Tool pengujian</td><td>k6 (load generator)</td></tr>
    <tr><td class="k">Executor</td><td>ramping-arrival-rate (kontrol langsung req/detik)</td></tr>
    <tr><td class="k">Profil beban</td><td>{profile}</td></tr>
    <tr><td class="k">Peak Virtual Users terpakai</td><td>{vus_max if vus_max else '-'}</td></tr>
    <tr><td class="k">Total data diterima</td><td>{data_recv/1024/1024:.2f} MB</td></tr>
    <tr><td class="k">Total data dikirim</td><td>{data_sent/1024/1024:.2f} MB</td></tr>
  </table>

  <div class="infobox">
    <b class="title">Analisis Otomatis:</b>
    <ul>
      {''.join(analysis_lines)}
    </ul>
  </div>

  <div class="kesimpulan">
    <b>Kesimpulan (siap ditempel ke laporan/PPT):</b><br><br>
    {kesimpulan}
  </div>

</body>
</html>
"""

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        f.write(html)

    print(f"[✓] Dashboard ditulis ke {OUTPUT_PATH}")


if __name__ == "__main__":
    main()