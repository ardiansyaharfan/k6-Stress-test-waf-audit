// waf-audit.js (Audited & Patched)
import http from 'k6/http';
import { check, sleep } from 'k6';
import { Counter, Trend, Rate } from 'k6/metrics';

// Helper lokal (dulu diambil dari jslib.k6.io). Dengan helper bawaan ini skrip
// tetap bisa dijalankan saat offline / di distro yang akses CDN-nya dibatasi.
function randomIntBetween(min, max) {
  return Math.floor(Math.random() * (max - min + 1)) + min;
}

function randomItem(items) {
  return items[Math.floor(Math.random() * items.length)];
}

// Anggap 2xx/3xx serta blokir WAF (403/429) sebagai respons HTTP yang sah diterima,
// sehingga http_req_failed murni mengukur kegagalan koneksi (status 0) dan error server (5xx).
http.setResponseCallback(http.expectedStatuses({ min: 200, max: 399 }, 403, 429));

// ───────────────────────────────────────────────────────────────
// METRICS KUSTOM
// ───────────────────────────────────────────────────────────────
const blocked403  = new Counter('waf_blocked_403');
const blocked429  = new Counter('waf_blocked_429');
const challenged  = new Counter('waf_challenge_detected');
const passed      = new Counter('waf_requests_passed');
const server5xx   = new Counter('origin_server_error_5xx');
const netTimeout0 = new Counter('client_timeout_or_conn_err');
const timeToBlock = new Trend('waf_time_to_first_block', true);
const blockRate   = new Rate('waf_block_rate');
const originLeak  = new Counter('origin_leak_detected');

// ───────────────────────────────────────────────────────────────
// KONFIGURASI
// ───────────────────────────────────────────────────────────────
const MODE      = __ENV.MODE || 'ratelimit';
const PROFILE   = __ENV.PROFILE || 'stress';
const DOMAIN    = (__ENV.DOMAIN || 'https://example.com').replace(/\/$/, '');
const ORIGIN_IP = __ENV.ORIGIN_IP || '';
const BROWSE_PATHS = (__ENV.PATHS || '/')
  .split(',')
  .map((p) => p.trim())
  .filter(Boolean);

