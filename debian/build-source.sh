#!/usr/bin/env bash
# Put together the Ubuntu source packages of a version, for the PPA:
#   ./debian/build-source.sh 0.1.8 [folder for the result] [number of the package, if the first one was wrong]
# There is one for each Ubuntu series in debian/wheels. They are not signed. The source is that of
# the release. Before the release exists, it is the current commit, which the release then gets.
# Needs git, python3 with pip, and dpkg-dev. See debian/README.source.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

CT2_VERSION=4.9.5
NAME=vaani-stt
VERSION="${1:?Which version? For example: 0.1.8}"
OUT="$(realpath -m "${2:-dist/deb}")"
REVISION="${3:-1}"
TAG="v$VERSION"
COMMIT="$(git rev-parse -q --verify "$TAG^{commit}" || git rev-parse HEAD)"
MAINTAINER="$(sed -n 's/^Maintainer: //p' debian/control)"

declare -A UBUNTU=([resolute]=26.04)

# The same files must give the same archive: Launchpad refuses a changed one.
# (It also refuses packages with files from before 1984, so the date is that of the commit.
# .git_archival.txt is left out: it changes when the commit gets its tag.)
TIME="$(git log -1 --format=%ct "$COMMIT")"
pack() {  # <archive> <folder it is in> <its name>
    tar --sort=name --owner=0 --group=0 --numeric-owner --mode=go=rX,u+rw --mtime="@$TIME" -C "$2" -cf - "$3" | xz -6 -T1 > "$1"
}

ORIG="$OUT/orig"
rm -rf "$ORIG"
mkdir -p "$ORIG/$NAME-$VERSION"
git archive "$COMMIT" | tar -x -C "$ORIG/$NAME-$VERSION" --exclude=debian --exclude=.git_archival.txt
pack "$ORIG/${NAME}_$VERSION.orig.tar.xz" "$ORIG" "$NAME-$VERSION"

git clone -q --depth 1 -c advice.detachedHead=false -b "v$CT2_VERSION" \
    https://github.com/OpenNMT/CTranslate2 "$ORIG/ctranslate2"
git -C "$ORIG/ctranslate2" submodule update -q --init --depth 1 third_party/spdlog third_party/cpu_features
find "$ORIG/ctranslate2" -name .git -prune -exec rm -rf {} +
pack "$ORIG/${NAME}_$VERSION.orig-ctranslate2.tar.xz" "$ORIG" ctranslate2

for list in debian/wheels/*.txt; do
    series="$(basename "$list" .txt)"
    folder="$OUT/$series"
    tree="$folder/$NAME-$VERSION"
    rm -rf "$folder"
    mkdir -p "$folder"
    cp -r "$ORIG/$NAME-$VERSION" "$tree"
    cp -r "$ORIG/ctranslate2" debian "$tree/"
    cp "$ORIG"/*.tar.xz "$folder/"
    python3 -m pip download -q --require-hashes --no-deps --only-binary :all: -r "$list" -d "$tree/wheels-$series"
    pack "$folder/${NAME}_$VERSION.orig-wheels-$series.tar.xz" "$tree" "wheels-$series"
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
