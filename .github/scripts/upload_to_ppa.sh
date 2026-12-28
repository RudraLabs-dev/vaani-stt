#!/usr/bin/env bash
# Sign the Ubuntu source packages and send them to the PPA, where Launchpad builds them:
#
#   upload_to_ppa.sh <folder that build_ubuntu_package.sh wrote>
#
# The signing key is in PPA_GPG_PRIVATE_KEY and its password in PPA_GPG_PASSPHRASE. Launchpad
# accepts what is signed with it, so both must stay secret. Needs curl, devscripts, dput and jq.
set -euo pipefail

OWNER=rudralabs
PPA=stable

GNUPGHOME="$(mktemp -d)"
export GNUPGHOME
trap 'gpgconf --kill all; rm -rf "$GNUPGHOME"' EXIT
(
    umask 077
    printf '%s\n' "$PPA_GPG_PASSPHRASE" >"$GNUPGHOME/password"
    printf '%s\n' batch "pinentry-mode loopback" "passphrase-file $GNUPGHOME/password" >"$GNUPGHOME/gpg.conf"
)
gpg --quiet --import <<<"$PPA_GPG_PRIVATE_KEY"
unset PPA_GPG_PRIVATE_KEY PPA_GPG_PASSPHRASE
key="$(gpg --list-secret-keys --with-colons | awk -F: '$1 == "fpr" { print $10; exit }')"

for changes in "$1"/*/*_source.changes; do
    version="$(sed -n 's/^Version: //p' "$changes")"
    # Launchpad takes a version only once, so a second run must skip what the first one sent.
    there="$(curl --fail --silent --show-error --retry 3 --get \
        "https://api.launchpad.net/devel/~$OWNER/+archive/ubuntu/$PPA" \
        --data ws.op=getPublishedSources --data exact_match=true --data source_name=vaani-stt \
        --data-urlencode "version=$version" | jq '.entries | length')"
    if ((there > 0)); then
        echo "$version is already in the PPA"
        continue
    fi
    debsign -k"$key" "$changes"
    dput "ppa:$OWNER/$PPA" "$changes"
done