const PROFILES = {
  smoke: {
    label: 'Smoke (Cepat - 30 detik, target ~5 req/s)',
    executor: 'ramping-arrival-rate',
    startRate: 1,
    timeUnit: '1s',
    preAllocatedVUs: 10,
    maxVUs: 30,
    stages: [
      { duration: '10s', target: 3 },
      { duration: '15s', target: 5 },
      { duration: '5s', target: 0 },
    ],
    fixedSleep: null,
  },
  load: {
    label: 'Load (Normal - 2 menit, target ~20 req/s)',
    executor: 'ramping-arrival-rate',
    startRate: 2,
    timeUnit: '1s',
    preAllocatedVUs: 30,
    maxVUs: 80,
    stages: [
      { duration: '20s', target: 10 },
      { duration: '80s', target: 20 },
      { duration: '20s', target: 0 },
    ],
    fixedSleep: null,
  },
  nfr100: {
    label: 'NFR 100 VU (5 menit, sleep tetap 0.1s)',
    executor: 'ramping-vus',
    stages: [
      { duration: '30s', target: 100 },
      { duration: '240s', target: 100 },
      { duration: '30s', target: 0 },
    ],
    fixedSleep: 0.1,
  },
  stress: {
    label: 'Stress (Berat - 10 menit, target ~60 req/s)',
    executor: 'ramping-arrival-rate',
    startRate: 2,
    timeUnit: '1s',
    preAllocatedVUs: 60,
    maxVUs: 250,
    stages: [
      { duration: '90s', target: 20 },
      { duration: '120s', target: 40 },
      { duration: '180s', target: 60 },
      { duration: '120s', target: 60 },
      { duration: '90s', target: 0 },
    ],
    fixedSleep: null,
  },
  spike: {
    label: 'Spike (Lonjakan ekstrem - target ~150 req/s mendadak)',
    executor: 'ramping-arrival-rate',
    startRate: 2,
    timeUnit: '1s',
    preAllocatedVUs: 80,
    maxVUs: 400,
    stages: [
      { duration: '15s', target: 5 },
      { duration: '10s', target: 150 },
      { duration: '40s', target: 150 },
      { duration: '15s', target: 5 },
      { duration: '20s', target: 0 },
    ],
    fixedSleep: null,
  },
  brutal: {
    label: 'Brutal (Maksimal - 600 VU paralel, sleep 0.1s)',
    executor: 'ramping-vus',
    stages: [
      { duration: '20s', target: 150 },
      { duration: '30s', target: 600 },
      { duration: '60s', target: 600 },
      { duration: '15s', target: 0 },
    ],
    fixedSleep: 0.1,
  },
  atom: {
    label: 'Bom Atom (1000 VU paralel, sleep 0.3-1.5s)',
    executor: 'ramping-vus',
    stages: [
      { duration: '20s', target: 300 },
      { duration: '30s', target: 1000 },
      { duration: '60s', target: 1000 },
      { duration: '15s', target: 0 },
    ],
    fixedSleep: null,
    sleepMin: 0.3,
    sleepMax: 1.5,
  },
  nuklir: {
    label: 'Bom Nuklir (1500 VU paralel, sleep 0.1-0.5s — Batas Aman Laptop)',
    executor: 'ramping-vus',
    stages: [
      { duration: '20s', target: 500 },
      { duration: '30s', target: 1500 },
      { duration: '60s', target: 1500 },
      { duration: '15s', target: 0 },
    ],
    fixedSleep: null,
    sleepMin: 0.1,
    sleepMax: 0.5,
  },
  cari_limit: {
    label: 'Cari Limit (VU ekstrim 5000 - murni cari titik jenuh server asli)',
    executor: 'ramping-vus',
    stages: [
      { duration: '30s', target: 1000 },
      { duration: '60s', target: 3000 },
      { duration: '60s', target: 5000 },
      { duration: '90s', target: 5000 },
      { duration: '30s', target: 0 },
    ],
    fixedSleep: 0.1,
  },
};

const activeProfile = PROFILES[PROFILE] || PROFILES.stress;

const thresholds = MODE === 'origin'
  ? {}
  : {
      http_req_duration: ['p(95)<3000', 'p(99)<5000'],
      http_req_failed: ['rate<0.5'], // Sekarang murni menghitung error 5xx & timeout (status 0)
    };

const USER_AGENTS = [
  'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
  'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36',
  'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:132.0) Gecko/20100101 Firefox/132.0',
  'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15',
  'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1',
  'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36',
];

const ACCEPT_LANGUAGES = ['en-US,en;q=0.9', 'id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7', 'en-GB,en;q=0.9'];

function humanHeaders() {
  return {
    'User-Agent': randomItem(USER_AGENTS),
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
    'Accept-Language': randomItem(ACCEPT_LANGUAGES),
    'Accept-Encoding': 'gzip, deflate, br',
    'Connection': 'keep-alive',
    'Upgrade-Insecure-Requests': '1',
    'Sec-Fetch-Dest': 'document',
    'Sec-Fetch-Mode': 'navigate',
    'Sec-Fetch-Site': randomItem(['none', 'same-origin']),
  };
}

function profileSleep(consecutiveBlocks) {
  if (activeProfile.fixedSleep !== null) {
    sleep(activeProfile.fixedSleep);
    return;
  }
  const backoffExtra = consecutiveBlocks > 0 ? Math.min(consecutiveBlocks * 2, 15) : 0;
  const sMin = activeProfile.sleepMin ?? 1;
  const sMax = activeProfile.sleepMax ?? 10;
  sleep(randomIntBetween(sMin, sMax) + Math.random() + backoffExtra);
}

