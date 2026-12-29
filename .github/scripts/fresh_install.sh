#!/usr/bin/env bash
# Install the built package on a new system as a user does, and start the app on X11 and on
# Wayland. Fails if a system package that the app needs is missing.
# Runs as root in a new container that has nothing but the base system:
#
#   docker run --rm -v "$PWD:/src:ro" ubuntu:24.04 /src/.github/scripts/fresh_install.sh /src/dist
#
# The folder has the wheel, installed with pipx, or the package of that system: for Ubuntu,
# installed with apt, or for Fedora (in a container of fedora:45), installed with dnf.
set -euo pipefail

DIST="$1"
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export DEBIAN_FRONTEND=noninteractive
as_user() { runuser -u tester -- env HOME=/home/tester PATH="/home/tester/.local/bin:/usr/bin:/bin" "$@"; }
step() { printf '\n==> %s\n' "$*"; }
fail() { printf 'FAILED: %s\n' "$*" >&2; exit 1; }

install_wheel() {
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

    qt="$(ls -d /home/tester/.local/share/pipx/venvs/vaani-stt/lib/python3*/site-packages/PySide6/Qt \
               /home/tester/.local/pipx/venvs/vaani-stt/lib/python3*/site-packages/PySide6/Qt 2>/dev/null || true)"
}

install_ubuntu_package() {
    step "apt install"
    apt-get update -q
    useradd --create-home tester
    apt-get install -y -q --no-install-recommends "$DIST"/*.deb >/tmp/apt.log 2>&1 \
        || { tail -n 40 /tmp/apt.log; fail "apt cannot install it"; }
    as_user vaani --version
    as_user vaani doctor >/tmp/doctor
    grep "System packages: ✔" /tmp/doctor || { cat /tmp/doctor; fail "the package misses a dependency"; }

    # Ubuntu before 26.04 has no PySide6, so there the package brings it.
    qt="$(ls -d /usr/lib/vaani/lib/python3*/site-packages/PySide6/Qt 2>/dev/null || echo /usr/lib/*/qt6)"
}

install_fedora_package() {
    step "dnf install"
    dnf install -y -q util-linux findutils >/dev/null  # what this script needs, and the container lacks
    useradd --create-home tester
    dnf install -y -q --setopt=install_weak_deps=False "$DIST"/*.rpm >/tmp/dnf.log 2>&1 \
        || { tail -n 40 /tmp/dnf.log; fail "dnf cannot install it"; }
    as_user vaani --version
    as_user vaani doctor >/tmp/doctor
    grep "System packages: ✔" /tmp/doctor || { cat /tmp/doctor; fail "the package misses a dependency"; }

    qt=/usr/lib64/qt6
}

if compgen -G "$DIST/*.deb" >/dev/null; then kind=ubuntu_package
elif compgen -G "$DIST/*.rpm" >/dev/null; then kind=fedora_package
else kind=wheel; fi
"install_$kind"

add_packages() {  # for the test only
    if [[ $kind == fedora_package ]]; then
        dnf install -y -q --setopt=install_weak_deps=False "$@" >/dev/null
    else
        apt-get install -y -q --no-install-recommends "$@" >/dev/null
    fi
}

# The displays come from extra packages, which could bring a library that `vaani install` forgot.
# So the libraries are checked before those packages are installed.
step "Every library that Qt's display plugins need"
[[ -d "$qt" ]] || fail "PySide6 not found"
for plugin in libqxcb.so libqwayland.so libqwayland-generic.so; do
    file="$qt/plugins/platforms/$plugin"
    [[ -e "$file" ]] || continue  # the Wayland plugin has another name in older versions of Qt
    echo "$plugin"
    if ldd "$file" | grep "not found"; then fail "$plugin lacks the libraries above"; fi
done

step "Start the app"
if [[ $kind == fedora_package ]]; then add_packages xorg-x11-server-Xvfb weston; else add_packages xvfb weston; fi
export XDG_RUNTIME_DIR=/tmp/run
install -d -m 700 -o tester "$XDG_RUNTIME_DIR"
as_user Xvfb :77 -screen 0 1280x800x24 -nolisten local >/tmp/xvfb.log 2>&1 &
backend=(/usr/lib*/{,*/}libweston-*/headless-backend.so)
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

# The wheel has had these tests before. The packages of Ubuntu and Fedora have other versions of the
# Python packages, and their own build of CTranslate2.
if [[ $kind != wheel ]]; then
    step "One OpenMP library"
    # With two, each has its own threads, and those of one wait while the other works. In a container
    # with Fedora's oneDNN, that made the speech model take almost twice as long.
    openmp="$(as_user /usr/lib/vaani/bin/python3 -s -c 'if True:
        import re, ctranslate2, faster_whisper, sherpa_onnx
        with open("/proc/self/maps") as maps:
            print(*sorted(set(re.findall(r"/lib(?:g|i)?omp[^/ ]*\.so[^/ \n]*", maps.read()))))')"
    echo "$openmp"
    [[ "$(wc -w <<<"$openmp")" == 1 ]] || fail "there must be exactly one"

    step "Speech to text, and the test suite"
    if [[ $kind == fedora_package ]]; then add_packages python3-pytest espeak-ng; else add_packages python3-pytest libespeak-ng1; fi
    if [[ -d /models ]]; then  # those that CI keeps; without them, only the smallest is downloaded
        as_user mkdir -p /home/tester/.local/share/vaani
        cp -r /models /home/tester/.local/share/vaani/
        chown -R tester /home/tester/.local/share/vaani/models
    fi
    as_user vaani download --whisper tiny
    as_user vaani transcribe --offline --model tiny "$SRC/tests/hindi_speech/sea.wav" | tee /tmp/text
    grep -q '"asr": "offline:tiny"' /tmp/text || fail "no text"
    cp -r "$SRC" /tmp/src
    rm -r /tmp/src/vaani  # the tests must use the installed one
    chown -R tester /tmp/src
    (cd /tmp/src && as_user QT_QPA_PLATFORM=offscreen /usr/lib/vaani/bin/python3 -s -m pytest -q)

    step "Removing the package leaves nothing of it"
    if [[ $kind == fedora_package ]]; then dnf remove -y -q vaani-stt >/dev/null; else apt-get purge -y -q vaani-stt >/dev/null; fi
    left="$(find /usr /etc /var/lib -iname '*vaani*' -not -path '/var/lib/dpkg/*' -not -path '/var/lib/apt/*' \
        -not -path '/var/lib/dnf/*')"
    [[ -z "$left" ]] || fail "still there: $left"
fi
