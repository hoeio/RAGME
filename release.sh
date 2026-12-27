#!/bin/sh
# Builds and signs what a release holds:  ./release.sh   then attach the three files in dist/ to the GitHub release.
# The first run makes the signing key, with a passphrase you choose. Keep the key and a copy of it off GitHub:
# whoever has it can publish as RAGME, and without it installed copies refuse every later version.
set -eu
cd "$(dirname "$0")"
KEY="${RAGME_KEY:-$HOME/.ssh/ragme_release}"
die() { echo "release: $1" >&2; exit 1; }
if [ ! -f "$KEY" ]; then
  [ ! -f release.signers ] || die "release.signers exists, but its key $KEY does not. Bring the key back; a new one would lock out every installed copy."
  ssh-keygen -t ed25519 -C ragme-release -f "$KEY"
fi
[ -f release.signers ] || { echo "ragme namespaces=\"ragme-release\" $(cut -d' ' -f1,2 "$KEY.pub")" > release.signers; die "made release.signers. Commit it, then run this again."; }
[ -z "$(git status --porcelain --untracked-files=no)" ] || die "commit your changes first: the package is made from the last commit."
git ls-files --error-unmatch release.signers >/dev/null 2>&1 || die "commit release.signers first."
rm -rf dist; mkdir dist
git archive --format=tar.gz --prefix=ragme/ -o dist/ragme.tar.gz HEAD
ssh-keygen -Y sign -f "$KEY" -n ragme-release dist/ragme.tar.gz
ssh-keygen -Y verify -f release.signers -I ragme -n ragme-release -s dist/ragme.tar.gz.sig < dist/ragme.tar.gz
cp install.sh dist/
ls -l dist
