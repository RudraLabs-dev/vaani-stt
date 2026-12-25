#!/usr/bin/env bash
# Install Vaani for the current user (no root needed).
#
#   ./scripts/install.sh              install / upgrade
#   ./scripts/install.sh --autostart  also start Vaani at login
#   ./scripts/install.sh --check      only check that this system can run Vaani
#   ./scripts/install.sh --no-mic     install without a microphone recorder
#                                     (only `vaani transcribe file.wav` will work)
#
# Never runs sudo. It checks for everything first, and prints the command to run
# when a system package is needed.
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
NO_MIC=""
CHECK_ONLY=""

say() { printf '\033[1;32m==>\033[0m %s\n' "$*"; }

warn() { printf '\033[1;33mWarning:\033[0m %s\n' "$*" >&2; }

fail() { printf '\033[1;31mError:\033[0m %s\n' "$*" >&2; exit 1; }

for arg in "$@"; do
    case "$arg" in
        --autostart) AUTOSTART=1 ;;
        --no-mic) NO_MIC=1 ;;
        --check) CHECK_ONLY=1 ;;
        *) fail "Unknown option: $arg (use --check, --autostart or --no-mic)" ;;
    esac
done

have() { command -v "$1" >/dev/null 2>&1; }

# The libraries this system knows. Empty if it has no ldconfig (then they cannot be checked).
LIBS="$({ ldconfig -p || /sbin/ldconfig -p; } 2>/dev/null || true)"
has_lib() { grep -F "$1" >/dev/null <<<"$LIBS"; }

# How to install the given Debian/Ubuntu packages on this system.
how_to_install() {
    if have apt-get; then
        echo "sudo apt update && sudo apt install -y $*"
    else
        echo "install with your package manager (Debian/Ubuntu names): $*"
    fi
}

# What this desktop session is: x11, wayland or empty (unknown, for example over SSH).
# A desktop started with `startx` calls its session "tty", so then the display decides.
session="${XDG_SESSION_TYPE:-}"
if [[ "$session" != "x11" && "$session" != "wayland" ]]; then
    session=""
    if [[ -n "${WAYLAND_DISPLAY:-}" ]]; then
        session="wayland"
    elif [[ "${DISPLAY:-}" == :* ]]; then
        session="x11"
    fi
fi

py_ok() { "$1" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; }

# --- Pre-flight check: is everything there that Vaani cannot work without? ---
# Nothing is changed on the system before all of these pass.
say "Checking this system"
problems=()
need=()
ok() { printf '  \033[1;32m✔\033[0m %s\n' "$*"; }
bad() { printf '  \033[1;31m✘\033[0m %s\n' "$*"; problems+=("$*"); }

# Operating system
os_id=""; os_ver=0; os_name="$(uname -s)"
if [[ -r /etc/os-release ]]; then
    # shellcheck source=/dev/null
    IFS="|" read -r os_id os_ver os_name \
        < <(. /etc/os-release && echo "${ID:-}|${VERSION_ID:-0}|${PRETTY_NAME:-${ID:-Linux}}") || true
fi
if [[ "$(uname -s)" != "Linux" ]]; then
    bad "Vaani runs only on Linux (this is $os_name)."
elif [[ "$os_id" == "ubuntu" ]] && have dpkg && dpkg --compare-versions "$os_ver" lt 22.04; then
    bad "Vaani needs Ubuntu 22.04 or newer (this is $os_name)."
else
    ok "System: $os_name"
fi
case "$(uname -m)" in
    x86_64|aarch64) ok "Processor: $(uname -m)" ;;
    *) bad "Vaani needs a 64-bit x86 or ARM processor (this is $(uname -m))." ;;
esac

# Python (uv finds or downloads a suitable one itself)
if have uv; then
    ok "Python: provided by uv"
elif ! have python3; then
    bad "Python 3.10 or newer is not installed."
    need+=(python3 python3-venv)
elif ! py_ok python3; then
    bad "Vaani needs Python 3.10 or newer; this system has $(python3 -V 2>&1). \
Install uv (https://docs.astral.sh/uv/) and run this script again: it fetches a newer Python."
elif ! python3 -c 'import venv' 2>/dev/null; then
    bad "Python's venv module is not installed."
    need+=(python3-venv)
