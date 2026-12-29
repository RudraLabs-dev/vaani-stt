#!/usr/bin/env bash
# Fedora COPR runs this script to get the sources of Vaani. COPR has its own copy, in the settings of
# the package ("Custom" source, wiki page "CI and Releases"): after a change here, change it there too.
#
# Which version to build is in hook_payload, for example "0.1.12", or "0.1.12 2" for a second package of
# it. That file comes from .github/scripts/build_on_copr.sh. Without it, this is the newest release.
set -euo pipefail

version="" package=""
if [[ -s hook_payload ]]; then
    read -r version package < hook_payload || true # there may be no line break at the end
fi

git clone -q https://github.com/RudraLabs-dev/vaani-stt
if [[ -z $version ]]; then
    version="$(git -C vaani-stt describe --tags --abbrev=0 --match 'v*')"
    version="${version#v}"
fi
if ! git -C vaani-stt rev-parse -q --verify "refs/tags/v$version" >/dev/null; then
    echo "There is no release $version" >&2 # build-source.sh would take the current commit
    exit 1
fi
if [[ ! ${package:=1} =~ ^[0-9]+$ ]]; then # it goes into the spec file
    echo "Not a number: $package" >&2
    exit 1
fi

# The packaging is that of main, so a mistake in it can be corrected without a new release of Vaani.
vaani-stt/fedora/build-source.sh "$version" "$PWD/source-package" "$package"
mkdir -p "$COPR_RESULTDIR"
bsdtar -xf source-package/*.src.rpm -C "$COPR_RESULTDIR" # COPR wants the spec file and the sources
