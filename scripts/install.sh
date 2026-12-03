#!/usr/bin/env bash
# Install Vaani for the current user (no root needed).
#
#   ./scripts/install.sh              install / upgrade
#   ./scripts/install.sh --autostart  also start Vaani at login
#
# Creates a private virtualenv in ~/.local/share/vaani/venv, links the `vaani`
# command into ~/.local/bin, adds the app launcher and downloads the small
# offline models. Optional system packages: scripts/install-system-deps.sh
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}/vaani"
VENV="$DATA/venv"
BIN="$HOME/.local/bin"
AUTOSTART=""
[[ "${1:-}" == "--autostart" ]] && AUTOSTART="--autostart"

say() { printf '\033[1;32m==>\033[0m %s\n' "$*"; }

fail() { printf '\033[1;31mError:\033[0m %s\n' "$*" >&2; exit 1; }

# Ubuntu 22.04 is the oldest supported release (Python 3.10, PipeWire or PulseAudio).
if [[ -r /etc/os-release ]]; then
    os_id="$(. /etc/os-release && echo "${ID:-}")"
    os_ver="$(. /etc/os-release && echo "${VERSION_ID:-0}")"
    os_name="$(. /etc/os-release && echo "${PRETTY_NAME:-$os_id}")"
    if [[ "$os_id" == "ubuntu" ]] && command -v dpkg >/dev/null \
            && dpkg --compare-versions "$os_ver" lt 22.04; then
        fail "Vaani needs Ubuntu 22.04 or newer (this is $os_name)."
    fi
fi

py_ok() { "$1" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; }
mkdir -p "$DATA" "$BIN"

if command -v uv >/dev/null; then
    say "Creating environment with uv"
    # uv finds (or downloads) a Python 3.10+ even if the system one is older
    uv venv --quiet --allow-existing --python ">=3.10" "$VENV"
    # Early installs used the distribution name "vaani" (now "vaani-stt"): remove it so
    # two distributions don't own the same files.
    uv pip uninstall --quiet --python "$VENV/bin/python" vaani 2>/dev/null || true
    uv pip install --quiet --python "$VENV/bin/python" "$SRC[all]"
else
    command -v python3 >/dev/null || fail "python3 is required (sudo apt install python3)"
    py_ok python3 || fail "Vaani needs Python 3.10 or newer; this system has $(python3 -V 2>&1). \
Install uv (https://docs.astral.sh/uv/) and run this script again: it fetches a newer Python."
    say "Creating environment in $VENV"
    if ! python3 -m venv "$VENV" 2>/dev/null; then
        # Ubuntu without python3-venv: create without pip, then bootstrap pip.
        python3 -m venv --without-pip "$VENV"
        tmp="$(mktemp -d)"
        curl -fsSL https://bootstrap.pypa.io/get-pip.py -o "$tmp/get-pip.py"
        "$VENV/bin/python" "$tmp/get-pip.py" --quiet
        rm -rf "$tmp"
    fi
    say "Installing Vaani and its Python dependencies (a few minutes the first time)"
    "$VENV/bin/python" -m pip install --quiet --upgrade pip
    "$VENV/bin/python" -m pip uninstall --quiet -y vaani 2>/dev/null || true  # old distribution name
    "$VENV/bin/python" -m pip install --quiet "$SRC[all]"
fi

ln -sf "$VENV/bin/vaani" "$BIN/vaani"
say "Command installed: $BIN/vaani"
case ":$PATH:" in *":$BIN:"*) ;; *) echo "   (add $BIN to your PATH, or log out and back in)";; esac

say "Adding launcher and keyboard shortcut"
"$VENV/bin/vaani" install $AUTOSTART || true

say "Downloading offline models (speech detection, noise suppression, Whisper)"
"$VENV/bin/vaani" download

cat <<EOF

Done! Start Vaani from the app grid, or run:  vaani
Then press your shortcut (see Settings → General) or click the tray microphone and talk.

Recommended extras (need sudo):  ./scripts/install-system-deps.sh
Check your setup any time:        vaani doctor
EOF
