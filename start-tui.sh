#!/usr/bin/env sh
# Entry point lintas distro Linux / macOS.
# Jalankan dari mana saja: ./start-tui.sh

set -u

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd) || exit 1
cd "$SCRIPT_DIR" || exit 1

if [ -n "${PYTHON:-}" ]; then
    PYTHON_BIN=$PYTHON
elif command -v python3 >/dev/null 2>&1; then
    PYTHON_BIN=python3
else
    PYTHON_BIN=python
fi

if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
    cat <<'EOF'
[!] Python 3 tidak ditemukan.

Void Linux   : sudo xbps-install -Sy python3
Debian/Ubuntu: sudo apt update && sudo apt install -y python3
Fedora       : sudo dnf install -y python3
Arch         : sudo pacman -S python
Alpine       : sudo apk add python3
openSUSE     : sudo zypper install python3

Atau jalankan: ./install-deps.sh
EOF
    exit 1
fi

exec "$PYTHON_BIN" "$SCRIPT_DIR/tui-launcher.py" "$@"
