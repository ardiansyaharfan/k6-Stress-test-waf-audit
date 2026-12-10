#!/usr/bin/env python3
"""
tui-launcher.py — Launcher lintas platform untuk K6 Performance, Stress & WAF Audit.

Didesain agar berjalan di semua distro Linux (termasuk Void Linux), macOS, dan
Windows tanpa dependensi eksternal selain Python 3.8+ dan k6.

Jalankan:
    python3 tui-launcher.py
    ./start-tui.sh            # Linux/macOS
    start-tui.bat             # Windows
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import sys
import textwrap
from contextlib import contextmanager
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent
IS_WINDOWS = os.name == "nt"
PYTHON = sys.executable or "python3"

# ───────────────────────────────────────────────────────────────
# WARNA & GLYPH TERMINAL
# ───────────────────────────────────────────────────────────────
USE_COLOR = (
    sys.stdout.isatty()
    and os.environ.get("NO_COLOR") is None
    and os.environ.get("TERM", "") != "dumb"
)

RESET = "\033[0m"
C = {
    "reset": RESET,
    "bold": "\033[1m",
    "dim": "\033[2m",
    "red": "\033[31m",
    "green": "\033[32m",
    "yellow": "\033[33m",
    "blue": "\033[34m",
    "magenta": "\033[35m",
    "cyan": "\033[36m",
    "white": "\033[37m",
    "gray": "\033[90m",
    "selected": "\033[30;46m",  # teks hitam, latar cyan
}

try:
    USE_UNICODE = "utf" in (sys.stdout.encoding or "").lower()
except Exception:  # pragma: no cover
    USE_UNICODE = False

G = {
    "tl": "╔" if USE_UNICODE else "+",
    "tr": "╗" if USE_UNICODE else "+",
    "bl": "╚" if USE_UNICODE else "+",
    "br": "╝" if USE_UNICODE else "+",
    "h": "═" if USE_UNICODE else "-",
    "v": "║" if USE_UNICODE else "|",
    "arrow": "❯" if USE_UNICODE else ">",
}


def paint(text: str, color: str) -> str:
    if not USE_COLOR:
        return text
    return f"{C.get(color, '')}{text}{RESET}"


def term_width(default: int = 80) -> int:
    try:
        return shutil.get_terminal_size((default, 24)).columns
    except Exception:  # pragma: no cover
        return default


def clear_screen() -> None:
    if sys.stdout.isatty():
        sys.stdout.write("\033[2J\033[H")
        sys.stdout.flush()


def show_cursor() -> None:
    if sys.stdout.isatty():
        sys.stdout.write("\033[?25h")
        sys.stdout.flush()


def hide_cursor() -> None:
    if sys.stdout.isatty():
        sys.stdout.write("\033[?25l")
        sys.stdout.flush()


# ───────────────────────────────────────────────────────────────
# INPUT KEYBOARD (PANAH / ENTER / ESC)
# ───────────────────────────────────────────────────────────────
@contextmanager
def cbreak_mode():
    """Mode baca per-tombol tanpa mem-flush input yang sudah menunggu."""
    if IS_WINDOWS or not sys.stdin.isatty():
        yield
        return

    import termios

    fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(fd)
    new_settings = termios.tcgetattr(fd)
    new_settings[3] &= ~(termios.ECHO | termios.ICANON | termios.IEXTEN | termios.ISIG)
    new_settings[6][termios.VMIN] = 1
    new_settings[6][termios.VTIME] = 0
    termios.tcsetattr(fd, termios.TCSANOW, new_settings)
    try:
        yield
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)


def read_key() -> str:
    """Baca satu tombol. Return: up/down/enter/esc/digit:N/char:x/ctrl-c/other."""
    if not sys.stdin.isatty():
        return "other"

    if IS_WINDOWS:
        import msvcrt  # type: ignore[import-not-found]

        ch = msvcrt.getwch()
        if ch in ("\x00", "\xe0"):
            ch2 = msvcrt.getwch()
            return {"H": "up", "P": "down", "K": "left", "M": "right"}.get(ch2, "other")
        if ch in ("\r", "\n"):
            return "enter"
        if ch == "\x1b":
            return "esc"
        if ch == "\x03":
            return "ctrl-c"
        if ch.isdigit():
            return f"digit:{ch}"
        return f"char:{ch.lower()}"

    import select

    fd = sys.stdin.fileno()
    first = os.read(fd, 1).decode("utf-8", "ignore")
    if first == "\x1b":
        ready, _, _ = select.select([fd], [], [], 0.05)
        if not ready:
            return "esc"
        seq = os.read(fd, 2).decode("utf-8", "ignore")
        return {"[A": "up", "[B": "down", "[C": "right", "[D": "left",
                "OA": "up", "OB": "down", "OC": "right", "OD": "left"}.get(seq, "other")
    if first in ("\r", "\n"):
        return "enter"
    if first == "\x03":
        return "ctrl-c"
    if first == "\x04":
        return "ctrl-d"
    if first.isdigit():
        return f"digit:{first}"
    return f"char:{first.lower()}"


# ───────────────────────────────────────────────────────────────
# MENU
# ───────────────────────────────────────────────────────────────
MAIN_ITEMS = [
    {
        "tag": "NFR",
        "title": "Web Stress Test — NFR 100 VU",
        "desc": "Menguji URL eksternal dengan profil nfr100: 100 Virtual User, sleep 0.1s, "
                "durasi ±5 menit. Setelah selesai, dashboard HTML NFR dibuat otomatis.",
        "action": "nfr",
    },
    {
        "tag": "BRUTAL",
        "title": "Brutal Stress Test — 600 VU",
        "desc": "Menggempur target dengan profil brutal (600 VU paralel, sleep 0.1s) untuk "
                "melihat titik jenuh server, rasio HTTP 5xx, dan timeout.",
        "action": "brutal",
    },
    {
        "tag": "WAF",
        "title": "WAF Rate-Limit & Bot Detection Audit",
        "desc": "Mengukur seberapa cepat WAF memblokir trafik (403/429/challenge) memakai "
                "rotasi User-Agent browser. Tersedia 8 profil: smoke sampai cari_limit.",
        "action": "waf",
    },
    {
        "tag": "ORIGIN",
        "title": "Origin Server Isolation Check",
        "desc": "Menembak IP asli server dengan header Host domain untuk memastikan origin "
                "tidak bisa diakses langsung tanpa melewati WAF/CDN.",
        "action": "origin",
    },
    {
        "tag": "SETUP",
        "title": "Cek & Pasang Dependensi",
        "desc": "Memeriksa k6 dan Python 3, menampilkan perintah instalasi sesuai distro, "
                "dan menjalankan install-deps.sh bila tersedia.",
        "action": "setup",
    },
    {
        "tag": "EXIT",
        "title": "Keluar dari Program",
        "desc": "Menutup K6 Interactive TUI Launcher.",
        "action": "exit",
    },
]

PROFILES = [
    ("smoke", "Smoke  — 30 detik, target ~5 req/s, maks 30 VU"),
    ("load", "Load   — 2 menit, target ~20 req/s, maks 80 VU"),
    ("stress", "Stress — 10 menit, target ~60 req/s, maks 250 VU [Default]"),
    ("spike", "Spike  — lonjakan ekstrem ~150 req/s, maks 400 VU"),
    ("brutal", "Brutal — 600 VU paralel, sleep tetap 0.1s"),
    ("atom", "Bom Atom — 1000 VU paralel, sleep 0.3–1.5s"),
    ("nuklir", "Bom Nuklir — 1500 VU paralel, sleep 0.1–0.5s [batas aman laptop]"),
    ("cari_limit", "Cari Limit — 5000 VU, murni mencari titik jenuh [RISIKO: berat]"),
]


def _box_width() -> int:
    return max(60, min(term_width() - 4, 84))


def _box_top(width: int) -> str:
    return "  " + G["tl"] + G["h"] * width + G["tr"]


def _box_bottom(width: int) -> str:
    return "  " + G["bl"] + G["h"] * width + G["br"]


def _box_row(text: str, width: int) -> str:
    return "  " + G["v"] + " " + text[: width - 2].ljust(width - 2) + " " + G["v"]


def _box_mid(width: int) -> str:
    return "  " + G["v"] + " " + ("─" if USE_UNICODE else "-") * (width - 2) + " " + G["v"]


def render_menu(items, selected: int, title: str, subtitle: str = "") -> None:
    clear_screen()
    width = _box_width()
    print(paint(_box_top(width), "cyan"))
    print(paint(_box_row(title.center(width - 2), width), "cyan"))
    if subtitle:
        print(paint(_box_row(subtitle.center(width - 2), width), "gray"))
    print(paint(_box_bottom(width), "cyan"))
    print()

    for index, item in enumerate(items):
        tag = f"[{item['tag']}]"
        label = f"{tag:<10} {item['title']}"
        prefix = f"{G['arrow']} " if index == selected else "  "
        row = _box_row(f"{prefix}{label}", width)
        print(paint(row, "selected" if index == selected else "white"))
    print()

    desc_text = items[selected]["desc"]
    wrap_width = max(40, width - 6)
    desc_lines = textwrap.wrap(desc_text, width=wrap_width) or [""]

    print(paint(_box_top(width), "gray"))
    print(paint(_box_row("DETAIL SKENARIO TERPILIH", width), "gray"))
    print(paint(_box_mid(width), "gray"))
    for line in desc_lines:
        print(paint(_box_row(line, width), "white"))
    print(paint(_box_bottom(width), "gray"))
    print()
    print(paint("   Kontrol: [↑/↓] Navigasi   [Enter] Jalankan   [Esc] Keluar", "gray"))
    k6 = k6_path()
    k6_status = k6 if k6 else "TIDAK DITEMUKAN — buka menu SETUP"
    print(paint(f"   k6: {k6_status}", "gray"))


def select_menu(items, title: str, subtitle: str = "", start: int = 0):
    """Kembalikan indeks terpilih, atau None bila dibatalkan."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return _select_menu_line(items, title)

    index = max(0, min(start, len(items) - 1))
    hide_cursor()
    try:
        with cbreak_mode():
            while True:
                render_menu(items, index, title, subtitle)
                key = read_key()
                if key == "up":
                    index = (index - 1 + len(items)) % len(items)
                elif key == "down":
                    index = (index + 1) % len(items)
                elif key == "enter":
                    return index
                elif key == "esc":
                    return None
                elif key == "ctrl-c":
                    raise KeyboardInterrupt
                elif key.startswith("digit:"):
                    number = int(key.split(":", 1)[1])
                    if 1 <= number <= len(items):
                        return number - 1
    finally:
        show_cursor()


