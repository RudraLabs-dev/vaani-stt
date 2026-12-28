#!/usr/bin/env bash
# Build the Ubuntu package from its source package as Launchpad does, without a network.
# First make the source packages with debian/build-source.sh. Then, as root in a new container of
# the Ubuntu that the package is for:
#
#   docker run --rm --cap-add SYS_ADMIN -v "$PWD:/src:ro" -v "$PWD/dist/deb:/out" ubuntu:24.04 \
#       /src/.github/scripts/build_ubuntu_package.sh /out
#
# Reads /out/<series>/ with the source package, and writes /out/package-<series>/ with the package.
# Mount a folder at /ccache to keep what was compiled for the next time.
set -euo pipefail

OUT="$1"
SERIES="$(sed -n 's/^VERSION_CODENAME=//p' /etc/os-release)"
export DEBIAN_FRONTEND=noninteractive
step() { printf '\n==> %s\n' "$*"; }

step "Tools and build dependencies"
apt-get update -q
apt-get install -y -q --no-install-recommends ca-certificates ccache dpkg-dev lintian xz-utils >/dev/null
mkdir -p /build "$OUT/package-$SERIES"
dpkg-source -x "$OUT/$SERIES"/*.dsc /build/src
apt-get build-dep -y -q --no-install-recommends /build/src >/dev/null

step "Package for $SERIES"
export CCACHE_DIR=/ccache CCACHE_MAXSIZE=400M PATH="/usr/lib/ccache:$PATH"
# Launchpad builds without a network, so this does too. (That needs the capability SYS_ADMIN.)
(cd /build/src && unshare --net env DEB_BUILD_OPTIONS="parallel=$(nproc)" dpkg-buildpackage -b -us -uc)
cp /build/*.deb "$OUT/package-$SERIES/"
ccache --show-stats | head -n 5

step "lintian"
lintian --allow-root --fail-on error /build/*.changes "$OUT/$SERIES"/*.changes
