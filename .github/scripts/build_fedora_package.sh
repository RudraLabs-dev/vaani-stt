#!/usr/bin/env bash
# Build the Fedora package from its source package, without a network for the build itself.
# First make the source package with fedora/build-source.sh. Then, as root in a new container of
# the Fedora that the package is for:
#
#   docker run --rm --cap-add SYS_ADMIN -v "$PWD:/src:ro" -v "$PWD/dist/rpm:/out" fedora:45 \
#       /src/.github/scripts/build_fedora_package.sh /out
#
# Reads the source package in /out, and writes /out/package-<release>/ with the package.
# Mount a folder at /ccache to keep what was compiled for the next time.
set -euo pipefail

OUT="$1"
RELEASE="$(rpm -E %fedora)"
step() { printf '\n==> %s\n' "$*"; }

step "Tools and build dependencies"
dnf install -y -q ccache rpm-build rpmlint util-linux 'dnf5-command(builddep)' >/dev/null
dnf builddep -y -q "$OUT"/*.src.rpm >/dev/null

step "Package for Fedora $RELEASE"
export CCACHE_DIR=/ccache CCACHE_MAXSIZE=400M PATH="/usr/lib64/ccache:$PATH"
unshare --net rpmbuild --rebuild --define "_topdir /build" "$OUT"/*.src.rpm
mkdir -p "$OUT/package-$RELEASE"
cp /build/RPMS/x86_64/*.rpm "$OUT/package-$RELEASE/"
ccache --show-stats | head -n 5

step "What it needs and has"
rpm -qp --requires "$OUT/package-$RELEASE"/*.rpm
rpm -qpi "$OUT/package-$RELEASE"/*.rpm | grep -E '^(Version|Release|Size)'

step "rpmlint"
rpmlint "$OUT/package-$RELEASE"/*.rpm || true  # it has no list of what is meant to be so