else
    ok "Python: $(python3 -V 2>&1)"
fi

# Microphone recorder
if [[ -n "$NO_MIC" ]]; then
    ok "Microphone: skipped (--no-mic)"
elif have pw-record || have parec || has_lib libportaudio.so.2; then
    ok "Microphone recorder"
else
    bad "No microphone recorder found (pw-record, parec or PortAudio). \
To install anyway, only for 'vaani transcribe', add --no-mic."
    need+=(pulseaudio-utils)
fi

# Libraries the windows and tray icon (Qt) need. "library:package"
missing_libs() {
    local entry
    [[ -n "$LIBS" ]] || return 0
    for entry in "$@"; do
        has_lib "${entry%%:*}" || echo "${entry##*:}"
    done
}
QT_LIBS=(libEGL.so.1:libegl1 libGL.so.1:libgl1 libxkbcommon.so.0:libxkbcommon0 libX11.so.6:libx11-6
    libfontconfig.so.1:libfontconfig1 libfreetype.so.6:libfreetype6 libdbus-1.so.3:libdbus-1-3
    libglib-2.0.so.0:libglib2.0-0)
WAYLAND_LIBS=(libwayland-client.so.0:libwayland-client0 libwayland-cursor.so.0:libwayland-cursor0)
XCB_LIBS=(libxcb-cursor.so.0:libxcb-cursor0 libxcb-icccm.so.4:libxcb-icccm4
    libxcb-image.so.0:libxcb-image0 libxcb-keysyms.so.1:libxcb-keysyms1
    libxcb-randr.so.0:libxcb-randr0 libxcb-render-util.so.0:libxcb-render-util0
    libxcb-shape.so.0:libxcb-shape0 libxcb-util.so.1:libxcb-util1 libxcb-xkb.so.1:libxcb-xkb1
    libxkbcommon-x11.so.0:libxkbcommon-x11-0 libX11-xcb.so.1:libx11-xcb1)
mapfile -t XCB_MISSING < <(missing_libs "${XCB_LIBS[@]}")
if [[ -n "$NO_MIC" ]]; then
    ok "Display libraries: skipped (--no-mic)"
