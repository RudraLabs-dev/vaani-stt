#!/usr/bin/env bash
# Put together the Fedora source package of a version:
#   ./fedora/build-source.sh 0.1.12 [folder for the result] [number of the package, if the first one was wrong]
# The source is that of the release. Before the release exists, it is the current commit, which the
# release then gets. Needs curl, git, python3 with pip, and rpmbuild. See fedora/README.md.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

NAME=vaani-stt
VERSION="${1:?Which version? For example: 0.1.12}"
OUT="$(realpath -m "${2:-dist/rpm}")"
REVISION="${3:-1}"
# The same ones as for Ubuntu.
CT2_VERSION="$(sed -n 's/^CT2_VERSION=//p' debian/build-source.sh)"
ONEDNN_VERSION="$(sed -n 's/^ONEDNN_VERSION=//p' debian/build-source.sh)"
COMMIT="$(git rev-parse -q --verify "v$VERSION^{commit}" || git rev-parse HEAD)"
TIME="$(git log -1 --format=%ct "$COMMIT")"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$WORK/SOURCES" "$OUT"

git archive --prefix="$NAME-$VERSION/" "$COMMIT" | gzip -n > "$WORK/SOURCES/$NAME-$VERSION.tar.gz"

git -c maintenance.auto=false clone -q --depth 1 -c advice.detachedHead=false -b "v$CT2_VERSION" \
    https://github.com/OpenNMT/CTranslate2 "$WORK/ctranslate2-$CT2_VERSION"
git -c maintenance.auto=false -C "$WORK/ctranslate2-$CT2_VERSION" submodule update -q --init --depth 1 \
    third_party/spdlog third_party/cpu_features
find "$WORK/ctranslate2-$CT2_VERSION" -name .git -prune -exec rm -rf {} +
tar --sort=name --owner=0 --group=0 --numeric-owner --mtime="@$TIME" -C "$WORK" -cf - "ctranslate2-$CT2_VERSION" \
    | xz -T0 > "$WORK/SOURCES/ctranslate2-$CT2_VERSION.tar.xz"

curl --fail --silent --show-error --location -o "$WORK/SOURCES/oneDNN-$ONEDNN_VERSION.tar.gz" \
    "https://github.com/uxlfoundation/oneDNN/archive/refs/tags/v$ONEDNN_VERSION.tar.gz"

while read -r file sha256; do
    [[ -n $file && $file != "#"* ]] || continue
    IFS=- read -r package version python abi platform <<<"${file%.whl}"
    platforms=()
    [[ $platform == any ]] || platforms=(--platform "${platform##*.}")
    [[ $python != py3 ]] || python=cp314  # any version will do
    echo "$package==$version --hash=sha256:$sha256" > "$WORK/requirement"
    python3 -m pip download -q --require-hashes --no-deps --only-binary :all: --implementation cp \
        --python-version "${python#cp}" --abi "$abi" "${platforms[@]}" -r "$WORK/requirement" -d "$WORK/SOURCES"
    [[ -f "$WORK/SOURCES/$file" ]] || { echo "PyPI did not give $file" >&2; exit 1; }
done < fedora/wheels.txt

# The versions are written into the spec: whoever builds the package has only the source package.
sed -e "s/@VERSION@/$VERSION/g" -e "s/@REVISION@/$REVISION/g" -e "s/@CT2_VERSION@/$CT2_VERSION/" \
    -e "s/@ONEDNN_VERSION@/$ONEDNN_VERSION/" \
    -e "s/@DATE@/$(LC_ALL=C TZ=UTC date -d "@$TIME" '+%a %b %d %Y')/" fedora/vaani-stt.spec > "$WORK/$NAME.spec"
rpmbuild -bs --define "_topdir $WORK" --define "_srcrpmdir $OUT" --define "dist %{nil}" "$WORK/$NAME.spec"
