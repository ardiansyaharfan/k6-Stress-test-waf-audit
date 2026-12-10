#!/usr/bin/env bash
# install-deps.sh — pasang k6 + Python 3 di berbagai distro Linux (termasuk Void),
# macOS, atau fallback ke binary resmi k6 dari GitHub.
#
# Pemakaian:
#   ./install-deps.sh          # cek lalu pasang yang belum ada
#   ./install-deps.sh --check  # hanya tampilkan status, tanpa mengubah sistem

set -u

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || exit 1
cd "$SCRIPT_DIR" || exit 1

CHECK_ONLY=0
if [ "${1:-}" = "--check" ] || [ "${1:-}" = "-c" ]; then
    CHECK_ONLY=1
fi

info() { printf '%s\n' "$*"; }
warn() { printf '[!] %s\n' "$*" >&2; }
ok()   { printf '[✓] %s\n' "$*"; }

have() { command -v "$1" >/dev/null 2>&1; }

run_root() {
    if [ "$(id -u)" -eq 0 ]; then
        "$@"
    elif have sudo; then
        sudo "$@"
    elif have doas; then
        doas "$@"
    else
        warn "Butuh hak root (sudo/doas) untuk: $*"
        return 1
    fi
}

# ───────────────────────────────────────────────────────────────
# DETEKSI DISTRO
# ───────────────────────────────────────────────────────────────
OS_NAME=$(uname -s 2>/dev/null || echo unknown)
ARCH_RAW=$(uname -m 2>/dev/null || echo unknown)

ID=""
ID_LIKE=""
if [ -r /etc/os-release ]; then
    # shellcheck disable=SC1091
    . /etc/os-release
fi

distro_family() {
    case "${ID:-}" in
        void) echo void ;;
        debian|ubuntu|linuxmint|pop|raspbian|neon|elementary|kali) echo debian ;;
        fedora|rhel|centos|rocky|almalinux|ol|amzn) echo fedora ;;
        arch|manjaro|endeavouros|garuda|artix) echo arch ;;
        opensuse*|suse*) echo suse ;;
        alpine) echo alpine ;;
        gentoo) echo gentoo ;;
        *)
            case " ${ID_LIKE:-} " in
                *debian*|*ubuntu*) echo debian ;;
                *fedora*|*rhel*) echo fedora ;;
                *arch*) echo arch ;;
                *suse*) echo suse ;;
                *) echo unknown ;;
            esac
            ;;
    esac
}

FAMILY=$(distro_family)

case "$FAMILY" in
    void)    K6_PKG="k6";             PY_PKG="python3" ;;
    debian)  K6_PKG="k6";             PY_PKG="python3" ;;
    fedora)  K6_PKG="k6";             PY_PKG="python3" ;;
    arch)    K6_PKG="k6";             PY_PKG="python" ;;
    suse)    K6_PKG="k6";             PY_PKG="python3" ;;
    alpine)  K6_PKG="k6";             PY_PKG="python3" ;;
    gentoo)  K6_PKG="net-analyzer/k6"; PY_PKG="dev-lang/python" ;;
    *)       K6_PKG="k6";             PY_PKG="python3" ;;
esac

install_pkgs() {
    case "$FAMILY" in
        void)
            run_root xbps-install -Sy "$@"
            ;;
        debian)
            run_root apt-get update || true
            run_root env DEBIAN_FRONTEND=noninteractive apt-get install -y "$@"
            ;;
        fedora)
            run_root dnf install -y "$@"
            ;;
        arch)
            run_root pacman -Sy --noconfirm "$@"
            ;;
        suse)
            run_root zypper --non-interactive install "$@"
            ;;
        alpine)
            run_root apk add --no-cache "$@"
            ;;
        gentoo)
            run_root emerge --ask=n "$@"
            ;;
        *)
            return 1
            ;;
    esac
}

print_manual_instructions() {
    cat <<'EOF'

Instal manual sesuai distro:
  Void Linux   : sudo xbps-install -Sy k6 python3
  Debian/Ubuntu: sudo apt update && sudo apt install -y k6 python3
  Fedora       : sudo dnf install -y k6 python3
  Arch/Manjaro : sudo pacman -Sy --noconfirm k6 python
  openSUSE     : sudo zypper install -y k6 python3
  Alpine       : sudo apk add k6 python3
  Gentoo       : sudo emerge net-analyzer/k6 dev-lang/python
  macOS        : brew install k6 python@3

Dokumentasi k6: https://grafana.com/docs/k6/latest/set-up/install-k6/
EOF
}

