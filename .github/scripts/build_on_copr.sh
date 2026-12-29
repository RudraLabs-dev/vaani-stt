#!/usr/bin/env bash
# Have Fedora COPR build the package of a release, and wait up to an hour for the result:
#
#   build_on_copr.sh 0.1.12 [number of the package, if the first one was wrong]
#
# COPR gets the sources itself, with fedora/copr-sources.sh. The address in COPR_WEBHOOK starts a build
# there. It can do nothing else, but must stay secret. Needs curl and jq.
#
# COPR can have a queue of many hours. A build that still waits after that hour is no error: COPR goes on
# with it, and a release that waits here would hold up the next one.
set -euo pipefail

COPR=https://copr.fedorainfracloud.org
OWNER=rudralabs
PROJECT=stable
PACKAGE=vaani-stt
WANTED="$1-${2:-1}"

ask() { curl --fail --silent --show-error --retry 5 --retry-all-errors "$COPR/api_3/$1"; }

# Number and version of the "latest" build, or of the "latest_succeeded" one.
newest() {
    ask "package?ownername=$OWNER&projectname=$PROJECT&packagename=$PACKAGE&with_latest_build=True&with_latest_succeeded_build=True" |
        jq -r --arg which "$1" '.builds[$which] | "\(.id // 0) \(.source_package.version // "none")"'
}

read -r _ version < <(newest latest_succeeded)
if [[ ${version%.fc*} == "$WANTED" ]]; then
    echo "$WANTED is already on COPR"
    exit
fi

read -r before _ < <(newest latest)
curl --fail --silent --show-error --header "Content-Type: text/plain" --data "$1 ${2:-1}" --output /dev/null \
    "$COPR_WEBHOOK"
# A good answer does not mean much: COPR can also answer with a page that keeps robots out.
for _ in {1..20}; do
    read -r build _ < <(newest latest)
    ((build == before)) || break
    sleep 15
done
if ((build == before)); then
    echo "::error::COPR did not start a build. Is the address in COPR_WEBHOOK right?"
    exit 1
fi

page="$COPR/coprs/build/$build/"
echo "COPR builds $WANTED: $page"
for _ in {1..60}; do
    read -r state version < <(ask "build/$build" | jq -r '"\(.state) \(.source_package.version // "none")"')
    # The version is known once COPR has the sources, long before the packages.
    [[ $version == none || ${version%.fc*} == "$WANTED" ]] || state="wrong version"
    case $state in
        importing | pending | starting | running | waiting) sleep 60 ;;
        succeeded)
            echo "$WANTED is on COPR"
            exit
            ;;
        *)
            echo "::error::The build on COPR: $state ($version). See $page"
            exit 1
            ;;
    esac
done
echo "::warning::COPR has not finished $WANTED yet, and goes on by itself. See later whether it worked: $page"