function classifyResponse(res) {
  // 1. Koneksi putus / timeout (status 0)
  if (res.status === 0) {
    netTimeout0.add(1);
    blockRate.add(0);
    return 'timeout';
  }

  // 2. Origin server error (500-599) — dipisahkan agar 502 Cloudflare tidak dikira challenge
  if (res.status >= 500) {
    server5xx.add(1);
    blockRate.add(0);
    return 'server_error';
  }

  // 3. Blokir eksplisit WAF / Rate Limiter
  if (res.status === 403) { blocked403.add(1); blockRate.add(1); return 'blocked'; }
  if (res.status === 429) { blocked429.add(1); blockRate.add(1); return 'blocked'; }

  // 4. Deteksi halaman JS Challenge / Turnstile / Captcha (tanpa kata umum 'cloudflare')
  const body = (res.body || '').toLowerCase();
  const challengeSignals = [
    'checking your browser',
    'cf-challenge',
    'cf-turnstile',
    'challenges.cloudflare.com',
    'just a moment...',
    'enable javascript and cookies to continue',
  ];
  if (challengeSignals.some((sig) => body.includes(sig))) {
    challenged.add(1);
    blockRate.add(1);
    return 'challenged';
  }

  // 5. Benar-benar lolos ke aplikasi (200-399)
  if (res.status >= 200 && res.status < 400) {
    passed.add(1);
    blockRate.add(0);
    return 'passed';
  }

  return 'other';
}

// ───────────────────────────────────────────────────────────────
// SCENARIOS
// ───────────────────────────────────────────────────────────────
export const options = MODE === 'origin'
  ? {
      scenarios: {
        origin_isolation_check: {
          executor: 'per-vu-iterations',
          vus: 1,
          iterations: 1,
          maxDuration: '30s',
        },
      },
      summaryTrendStats: ['avg', 'min', 'med', 'max', 'p(90)', 'p(95)', 'p(99)'],
    }
  : {
      scenarios: {
        waf_ratelimit_audit: activeProfile.executor === 'ramping-vus'
          ? {
              executor: 'ramping-vus',
              stages: activeProfile.stages,
              gracefulRampDown: '10s',
            }
          : {
              executor: 'ramping-arrival-rate',
              startRate: activeProfile.startRate,
              timeUnit: activeProfile.timeUnit,
              preAllocatedVUs: activeProfile.preAllocatedVUs,
              maxVUs: activeProfile.maxVUs,
              stages: activeProfile.stages,
            },
      },
      thresholds,
      summaryTrendStats: ['avg', 'min', 'med', 'max', 'p(90)', 'p(95)', 'p(99)'],
    };

const testStart = Date.now();
let firstBlockRecorded = false;
let consecutiveBlocks = 0;

// ───────────────────────────────────────────────────────────────
// MAIN
// ───────────────────────────────────────────────────────────────
export default function () {
  if (MODE === 'origin') {
    runOriginIsolationCheck();
  } else {
    runRateLimitAudit();
  }
}

function runRateLimitAudit() {
  const path = randomItem(BROWSE_PATHS);
  const url = `${DOMAIN}${path}`;

  const res = http.get(url, {
    headers: humanHeaders(),
    tags: { mode: 'ratelimit', path },
    timeout: '10s',
  });

  const verdict = classifyResponse(res);

  if (verdict === 'blocked' || verdict === 'challenged') {
    if (!firstBlockRecorded) {
      firstBlockRecorded = true;
      timeToBlock.add(Date.now() - testStart);
    }
    consecutiveBlocks++;
  } else if (verdict === 'passed') {
    consecutiveBlocks = 0;
  }

  check(res, {
    'respons diterima server': (r) => r.status !== 0,
  });

  profileSleep(consecutiveBlocks);
}

