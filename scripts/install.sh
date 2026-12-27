#!/usr/bin/env bash
# Install Vaani for the current user.
#
#   ./scripts/install.sh              install / upgrade
#   ./scripts/install.sh --autostart  also start Vaani at login
#   ./scripts/install.sh --check      only check that this system can run Vaani
#   ./scripts/install.sh --no-mic     install without a microphone recorder
#                                     (only `vaani transcribe file.wav` will work)
#
# Do not run it with sudo. On Ubuntu and Debian it installs the system packages that are
# missing (vaani/osdeps.py has the list), and sudo then asks for your password. Without
# them it still installs Vaani, and says what does not work.
#
# Creates a private virtualenv in ~/.local/share/vaani/venv, links the `vaani`
# command into ~/.local/bin, adds the app launcher and downloads the small
# offline models.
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

[[ "$EUID" != 0 || -z "${SUDO_USER:-}" ]] \
    || fail "Run this without sudo: Vaani is installed for your own user. It asks for the password itself."

have() { command -v "$1" >/dev/null 2>&1; }

py_ok() { "$1" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; }

# --- Pre-flight check: is everything there that Vaani cannot work without? ---
# Nothing is changed on the system before all of these pass.
say "Checking this system"
problems=()
need=()  # packages for the installation itself: only Python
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
    need+=(python3)
elif ! py_ok python3; then
    bad "Vaani needs Python 3.10 or newer; this system has $(python3 -V 2>&1). \
Install uv (https://docs.astral.sh/uv/) and run this script again: it fetches a newer Python."
elif ! python3 -c 'import venv' 2>/dev/null; then
    need+=(python3-venv)
else
    ok "Python: $(python3 -V 2>&1)"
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

if (( ${#need[@]} )) && ! have apt-get; then
    bad "Python 3.10 or newer with its venv module is not installed. Install it with your package manager."
fi
if (( ${#problems[@]} )); then
    printf '\n\033[1;31mError:\033[0m This system cannot run Vaani yet. Nothing was installed.\n' >&2
    exit 1
fi

# --- System packages ---
if (( ${#need[@]} )); then
    if [[ -n "$CHECK_ONLY" ]]; then
        printf '\nThe installation will first add: %s\n' "${need[*]}"
        exit 1
    fi
    say "Installing Python (sudo may ask for your password)"
    as_root=(sudo)
    (( EUID == 0 )) && as_root=()
    "${as_root[@]}" sh -c "apt-get update; apt-get -o DPkg::Lock::Timeout=120 install -y ${need[*]}" \
        || fail "Python could not be installed. Run this, then this script again: sudo apt install -y ${need[*]}"
    py_ok python3 || fail "Vaani needs Python 3.10 or newer; this system has $(python3 -V 2>&1)."
fi

# Asked for now, before the long downloads. If only uv has a Python, `vaani install` does it later.
PACKAGES_DONE=""
[[ -z "$NO_MIC" ]] || PACKAGES_DONE=1
osdeps() { (cd "$SRC" && python3 -B -m vaani.osdeps "$@"); }
if [[ -z "$PACKAGES_DONE" ]] && have python3 && py_ok python3; then
    say "Checking the system packages"
    if [[ -n "$CHECK_ONLY" ]]; then
        osdeps || exit 1
    elif osdeps --install; then
        PACKAGES_DONE=1
    elif have apt-get; then
        PACKAGES_DONE=1
        warn "Vaani is installed now, but it cannot start before you add the packages above."
    else
        fail "Install the packages above, then run this script again. Nothing was installed."
    fi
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
"$VENV/bin/vaani" install ${AUTOSTART:+--autostart} ${PACKAGES_DONE:+--no-system-packages} \
    || warn "This step is not complete. Run it again later: $BIN/vaani install"

say "Downloading offline models (speech detection, noise suppression, Whisper)"
"$VENV/bin/vaani" download \
    || warn "The offline models are not complete. Run this later: $BIN/vaani download"

cat <<EOF

Done! Start Vaani from the app grid, or run:  vaani
Then press your shortcut (see Settings → General) or click the tray microphone and talk.
EOF
if "$VENV/bin/vaani" status >/dev/null 2>&1; then
    printf '\nVaani is still running, with the version from before. To switch to the new one,\n'
    printf 'choose Quit in its tray menu (or run: vaani quit) and start it again.\n'
fi
printf '\nCheck your setup any time:        vaani doctor\n'