else
    mapfile -t gui < <(missing_libs "${QT_LIBS[@]}")
    if [[ "$session" == "x11" ]]; then
        gui+=("${XCB_MISSING[@]}")  # on X11 there is no other way to open a window
    elif [[ "$session" == "wayland" ]]; then
        mapfile -t -O "${#gui[@]}" gui < <(missing_libs "${WAYLAND_LIBS[@]}")
    fi
    if [[ -z "$LIBS" ]]; then
        ok "Display libraries: could not be checked here"
    elif (( ${#gui[@]} )); then
        bad "Libraries that Vaani's windows need are missing: ${gui[*]}"
        need+=("${gui[@]}")
    else
        ok "Display libraries"
    fi
fi

# Free space: Python packages and the default models take about 1 GB.
where="$DATA"
while [[ ! -d "$where" ]]; do where="$(dirname "$where")"; done
free_mb="$(df -Pm "$where" | awk 'NR==2 {print $4}')"
if [[ -e "$VENV" ]] || (( free_mb >= 1500 )); then
    ok "Disk space: ${free_mb} MB free"
else
    bad "Vaani needs about 1.5 GB of free disk space in $where (${free_mb} MB free)."
fi

if (( ${#problems[@]} )); then
    printf '\n\033[1;31mError:\033[0m This system cannot run Vaani yet. Nothing was installed.\n' >&2
    if (( ${#need[@]} )); then
        printf 'Install what is missing, then run this script again:\n  %s\n' \
            "$(how_to_install "${need[@]}")" >&2
    fi
    exit 1
fi
if [[ -n "$CHECK_ONLY" ]]; then
    printf '\nThis system can run Vaani.\n'
    exit 0
fi

# --- Python environment ---
# If this run creates the environment and then fails, remove it: no half-made install.
# An environment that was already there (an upgrade) is never deleted.
NEW_VENV=""
[[ -e "$VENV" ]] || NEW_VENV=1
TMP="$(mktemp -d)"
cleanup() {
    local code=$?
    rm -rf "$TMP"
    if (( code != 0 )) && [[ -n "$NEW_VENV" ]]; then rm -rf "$VENV"; fi
}
trap cleanup EXIT
mkdir -p "$DATA" "$BIN"

NO_PACKAGES="Could not install the Python packages (see the messages above). \
Check your internet connection and free disk space, then run this script again."

if have uv; then
    say "Creating environment with uv"
    uv venv --quiet --allow-existing --python ">=3.10" "$VENV"
    # Early installs used the distribution name "vaani" (now "vaani-stt"): remove it so
    # two distributions don't own the same files.
    uv pip uninstall --quiet --python "$VENV/bin/python" vaani 2>/dev/null || true
    uv pip install --quiet --python "$VENV/bin/python" "${SRC}[all]" || fail "$NO_PACKAGES"
else
    say "Creating environment in $VENV"
    if python3 -c 'import ensurepip' 2>/dev/null; then
        python3 -m venv "$VENV"
    else
        # Ubuntu without python3-venv: create without pip, then bootstrap pip. Python does
        # the download, because a fresh Ubuntu has no curl either.
        python3 -m venv --without-pip "$VENV"
        if ! "$VENV/bin/python" -m pip --version >/dev/null 2>&1; then
            python3 - "$TMP/get-pip.py" <<'PY' || fail "Could not download pip. Check your internet connection and run this script again."
import sys
import urllib.request

try:
    with urllib.request.urlopen("https://bootstrap.pypa.io/get-pip.py", timeout=60) as resp:
        data = resp.read()
except OSError as exc:
    sys.exit(f"https://bootstrap.pypa.io/get-pip.py: {exc}")
with open(sys.argv[1], "wb") as out:
    out.write(data)
PY
            "$VENV/bin/python" "$TMP/get-pip.py" --quiet || fail "$NO_PACKAGES"
        fi
    fi
    say "Installing Vaani and its Python dependencies (a few minutes the first time)"
    "$VENV/bin/python" -m pip install --quiet --upgrade pip || fail "$NO_PACKAGES"
    "$VENV/bin/python" -m pip uninstall --quiet -y vaani 2>/dev/null || true  # old distribution name
    "$VENV/bin/python" -m pip install --quiet "${SRC}[all]" || fail "$NO_PACKAGES"
fi
NEW_VENV=""  # complete: keep it even if a later step fails

ln -sf "$VENV/bin/vaani" "$BIN/vaani"
say "Command installed: $BIN/vaani"
case ":$PATH:" in *":$BIN:"*) ;; *) echo "   (add $BIN to your PATH, or log out and back in)";; esac

say "Adding launcher and keyboard shortcut"
"$VENV/bin/vaani" install ${AUTOSTART:+--autostart} \
    || warn "The launcher or the shortcut could not be added. Run this later: $BIN/vaani install"

say "Downloading offline models (speech detection, noise suppression, Whisper)"
"$VENV/bin/vaani" download \
    || warn "The offline models are not complete. Run this later: $BIN/vaani download"

# --- Optional system packages: never stop the install, say what each one is for ---
extras=()
extra_pkgs=()
extra() { extra_pkgs+=("$1"); extras+=("$(printf '%-20s %s' "$1" "$2")"); }
if [[ "$session" == "x11" ]]; then
    have xdotool || extra xdotool "typing into apps on X11"
else
    have wl-copy || extra wl-clipboard "typing Hindi, emoji and accented letters"
fi
# All of them or none: with only some of these, Qt cannot use XWayland.
for pkg in "${XCB_MISSING[@]}"; do extra "$pkg" "the floating voice bar"; done
have pactl || extra pulseaudio-utils "microphone names, mute and volume checks"

cat <<EOF

Done! Start Vaani from the app grid, or run:  vaani
Then press your shortcut (see Settings → General) or click the tray microphone and talk.
EOF
if (( ${#extras[@]} )); then
    printf '\nVaani is installed, but these system packages are missing:\n'
    printf '  %s\n' "${extras[@]}"
    printf 'To add them (needs sudo):\n  %s\n' "$(how_to_install "${extra_pkgs[@]}")"
fi
if "$VENV/bin/vaani" status >/dev/null 2>&1; then
    printf '\nVaani is still running, with the version from before. To switch to the new one,\n'
    printf 'choose Quit in its tray menu (or run: vaani quit) and start it again.\n'
fi
printf '\nCheck your setup any time:        vaani doctor\n'