function runOriginIsolationCheck() {
  if (!ORIGIN_IP) {
    console.error('ORIGIN_IP wajib diisi untuk MODE=origin. Contoh: -e ORIGIN_IP="1.2.3.4"');
    return;
  }

  const hostname = DOMAIN.replace(/^https?:\/\//, '').split('/')[0];
  let anyLeaked = false;

  for (const proto of ['http', 'https']) {
    const res = http.get(`${proto}://${ORIGIN_IP}/`, {
      headers: {
        ...humanHeaders(),
        Host: hostname,
      },
      tags: { mode: 'origin-check', proto },
      insecureSkipTLSVerify: true,
      timeout: '8s',
    });

    const leaked = res.status >= 200 && res.status < 400;
    if (leaked) {
      anyLeaked = true;
      originLeak.add(1);
      console.log(`⚠️  KEBOCORAN ORIGIN (${proto.toUpperCase()}): IP ${ORIGIN_IP} merespons langsung dengan status ${res.status}.`);
    } else {
      console.log(`✅ Port ${proto.toUpperCase()} origin terisolasi (status: ${res.status}).`);
    }
  }

  check(null, {
    'origin tidak bocor di HTTP maupun HTTPS': () => !anyLeaked,
  });
}

export function handleSummary(data) {
  return {
    stdout: textSummary(data),
    'waf-audit-summary.json': JSON.stringify(data, null, 2),
  };
}

function textSummary(data) {
  const m = data.metrics;
  const get = (name, field = 'count') => m[name]?.values?.[field] ?? 0;

  let out = '\n═══════════════════════════════════════════\n';
  out += '   WAF AUDIT SUMMARY\n';
  out += '═══════════════════════════════════════════\n';

  if (MODE === 'origin') {
    out += `Origin leak terdeteksi : ${get('origin_leak_detected') > 0 ? 'YA ⚠️' : 'TIDAK ✅'}\n`;
  } else {
    out += `Profil                 : ${activeProfile.label}\n`;
    out += `Request passed (2xx)   : ${get('waf_requests_passed')}\n`;
    out += `Blocked (403)          : ${get('waf_blocked_403')}\n`;
    out += `Blocked (429)          : ${get('waf_blocked_429')}\n`;
    out += `Challenge terdeteksi   : ${get('waf_challenge_detected')}\n`;
    out += `Server error (5xx)     : ${get('origin_server_error_5xx')}\n`;
    out += `Timeout / Conn err (0) : ${get('client_timeout_or_conn_err')}\n`;
    const ttb = m['waf_time_to_first_block']?.values?.avg;
    out += `Waktu sampai block ke-1: ${ttb ? (ttb / 1000).toFixed(1) + ' detik' : 'tidak terpicu selama test'}\n`;
    const br = m['waf_block_rate']?.values?.rate;
    out += `Block rate keseluruhan : ${br ? (br * 100).toFixed(1) + '%' : '0%'}\n`;

    out += '───────────────────────────────────────────\n';
    out += '   NFR / PERFORMANCE (metric bawaan k6)\n';
    out += '───────────────────────────────────────────\n';
    const rps = m['http_reqs']?.values?.rate;
    out += `Throughput             : ${rps ? rps.toFixed(2) + ' req/s' : '-'}\n`;
    out += `Total request          : ${get('http_reqs')}\n`;
    const d = m['http_req_duration']?.values;
    const n = (v) => (typeof v === 'number' ? v.toFixed(0) + 'ms' : '-');
    if (d) {
      out += `Latency avg / min / max: ${n(d.avg)} / ${n(d.min)} / ${n(d.max)}\n`;
      out += `Latency p90 / p95 / p99: ${n(d['p(90)'])} / ${n(d['p(95)'])} / ${n(d['p(99)'])}\n`;
    }
    const failRate = m['http_req_failed']?.values?.rate;
    out += `Server/Conn error rate : ${failRate != null ? (failRate * 100).toFixed(2) + '%' : '-'}\n`;
    const vmax = m['vus_max']?.values?.value ?? m['vus_max']?.values?.max;
    out += `Peak VUs               : ${vmax ?? activeProfile.stages.reduce((a, s) => Math.max(a, s.target), 0)}\n`;
    const dataRecv = m['data_received']?.values?.count;
    const dataSent = m['data_sent']?.values?.count;
    if (dataRecv != null) out += `Data received          : ${(dataRecv / 1024 / 1024).toFixed(2)} MB\n`;
    if (dataSent != null) out += `Data sent              : ${(dataSent / 1024 / 1024).toFixed(2)} MB\n`;
  }

  out += '═══════════════════════════════════════════\n';
  return out;
}