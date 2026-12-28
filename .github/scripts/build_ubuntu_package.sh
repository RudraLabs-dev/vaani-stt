#!/usr/bin/env bash
# Build the Ubuntu package as Launchpad does: first the source package, then from that, without a
# network, the package. Launchpad gets only the source package. See debian/README.source.
# Runs as root in a new container:
#
#   docker run --rm --cap-add SYS_ADMIN -v "$PWD:/src:ro" -v "$PWD/dist/deb:/out" ubuntu:26.04 \
#       /src/.github/scripts/build_ubuntu_package.sh 0.1.9 /out
#
# Writes /out/<series>/ with the source package, and /out/package/ with the package.
# Mount a folder at /ccache to keep what was compiled for the next time.
set -euo pipefail

VERSION="$1"
OUT="$2"
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SERIES="$(sed -n 's/^VERSION_CODENAME=//p' /etc/os-release)"
export DEBIAN_FRONTEND=noninteractive
step() { printf '\n==> %s\n' "$*"; }

step "Tools and build dependencies"
apt-get update -q
apt-get install -y -q --no-install-recommends ca-certificates ccache dpkg-dev git lintian python3-pip xz-utils >/dev/null
apt-get build-dep -y -q --no-install-recommends "$SRC" >/dev/null

step "Source packages"
git config --global --add safe.directory "$SRC"
"$SRC/debian/build-source.sh" "$VERSION" "$OUT"

step "Package for $SERIES"
mkdir -p /build "$OUT/package"
dpkg-source -x "$OUT/$SERIES"/*.dsc /build/src
export CCACHE_DIR=/ccache CCACHE_MAXSIZE=200M PATH="/usr/lib/ccache:$PATH"
# Launchpad builds without a network, so this does too. (That needs the capability SYS_ADMIN.)
(cd /build/src && unshare --net env DEB_BUILD_OPTIONS="parallel=$(nproc)" dpkg-buildpackage -b -us -uc)
cp /build/*.deb "$OUT/package/"
ccache --show-stats | head -n 5

step "lintian"
lintian --allow-root --fail-on error /build/*.changes "$OUT/$SERIES"/*.changes
