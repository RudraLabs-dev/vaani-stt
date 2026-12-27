#!/usr/bin/env bash
# Install the built package on a new system as a user does, and start the app on X11 and on
# Wayland. Fails if `vaani install` misses a system package that the app needs.
# Runs as root in a new container that has nothing but the base system:
#
#   docker run --rm -v "$PWD:/src:ro" ubuntu:24.04 /src/.github/scripts/fresh_install.sh /src/dist
set -euo pipefail

DIST="$1"
export DEBIAN_FRONTEND=noninteractive
as_user() { runuser -u tester -- env HOME=/home/tester PATH="/home/tester/.local/bin:/usr/bin:/bin" "$@"; }
step() { printf '\n==> %s\n' "$*"; }
fail() { printf 'FAILED: %s\n' "$*" >&2; exit 1; }

step "What a user has before Vaani: sudo and pipx"
apt-get update -q
apt-get install -y -q --no-install-recommends sudo pipx python3-venv >/dev/null
useradd --create-home tester
as_user pipx install "$(ls "$DIST"/*.whl)[all]"

step "vaani install without permission to use sudo"
if as_user vaani install >/tmp/refused 2>&1 </dev/null; then
    cat /tmp/refused; fail "it must report that required packages are missing"
fi
cat /tmp/refused
grep -q "sudo apt install -y .*libegl1" /tmp/refused || fail "it does not say how to add the packages"
[[ -f /home/tester/.local/share/applications/vaani.desktop ]] || fail "the launcher was not added"

step "vaani install"
echo "tester ALL=(ALL) NOPASSWD: ALL" >/etc/sudoers.d/tester
chmod 440 /etc/sudoers.d/tester
as_user vaani install
as_user vaani install | grep "System packages: all there" || fail "a second run finds missing packages"

# The displays come from extra packages, which could bring a library that `vaani install` forgot.
# So the libraries are checked before those packages are installed.
step "Every library that Qt's display plugins need"
qt="$(ls -d /home/tester/.local/share/pipx/venvs/vaani-stt/lib/python3*/site-packages/PySide6/Qt \
           /home/tester/.local/pipx/venvs/vaani-stt/lib/python3*/site-packages/PySide6/Qt 2>/dev/null || true)"
[[ -d "$qt" ]] || fail "PySide6 not found"
for plugin in libqxcb.so libqwayland.so libqwayland-generic.so; do
    file="$qt/plugins/platforms/$plugin"
    [[ -e "$file" ]] || continue  # the Wayland plugin has another name in older versions of Qt
    echo "$plugin"
    if ldd "$file" | grep "not found"; then fail "$plugin lacks the libraries above"; fi
done

step "Start the app"
apt-get install -y -q --no-install-recommends xvfb weston >/dev/null
export XDG_RUNTIME_DIR=/tmp/run
install -d -m 700 -o tester "$XDG_RUNTIME_DIR"
as_user Xvfb :77 -screen 0 1280x800x24 -nolisten local >/tmp/xvfb.log 2>&1 &
backend=(/usr/lib/*/libweston-*/headless-backend.so)
as_user weston --backend="$(basename "${backend[0]}")" --socket=wayland-9 >/tmp/weston.log 2>&1 &

starts() {
    local name="$1" pid code
    shift
    as_user "$@" vaani run >/tmp/app.log 2>&1 &
    pid=$!
    for _ in $(seq 60); do
        if as_user vaani status >/dev/null 2>&1; then
            echo "$name: the app runs"
            as_user vaani quit
            wait "$pid" || { code=$?; tail -n 40 /tmp/app.log /home/tester/.local/state/vaani/vaani.log; fail "$name: the app ended with exit code $code"; }
            return
        fi
        kill -0 "$pid" 2>/dev/null || break
        sleep 1
    done
    cat /tmp/app.log
    fail "$name: the app does not start"
}
for _ in $(seq 20); do
    [[ -S /tmp/.X11-unix/X77 && -S "$XDG_RUNTIME_DIR/wayland-9" ]] && break
    sleep 1
done
[[ -S /tmp/.X11-unix/X77 && -S "$XDG_RUNTIME_DIR/wayland-9" ]] \
    || { cat /tmp/xvfb.log /tmp/weston.log; fail "the test displays did not start"; }
starts X11 XDG_SESSION_TYPE=x11 DISPLAY=:77
starts Wayland XDG_SESSION_TYPE=wayland WAYLAND_DISPLAY=wayland-9 QT_QPA_PLATFORM=wayland