# ───────────────────────────────────────────────────────────────
# STATUS AWAL
# ───────────────────────────────────────────────────────────────
# Kalau k6 sudah pernah dipasang oleh fallback binary, ikutkan foldernya.
if ! have k6 && [ -x "$HOME/.local/bin/k6" ]; then
    PATH="$HOME/.local/bin:$PATH"
    export PATH
fi

info "Sistem : ${PRETTY_NAME:-$OS_NAME} (${ARCH_RAW})"
info "Distro : ${FAMILY}"
info ""

PY_OK=0
K6_OK=0

if have python3; then
    PY_OK=1
    ok "Python 3 ditemukan: $(python3 --version 2>&1)"
else
    warn "Python 3 belum terpasang."
fi

if have k6; then
    K6_OK=1
    ok "k6 ditemukan: $(k6 version 2>&1 | head -n 1)"
else
    warn "k6 belum terpasang."
fi

if [ "$CHECK_ONLY" -eq 1 ]; then
    info ""
    if [ "$PY_OK" -eq 1 ] && [ "$K6_OK" -eq 1 ]; then
        ok "Semua dependensi siap."
        exit 0
    fi
    print_manual_instructions
    exit 1
fi

# ───────────────────────────────────────────────────────────────
# PASANG PYTHON
# ───────────────────────────────────────────────────────────────
if [ "$PY_OK" -eq 0 ]; then
    if [ "$OS_NAME" = "Darwin" ]; then
        if have brew; then
            info "Memasang Python lewat Homebrew..."
            brew install python@3 && PY_OK=1
        else
            warn "Homebrew tidak ditemukan. Pasang Python manual dari python.org."
        fi
    else
        info "Memasang Python (${PY_PKG}) lewat paket distro..."
        if install_pkgs "$PY_PKG"; then
            hash -r 2>/dev/null || true
            have python3 && PY_OK=1
        fi
    fi
    if [ "$PY_OK" -eq 1 ]; then
        ok "Python 3 terpasang: $(python3 --version 2>&1)"
    else
        warn "Python 3 masih belum tersedia."
    fi
fi

# ───────────────────────────────────────────────────────────────
# PASANG K6
# ───────────────────────────────────────────────────────────────
if [ "$K6_OK" -eq 0 ]; then
    if [ "$OS_NAME" = "Darwin" ]; then
        if have brew; then
            info "Memasang k6 lewat Homebrew..."
            brew install k6 && K6_OK=1
        else
            warn "Homebrew tidak ditemukan."
        fi
    else
        info "Mencoba memasang k6 (${K6_PKG}) dari repo distro..."
        if install_pkgs "$K6_PKG"; then
            hash -r 2>/dev/null || true
            have k6 && K6_OK=1
        fi
        if [ "$K6_OK" -eq 0 ]; then
            info "Paket k6 tidak tersedia di repo distro — memakai binary resmi."
        fi
    fi
fi

# ───────────────────────────────────────────────────────────────
# FALLBACK: BINARY RESMI K6 (LINUX)
# ───────────────────────────────────────────────────────────────
download_file() {
    url=$1
    out=$2
    if have curl; then
        curl -fL --retry 2 --connect-timeout 15 "$url" -o "$out"
    elif have wget; then
        wget -O "$out" "$url"
    else
        return 1
    fi
}

fetch_text() {
    url=$1
    if have curl; then
        curl -fsSL --retry 2 --connect-timeout 15 "$url"
    elif have wget; then
        wget -qO- "$url"
    else
        return 1
    fi
}

