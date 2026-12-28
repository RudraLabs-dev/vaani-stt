#!/usr/bin/env bash
# Put together the Ubuntu source packages of a version, for the PPA:
#   ./debian/build-source.sh 0.1.8 [folder for the result] [number of the package, if the first one was wrong]
# There is one for each Ubuntu series in debian/wheels. They are not signed. The source is that of
# the release. Before the release exists, it is the current commit, which the release then gets.
# Needs curl, git, python3 with pip, and dpkg-dev. See debian/README.source.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

CT2_VERSION=4.9.5
ONEDNN_VERSION=3.5.3
NAME=vaani-stt
VERSION="${1:?Which version? For example: 0.1.8}"
OUT="$(realpath -m "${2:-dist/deb}")"
REVISION="${3:-1}"
TAG="v$VERSION"
COMMIT="$(git rev-parse -q --verify "$TAG^{commit}" || git rev-parse HEAD)"
MAINTAINER="$(sed -n 's/^Maintainer: //p' debian/control)"

declare -A UBUNTU=([jammy]=22.04 [noble]=24.04 [resolute]=26.04)
declare -A PYTHON=([jammy]=3.10 [noble]=3.12 [resolute]=3.14)

# The same files must give the same archive: Launchpad refuses a changed one.
# (It also refuses packages with files from before 1984, so the date is that of the commit.
# .git_archival.txt is left out: it changes when the commit gets its tag.)
TIME="$(git log -1 --format=%ct "$COMMIT")"
pack() {  # <archive> <folder it is in> <its name> [level of compression]
    tar --sort=name --owner=0 --group=0 --numeric-owner --mode=go=rX,u+rw --mtime="@$TIME" -C "$2" -cf - "$3" | xz "-${4:-6}" -T1 > "$1"
}

ORIG="$OUT/orig"
rm -rf "$ORIG"
mkdir -p "$ORIG/$NAME-$VERSION"
git archive "$COMMIT" | tar -x -C "$ORIG/$NAME-$VERSION" --exclude=debian --exclude=.git_archival.txt
pack "$ORIG/${NAME}_$VERSION.orig.tar.xz" "$ORIG" "$NAME-$VERSION"

# Without its automatic maintenance: that goes on in the background, and writes to .git while it is removed.
git -c maintenance.auto=false clone -q --depth 1 -c advice.detachedHead=false -b "v$CT2_VERSION" \
    https://github.com/OpenNMT/CTranslate2 "$ORIG/ctranslate2"
git -c maintenance.auto=false -C "$ORIG/ctranslate2" submodule update -q --init --depth 1 \
    third_party/spdlog third_party/cpu_features
find "$ORIG/ctranslate2" -name .git -prune -exec rm -rf {} +
pack "$ORIG/${NAME}_$VERSION.orig-ctranslate2.tar.xz" "$ORIG" ctranslate2

mkdir "$ORIG/onednn"
curl --fail --silent --show-error --location "https://github.com/uxlfoundation/oneDNN/archive/refs/tags/v$ONEDNN_VERSION.tar.gz" \
    | tar -xz -C "$ORIG/onednn" --strip-components=1
pack "$ORIG/onednn.tar.xz" "$ORIG" onednn

download() {  # <list> <series> <folder>
    python3 -m pip download -q --require-hashes --no-deps --only-binary :all: --python-version "${PYTHON[$2]}" \
        --platform manylinux_2_34_x86_64 --platform manylinux2014_x86_64 -r "$1" -d "$3"
}

for list in debian/wheels/*.txt; do
    series="$(basename "$list" .txt)"
    folder="$OUT/$series"
    tree="$folder/$NAME-$VERSION"
    rm -rf "$folder"
    mkdir -p "$folder"
    cp -r "$ORIG/$NAME-$VERSION" "$tree"
    cp -r "$ORIG/ctranslate2" debian "$tree/"
    cp "$ORIG/$NAME"_*.tar.xz "$folder/"
    download "$list" "$series" "$tree/wheels-$series"
    if [[ $series != resolute ]]; then
        download debian/build-tools.txt "$series" "$tree/wheels-$series/build-tools"
    fi
    if [[ $series == jammy ]]; then
        cp -r "$ORIG/onednn" "$tree/"
        cp "$ORIG/onednn.tar.xz" "$folder/${NAME}_$VERSION.orig-onednn.tar.xz"
    fi
    pack "$folder/${NAME}_$VERSION.orig-wheels-$series.tar.xz" "$tree" "wheels-$series" 0  # wheels are compressed already
    cat > "$tree/debian/changelog" <<EOF
$NAME ($VERSION-0ppa$REVISION~ubuntu${UBUNTU[$series]}.1) $series; urgency=medium

  * Vaani $VERSION. Changes:
    https://github.com/RudraLabs-dev/vaani-stt/releases/tag/$TAG

 -- $MAINTAINER  $(git log -1 --format=%cD "$COMMIT")
EOF
    (cd "$tree" && dpkg-buildpackage -S -us -uc -d)
    rm -rf "$tree"
done
rm -rf "$ORIG"
echo "Source packages in $OUT"