def _select_menu_line(items, title: str):
    print()
    print(title)
    for number, item in enumerate(items, start=1):
        print(f"  {number}. [{item['tag']}] {item['title']}")
    while True:
        try:
            raw = input("Pilih nomor (Enter batal): ").strip()
        except EOFError:
            return None
        if not raw:
            return None
        if raw.isdigit() and 1 <= int(raw) <= len(items):
            return int(raw) - 1
        print("Nomor tidak valid.")


def choose_profile():
    items = [
        {"tag": f"{index + 1}", "title": label, "desc": "Profil intensitas untuk WAF Rate-Limit Audit."}
        for index, (_, label) in enumerate(PROFILES)
    ]
    selected = select_menu(
        items,
        title="PILIH PROFIL INTENSITAS — WAF RATE-LIMIT AUDIT",
        subtitle="Gunakan ↑/↓, angka 1–8, Enter untuk konfirmasi, Esc untuk batal",
        start=2,
    )
    if selected is None:
        return None
    return PROFILES[selected][0]


# ───────────────────────────────────────────────────────────────
# UTILITAS
# ───────────────────────────────────────────────────────────────
def prompt(text: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    try:
        raw = input(f"{text}{suffix}: ").strip()
    except EOFError:
        return ""
    return raw or default


def prompt_url(label: str = "Masukkan URL target") -> str:
    while True:
        raw = prompt(label, "https://example.com")
        if not raw:
            return ""
        if not re.match(r"^https?://", raw, re.I):
            raw = "https://" + raw
        return raw.rstrip("/")


def k6_path():
    found = shutil.which("k6")
    if found:
        return found
    # install-deps.sh memasang fallback binary di sini.
    local_k6 = Path.home() / ".local" / "bin" / "k6"
    if local_k6.is_file() and os.access(local_k6, os.X_OK):
        return str(local_k6)
    return None


def ensure_k6():
    path = k6_path()
    if path:
        return path
    print()
    print(paint("[!] k6 tidak ditemukan di PATH.", "red"))
    print("    Void Linux   : sudo xbps-install -Sy k6")
    print("    Debian/Ubuntu: sudo apt install k6")
    print("    Fedora       : sudo dnf install k6")
    print("    Arch         : sudo pacman -S k6")
    print("    Alpine       : sudo apk add k6")
    print("    macOS        : brew install k6")
    print("    Windows      : winget install k6  /  choco install k6")
    print("    Semua distro : ./install-deps.sh  (fallback binary resmi k6)")
    print("    Manual       : https://grafana.com/docs/k6/latest/set-up/install-k6/")
    return None


def run_command(cmd, env=None) -> int:
    printable = " ".join(shlex.quote(str(part)) for part in cmd)
    print()
    print(paint(f"$ {printable}", "cyan"))
    print()
    sys.stdout.flush()
    try:
        return subprocess.run(cmd, cwd=str(ROOT), env=env).returncode
    except FileNotFoundError:
        print(paint(f"[!] Perintah tidak ditemukan: {cmd[0]}", "red"))
        return 127
    except KeyboardInterrupt:
        print()
        print(paint("[!] Dibatalkan oleh pengguna.", "yellow"))
        return 130


def open_report(path: Path) -> None:
    if not path.exists():
        return
    print(paint(f"[✓] Laporan: {path}", "green"))
    try:
        if IS_WINDOWS:
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            for opener in ("xdg-open", "gio", "wslview"):
                if shutil.which(opener):
                    args = [opener, "open", str(path)] if opener == "gio" else [opener, str(path)]
                    subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    return
            print(paint("[i] Tidak ada xdg-open/gio/wslview; buka file HTML secara manual.", "yellow"))
    except Exception as exc:  # pragma: no cover
        print(paint(f"[i] Gagal membuka browser otomatis: {exc}", "yellow"))


def pause() -> None:
    if not sys.stdin.isatty():
        return
    try:
        input("\nTekan Enter untuk kembali ke menu utama...")
    except EOFError:
        pass


def remove_file(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    except OSError as exc:
        print(paint(f"[i] Tidak bisa menghapus {path.name}: {exc}", "yellow"))


def generate_report(mode: str, profile: str, domain: str) -> None:
    summary = ROOT / "waf-summary.json"
    generator = ROOT / "generate_waf_dashboard.py"
    if not summary.exists():
        print()
        print(paint("[!] waf-summary.json tidak terbentuk. k6 mungkin gagal sebelum mengirim request.", "red"))
        return
    if not generator.exists():
        print(paint("[!] generate_waf_dashboard.py tidak ditemukan.", "red"))
        return

    env = os.environ.copy()
    env["WAF_MODE"] = mode
    env["WAF_PROFILE"] = profile
    env["WAF_DOMAIN"] = domain

    print()
    print(paint("Membuat dashboard HTML...", "cyan"))
    code = run_command([PYTHON, str(generator)], env=env)
    if code != 0:
        print(paint(f"[!] Generator dashboard keluar dengan kode {code}.", "red"))
        return
    open_report(ROOT / "waf-audit-dashboard.html")


def run_audit(mode: str, profile: str, domain: str, origin_ip: Optional[str] = None) -> None:
    k6 = ensure_k6()
    if not k6:
        pause()
        return

    script = ROOT / "waf-audit.js"
    if not script.exists():
        print(paint(f"[!] Skrip tidak ditemukan: {script}", "red"))
        pause()
        return

    remove_file(ROOT / "waf-summary.json")
    remove_file(ROOT / "waf-audit-summary.json")

    env = os.environ.copy()
    env["WAF_MODE"] = mode
    env["WAF_PROFILE"] = profile
    env["WAF_DOMAIN"] = domain

    cmd = [k6, "run"]
    if mode == "origin":
        cmd += [
            "-e", "MODE=origin",
            "-e", f"DOMAIN={domain}",
            "-e", f"ORIGIN_IP={origin_ip or ''}",
        ]
    else:
        cmd += [
            "-e", "MODE=ratelimit",
            "-e", f"PROFILE={profile}",
            "-e", f"DOMAIN={domain}",
        ]
    cmd += ["--summary-export=waf-summary.json", str(script)]

    print()
    print(paint(f"Target : {domain}", "white"))
    print(paint(f"Mode   : {mode}   Profil: {profile}", "white"))
    if mode == "origin":
        print(paint(f"Origin : {origin_ip}", "white"))
    print()
    sys.stdout.flush()

    code = run_command(cmd, env=env)
    if code not in (0, 99):
        # k6 memakai exit code 99 saat threshold terlampaui; summary tetap valid.
        print(paint(f"[!] k6 keluar dengan kode {code}.", "yellow"))

    generate_report(mode, profile, domain)
    pause()


# ───────────────────────────────────────────────────────────────
# AKSI MENU
# ───────────────────────────────────────────────────────────────
def action_nfr() -> None:
    url = prompt_url("Masukkan URL target uji NFR")
    if url:
        run_audit("ratelimit", "nfr100", url)


def action_brutal() -> None:
    url = prompt_url("Masukkan URL target Brutal Stress")
    if not url:
        return
    confirm = prompt("Test ini membuka 600 VU. Ketik YA untuk lanjut", "TIDAK")
    if confirm.strip().upper() not in ("YA", "Y", "YES"):
        print("Dibatalkan.")
        pause()
        return
    run_audit("ratelimit", "brutal", url)


def action_waf() -> None:
    url = prompt_url("Masukkan domain/URL web milikmu")
    if not url:
        return
    profile = choose_profile()
    if not profile:
        print("Dibatalkan.")
        pause()
        return
    run_audit("ratelimit", profile, url)


def action_origin() -> None:
    url = prompt_url("Masukkan domain web (contoh: https://domainmu.com)")
    if not url:
        return
    ip = prompt("Masukkan IP asli server/VPS")
    if not ip:
        print(paint("IP origin wajib diisi.", "red"))
        pause()
        return
    run_audit("origin", "-", url, origin_ip=ip)


def action_setup() -> None:
    clear_screen()
    print(paint("═══ STATUS DEPENDENSI ═══", "cyan"))
    print()
    print(f"Python : {sys.version.split()[0]}  ({PYTHON})")

    k6 = k6_path()
    if k6:
        try:
            version = subprocess.run(
                [k6, "version"], capture_output=True, text=True, timeout=10
            ).stdout.strip()
        except Exception:
            version = ""
        print(f"k6     : {k6} {version}")
    else:
        print(paint("k6     : TIDAK DITEMUKAN", "red"))

    print()
    print("Instalasi cepat:")
    print("  Void Linux   : sudo xbps-install -Sy k6 python3")
    print("  Debian/Ubuntu: sudo apt update && sudo apt install -y k6 python3")
    print("  Fedora       : sudo dnf install -y k6 python3")
    print("  Arch/Manjaro : sudo pacman -Sy --noconfirm k6 python")
    print("  openSUSE     : sudo zypper install -y k6 python3")
    print("  Alpine       : sudo apk add k6 python3")
    print("  Gentoo       : sudo emerge net-analyzer/k6 dev-lang/python")
    print("  macOS        : brew install k6 python@3")
    print("  Windows      : winget install k6  /  choco install k6")
    print("  Fallback     : ./install-deps.sh  (unduh binary resmi k6)")
    print()

    installer = ROOT / "install-deps.sh"
    if not IS_WINDOWS and installer.exists():
        answer = prompt("Jalankan install-deps.sh sekarang? (y/N)", "N")
        if answer.strip().lower() in ("y", "ya", "yes"):
            run_command(["bash", str(installer)])
        else:
            print("Dilewati.")
    pause()


def dispatch(action: str) -> bool:
    """Jalankan aksi. Return False untuk keluar."""
    if action == "exit":
        return False
    if action == "nfr":
        action_nfr()
    elif action == "brutal":
        action_brutal()
    elif action == "waf":
        action_waf()
    elif action == "origin":
        action_origin()
    elif action == "setup":
        action_setup()
    return True


# ───────────────────────────────────────────────────────────────
# MAIN
# ───────────────────────────────────────────────────────────────
def line_mode() -> int:
    print("K6 Performance, Stress & WAF Audit Suite")
    print("Mode non-interaktif (stdin/stdout bukan terminal).")
    while True:
        print()
        for number, item in enumerate(MAIN_ITEMS, start=1):
            print(f"  {number}. [{item['tag']}] {item['title']}")
        try:
            raw = input("Pilih nomor (q untuk keluar): ").strip().lower()
        except EOFError:
            return 0
        if raw in ("q", "quit", "exit"):
            return 0
        if not raw.isdigit() or not (1 <= int(raw) <= len(MAIN_ITEMS)):
            print("Pilihan tidak valid.")
            continue
        if not dispatch(MAIN_ITEMS[int(raw) - 1]["action"]):
            return 0


def main() -> int:
    try:
        os.chdir(ROOT)
    except OSError:
        pass

    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return line_mode()

    try:
        while True:
            choice = select_menu(
                MAIN_ITEMS,
                title="K6 PERFORMANCE, STRESS & WAF AUDIT TUI SUITE",
                subtitle="Gunakan panah [↑/↓] untuk memilih • [Enter] Eksekusi",
            )
            if choice is None:
                return 0
            if not dispatch(MAIN_ITEMS[choice]["action"]):
                return 0
    except KeyboardInterrupt:
        return 130
    finally:
        show_cursor()
        clear_screen()


if __name__ == "__main__":
    sys.exit(main())