install_k6_binary() {
    [ "$OS_NAME" = "Linux" ] || return 1

    case "$ARCH_RAW" in
        x86_64|amd64)   ARCH="amd64" ;;
        aarch64|arm64)  ARCH="arm64" ;;
        armv7l|armv7)   ARCH="armv7" ;;
        i386|i686)      ARCH="386" ;;
        *)
            warn "Arsitektur ${ARCH_RAW} belum didukung binary resmi k6."
            return 1
            ;;
    esac

    if ! have curl && ! have wget; then
        info "Memasang curl untuk mengunduh k6..."
        install_pkgs curl ca-certificates || true
        hash -r 2>/dev/null || true
    fi
    if ! have curl && ! have wget; then
        warn "curl/wget tidak tersedia; tidak bisa mengunduh binary k6."
        return 1
    fi

    info "Mengambil versi k6 terbaru dari GitHub..."
    api_json=$(fetch_text "https://api.github.com/repos/grafana/k6/releases/latest" || true)
    version=$(printf '%s\n' "$api_json" \
        | sed -n 's/.*"tag_name"[[:space:]]*:[[:space:]]*"v\{0,1\}\([^"]*\)".*/\1/p' \
        | head -n 1)

    if [ -z "$version" ]; then
        warn "Gagal mendeteksi versi k6 terbaru (API GitHub tidak bisa diakses)."
        warn "Unduh manual dari: https://github.com/grafana/k6/releases/latest"
        return 1
    fi

    asset_url="https://github.com/grafana/k6/releases/download/v${version}/k6-v${version}-linux-${ARCH}.tar.gz"
    tmpdir=$(mktemp -d 2>/dev/null || mktemp -d -t k6-install)

    info "Mengunduh: $asset_url"
    if ! download_file "$asset_url" "$tmpdir/k6.tar.gz"; then
        warn "Gagal mengunduh binary k6."
        rm -rf "$tmpdir"
        return 1
    fi

    if ! tar -xzf "$tmpdir/k6.tar.gz" -C "$tmpdir"; then
        warn "Gagal mengekstrak arsip k6."
        rm -rf "$tmpdir"
        return 1
    fi

    binary=$(find "$tmpdir" -type f -name k6 | head -n 1)
    if [ -z "$binary" ]; then
        warn "Binary k6 tidak ditemukan di dalam arsip."
        rm -rf "$tmpdir"
        return 1
    fi

    dest="${K6_INSTALL_DIR:-$HOME/.local/bin}"
    mkdir -p "$dest" || {
        rm -rf "$tmpdir"
        return 1
    }
    cp "$binary" "$dest/k6" && chmod 0755 "$dest/k6" || {
        rm -rf "$tmpdir"
        return 1
    }
    rm -rf "$tmpdir"

    if "$dest/k6" version >/dev/null 2>&1; then
        ok "k6 v${version} terpasang di $dest/k6"
        K6_OK=1
    else
        warn "k6 terunduh tetapi gagal dijalankan (kemungkinan tidak kompatibel dengan libc sistem)."
        return 1
    fi

    case ":${PATH}:" in
        *":$dest:"*) ;;
        *)
            # Dipakai agar ringkasan di bawah langsung mendeteksi k6.
            PATH="$dest:$PATH"
            export PATH
            warn "Folder $dest belum ada di PATH shell Anda. Tambahkan baris ini ke ~/.profile:"
            printf '    export PATH="%s:$PATH"\n' "$dest"
            ;;
    esac
}

if [ "$K6_OK" -eq 0 ] && [ "$OS_NAME" = "Linux" ]; then
    if install_k6_binary; then
        :
    else
        warn "Instalasi otomatis k6 gagal."
    fi
fi

# ───────────────────────────────────────────────────────────────
# RINGKASAN
# ───────────────────────────────────────────────────────────────
info ""
info "──────────────────────────────────────────────"
if have python3; then
    ok "Python: $(python3 --version 2>&1)"
else
    warn "Python: belum tersedia"
fi

if have k6; then
    ok "k6    : $(k6 version 2>&1 | head -n 1)"
elif [ -x "$HOME/.local/bin/k6" ]; then
    ok "k6    : $($HOME/.local/bin/k6 version 2>&1 | head -n 1)"
    warn "Tambahkan $HOME/.local/bin ke PATH agar perintah 'k6' dikenali."
else
    warn "k6    : belum tersedia"
fi
info "──────────────────────────────────────────────"

if have python3 && { have k6 || [ -x "$HOME/.local/bin/k6" ]; }; then
    ok "Siap. Jalankan: ./start-tui.sh"
    exit 0
fi

print_manual_instructions
exit 1
